"""Strict window JSON loading and reproducible, label-independent group splitting."""
from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path
import random

from .gnn import build_graph

NOTICE = 'Synthetic pipeline verification only; not evidence of real-world accuracy.'


@dataclass
class Dataset:
    samples: list
    synthetic: bool
    dataset_version: str
    feature_spec: str
    fingerprint: str


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8')


def _text(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'{field} must be a nonempty string')
    return value


def _number(value):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError('expected finite numeric value')
    return value


def _window(w):
    start, end = _number(w['window_start']), _number(w['window_end'])
    if start < 0 or end <= start:
        raise ValueError('invalid window interval')
    ids = [_text(n['id'], 'node id') for n in w['nodes']]
    if not ids or len(set(ids)) != len(ids):
        raise ValueError('nodes must have distinct IDs')
    positions = {name: i for i, name in enumerate(ids)}
    features = [[_number(v) for v in node['features']] for node in w['nodes']]
    if not features[0] or any(len(f) != len(features[0]) for f in features):
        raise ValueError('feature dimension must be fixed and nonempty')
    matrix = [[0.0] * len(ids) for _ in ids]

    def pair(record, seen):
        a, b = record['source'], record['target']
        if a not in positions or b not in positions or a == b:
            raise ValueError('pair requires distinct existing nodes')
        key = tuple(sorted((positions[a], positions[b])))
        if key in seen:
            raise ValueError('duplicate unordered pair')
        seen.add(key)
        return key

    seen = set()
    for edge in w['edges']:
        i, j = pair(edge, seen)
        weight = _number(edge['weight'])
        if not 0 <= weight <= 1:
            raise ValueError('edge weight must be in [0,1]')
        matrix[i][j] = matrix[j][i] = weight
    build_graph(matrix, features)
    pairs, labels, filtered = [], [], 0
    seen = set()
    for record in w['pair_labels']:
        key = pair(record, seen)
        status, label = record['label_status'], record['label']
        if status == 'labeled':
            if type(label) is not int or label not in (0, 1):
                raise ValueError('labeled pairs require integer 0 or 1')
            pairs.append(list(key))
            labels.append(label)
        elif status in ('insufficient_evidence', 'unlabeled') and label is None:
            filtered += 1
        else:
            raise ValueError('invalid label_status or non-null unknown label')
    return {'video_id': _text(w['video_id'], 'video_id'),
            'group_id': _text(w['group_id'], 'group_id'),
            'window_start': start, 'window_end': end, 'ids': ids,
            'features': features, 'matrix': matrix, 'pairs': pairs, 'labels': labels,
            'filtered_pairs': filtered}


def load_dataset(path='data/training'):
    """Read one envelope JSON or all *.json envelopes recursively in a directory."""
    path = Path(path)
    files = sorted(path.rglob('*.json')) if path.is_dir() else [path]
    if not files:
        raise ValueError('no dataset JSON files found')
    samples, documents, metadata = [], [], None
    windows, video_groups = set(), {}
    dimension = None
    try:
        for file in files:
            document = json.loads(file.read_text(encoding='utf-8'))
            if type(document['synthetic']) is not bool:
                raise ValueError('synthetic provenance must be a boolean')
            current = (document['synthetic'], _text(document['dataset_version'], 'dataset_version'),
                       _text(document['feature_spec'], 'feature_spec'))
            if metadata is not None and metadata != current:
                raise ValueError('dataset metadata must agree across files')
            metadata = current
            if not isinstance(document['windows'], list) or not document['windows']:
                raise ValueError('windows must be a nonempty list')
            for raw in document['windows']:
                if raw['schema_version'] != 'interaction-window-v0.1':
                    raise ValueError('unsupported window schema')
                sample = _window(raw)
                size = len(sample['features'][0])
                if dimension is not None and dimension != size:
                    raise ValueError('feature dimension differs across windows')
                dimension = size
                video, group = sample['video_id'], sample['group_id']
                if video in video_groups and video_groups[video] != group:
                    raise ValueError('same video_id cannot belong to multiple groups')
                video_groups[video] = group
                key = (video, sample['window_start'], sample['window_end'])
                if key in windows:
                    raise ValueError('duplicate video window')
                windows.add(key)
                samples.append(sample)
            documents.append(document)
    except (KeyError, TypeError, IndexError) as exc:
        raise ValueError(f'invalid dataset structure: {exc}') from exc
    # Hash complete source annotations, including provenance and evidence, not filesystem paths.
    canonical = sorted(json.dumps(d, sort_keys=True, allow_nan=False) for d in documents)
    fingerprint = hashlib.sha256('\n'.join(canonical).encode()).hexdigest()
    samples.sort(key=lambda s: (s['group_id'], s['video_id'], s['window_start'], s['window_end']))
    return Dataset(samples, *metadata, fingerprint)


def split_dataset(dataset, seed=42, val_fraction=0.2, test_fraction=0.2):
    if not (0 < val_fraction < 1 and 0 < test_fraction < 1 and val_fraction + test_fraction < 1):
        raise ValueError('invalid split fractions')
    groups = sorted({s['group_id'] for s in dataset.samples})
    if len(groups) < 3:
        raise ValueError('at least three distinct groups are required')
    random.Random(seed).shuffle(groups)
    nval, ntest = max(1, int(len(groups) * val_fraction)), max(1, int(len(groups) * test_fraction))
    if nval + ntest >= len(groups):
        raise ValueError('split leaves no training groups')
    assignments = {'val': set(groups[:nval]), 'test': set(groups[nval:nval + ntest]),
                   'train': set(groups[nval + ntest:])}
    splits = {name: [i for i, sample in enumerate(dataset.samples) if sample['group_id'] in selected]
              for name, selected in assignments.items()}
    for name, indices in splits.items():
        if not any(dataset.samples[i]['labels'] for i in indices):
            raise ValueError(f'{name} split has no labeled candidates')
    train_labels = {label for i in splits['train'] for label in dataset.samples[i]['labels']}
    if train_labels != {0, 1}:
        raise ValueError('training split requires both labeled classes')
    return splits
