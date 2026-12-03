import copy
import json

import pytest


def dataset(seed=42):
    from ai_pipeline.generate_training_data import generate_dataset
    return generate_dataset(seed=seed, groups=9, windows_per_video=2)


def load(tmp_path, content):
    from ai_pipeline.training_data import load_dataset
    path = tmp_path / 'samples.json'
    path.write_text(json.dumps(content), encoding='utf-8')
    return load_dataset(path)


def test_generator_reproducible_and_filters_unknown_pairs(tmp_path):
    a = dataset()
    assert a == dataset()
    assert a != dataset(43)
    data = load(tmp_path, a)
    assert data.synthetic is True
    assert len(data.samples) == 18
    sample = data.samples[0]
    assert len(sample['labels']) == 13
    assert set(sample['labels']) == {0, 1}
    assert sample['filtered_pairs'] == 2
    # Explicit candidates include observed negatives and zero-weight nonedges.
    assert any(sample['matrix'][i][j] == 0 for i, j in sample['pairs'])


def test_split_is_group_and_video_disjoint(tmp_path):
    from ai_pipeline.training_data import split_dataset
    data = load(tmp_path, dataset())
    splits = split_dataset(data, seed=42)
    assert splits == split_dataset(data, seed=42)
    assert all(splits.values())
    groups = [{data.samples[i]['group_id'] for i in indices} for indices in splits.values()]
    assert not groups[0] & groups[1] and not groups[0] & groups[2] and not groups[1] & groups[2]
    videos = [{data.samples[i]['video_id'] for i in indices} for indices in splits.values()]
    assert sum(map(len, videos)) == 9


@pytest.mark.parametrize('mutation', ['duplicate_pair', 'self_edge', 'nan', 'bad_label', 'unknown_status',
                                      'duplicate_window', 'video_group', 'dimension', 'missing_provenance'])
def test_invalid_dataset_is_rejected(tmp_path, mutation):
    content = copy.deepcopy(dataset())
    w = content['windows'][0]
    if mutation == 'duplicate_pair':
        w['pair_labels'].append(dict(w['pair_labels'][0]))
    elif mutation == 'self_edge':
        w['edges'][0]['target'] = w['edges'][0]['source']
    elif mutation == 'nan':
        w['nodes'][0]['features'][0] = float('nan')
    elif mutation == 'bad_label':
        w['pair_labels'][0]['label'] = True
    elif mutation == 'unknown_status':
        w['pair_labels'][0]['label_status'] = 'maybe'
    elif mutation == 'duplicate_window':
        content['windows'].append(copy.deepcopy(w))
    elif mutation == 'video_group':
        content['windows'][1]['group_id'] = 'another-group'
    elif mutation == 'dimension':
        w['nodes'][0]['features'].append(3)
    else:
        del content['synthetic']
    with pytest.raises(ValueError):
        load(tmp_path, content)


def test_insufficient_groups_and_empty_supervision_fail(tmp_path):
    from ai_pipeline.training_data import split_dataset
    content = dataset()
    content['windows'] = content['windows'][:2]
    with pytest.raises(ValueError, match='groups'):
        split_dataset(load(tmp_path, content))
    content = dataset()
    for w in content['windows']:
        for p in w['pair_labels']:
            p.update(label=None, label_status='unlabeled')
    with pytest.raises(ValueError, match='labeled'):
        split_dataset(load(tmp_path, content))
