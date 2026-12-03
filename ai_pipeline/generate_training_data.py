"""Generate explicitly synthetic interaction-window samples; never real accuracy evidence."""
import argparse
from itertools import combinations
from pathlib import Path
import random

from .training_data import NOTICE, write_json


def generate_dataset(seed=42, groups=15, windows_per_video=2):
    if groups < 3 or windows_per_video < 1:
        raise ValueError('need at least 3 groups and 1 window per video')
    rng = random.Random(seed)
    windows = []
    for group in range(groups):
        for window in range(windows_per_video):
            start = float(window * 10)
            # Artificial latent response groups, NOT real motion/interaction measurements.
            latent = [0, 0, 1, 1, 2, 2]
            nodes = [{'id': f'track-{i}', 'features': [round(latent[i] / 2 + rng.uniform(-0.15, 0.15), 6),
                                                       round(rng.uniform(0.5, 1), 6)]} for i in range(6)]
            edges, labels = [], []
            for index, (i, j) in enumerate(combinations(range(6), 2)):
                positive = latent[i] == latent[j]
                weight = round(rng.uniform(0.4, 0.95) if positive else rng.uniform(0.05, 0.65), 6)
                if (i, j) == (0, 2):
                    weight = 0.0
                edges.append({'source': f'track-{i}', 'target': f'track-{j}', 'weight': weight,
                              'algorithm_version': 'synthetic-cooccurrence-v1'})
                status = 'insufficient_evidence' if index == 13 else 'unlabeled' if index == 14 else 'labeled'
                labels.append({'source': f'track-{i}', 'target': f'track-{j}',
                               'label': int(positive) if status == 'labeled' else None,
                               'label_status': status, 'annotation_version': 'synthetic-v1',
                               'review_status': 'synthetic_only',
                               'evidence': [{'start_seconds': start, 'end_seconds': start + 10,
                                             'description': 'Fabricated response; no real video evidence.'}]})
            windows.append({'schema_version': 'interaction-window-v0.1', 'group_id': f'group-{group:03}',
                            'video_id': f'synthetic-video-{group:03}', 'window_start': start,
                            'window_end': start + 10, 'nodes': nodes, 'edges': edges, 'pair_labels': labels})
    return {'dataset_version': f'synthetic-interaction-v1-seed{seed}', 'synthetic': True,
            'purpose': NOTICE, 'generator_seed': seed,
            'feature_spec': 'synthetic-response-proxy-and-quality-v1', 'windows': windows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=Path('data/training-synthetic/samples.json'))
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--groups', type=int, default=15)
    parser.add_argument('--windows-per-video', type=int, default=2)
    args = parser.parse_args()
    try:
        if args.output.exists():
            raise ValueError('output already exists; choose a new output path')
        data = generate_dataset(args.seed, args.groups, args.windows_per_video)
        write_json(args.output, data)
    except (ValueError, OSError) as exc:
        parser.exit(2, f'Error: {exc}\n')
    print(f'{NOTICE}\n{len(data["windows"])} windows -> {args.output}')


if __name__ == '__main__':
    main()
