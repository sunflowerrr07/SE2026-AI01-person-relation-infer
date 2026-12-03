import copy
import json

import pytest
import torch

from ai_pipeline.gnn import RelationGNN, build_graph, load_checkpoint, predict_relations
from ai_pipeline.tests.test_training_data import dataset, load


def test_metrics_hand_calculated_and_fixed_two_class_macro():
    from ai_pipeline.training import classification_metrics
    result = classification_metrics([0, 0, 1, 1], [0, 1, 1, 1])
    assert result['confusion_matrix'] == [[1, 1], [0, 2]]
    assert result['accuracy'] == 0.75
    assert result['macro_f1'] == pytest.approx((2 / 3 + 4 / 5) / 2)
    assert classification_metrics([0, 0], [0, 0])['macro_f1'] == 0.5
    with pytest.raises(ValueError):
        classification_metrics([], [])


def test_training_best_checkpoint_normalization_and_independent_evaluation(tmp_path):
    from ai_pipeline.training import train, evaluate, _score, _prepared
    torch.set_num_threads(1)
    data = load(tmp_path, dataset())
    report = train(data, tmp_path / 'run', epochs=6, seed=7, hidden_dim=4)
    path = tmp_path / 'run' / 'best.pt'
    model = load_checkpoint(path)
    metadata = model.training_metadata
    assert model.trained
    assert report['best_val_loss'] == min(row['val_loss'] for row in report['history'])
    assert metadata['best_epoch'] == report['best_epoch']
    restored_val_loss, _, _, _ = _score(model, _prepared(data), metadata['splits']['val'])
    assert restored_val_loss == pytest.approx(report['best_val_loss'])
    train_rows = [row for i in metadata['splits']['train'] for row in data.samples[i]['features']]
    expected_mean = torch.tensor(train_rows).mean(0)
    assert metadata['normalization']['mean'] == pytest.approx(expected_mean.tolist())
    assert metadata['dataset_fingerprint'] == data.fingerprint
    sample = data.samples[0]
    actual = predict_relations(model, sample['matrix'], sample['features'], sample['ids'], sample['pairs'])
    assert all(p['training_synthetic'] and p['uncertain'] for p in actual)
    graph = build_graph(sample['matrix'], sample['features'])
    graph.x = (graph.x - expected_mean) / torch.tensor(metadata['normalization']['std'])
    raw_model = RelationGNN(model.input_dim, model.hidden_dim)
    raw_model.load_state_dict(model.state_dict())
    with torch.no_grad():
        expected = raw_model(graph, torch.tensor(sample['pairs'])).sigmoid().tolist()
    assert [p['probability'] for p in actual] == pytest.approx(expected)
    with torch.random.fork_rng():
        torch.manual_seed(7)
        initial = RelationGNN(2, 4)
    assert not torch.equal(model.conv1.lin.weight, initial.conv1.lin.weight)
    result = evaluate(data, path)
    assert result['synthetic'] and result['real_world_acceptance'] is False
    assert result['sample_count'] == sum(len(data.samples[i]['labels']) for i in metadata['splits']['test'])
    assert sum(map(sum, result['gnn']['confusion_matrix'])) == result['sample_count']
    assert 'macro_f1' in result['cooccurrence_baseline']
    assert result['error_examples'] is not None
    assert json.loads((tmp_path / 'run' / 'training-report.json').read_text())['best_epoch'] == report['best_epoch']
    duplicate = train(data, tmp_path / 'repeat', epochs=6, seed=7, hidden_dim=4)
    assert duplicate['history'] == report['history']
    modified = copy.deepcopy(data)
    modified.fingerprint = 'changed'
    with pytest.raises(ValueError, match='fingerprint'):
        evaluate(modified, path)
    with pytest.raises(ValueError, match='output'):
        train(data, tmp_path / 'run', epochs=1)


def test_normalization_is_saved_through_existing_checkpoint_api(tmp_path):
    from ai_pipeline.gnn import save_checkpoint
    model = RelationGNN(2, 4)
    model.training_metadata = {'normalization': {'mean': [2.0, 3.0], 'std': [1.0, 2.0]},
                               'synthetic': False}
    path = tmp_path / 'checkpoint.pt'
    save_checkpoint(model, path, 'normalized-v1', trained=True)
    restored = load_checkpoint(path)
    assert restored.training_metadata == model.training_metadata


@pytest.mark.parametrize('kwargs', [{'epochs': 0}, {'learning_rate': float('nan')}, {'hidden_dim': 0}])
def test_invalid_training_configuration_fails_before_output(tmp_path, kwargs):
    from ai_pipeline.training import train
    with pytest.raises(ValueError):
        train(load(tmp_path, dataset()), tmp_path / 'bad', **kwargs)
    assert not (tmp_path / 'bad').exists()


def test_legacy_checkpoint_still_loads_without_normalization(tmp_path):
    model = RelationGNN(2, 4)
    path = tmp_path / 'legacy.pt'
    torch.save({'input_dim': 2, 'hidden_dim': 4, 'model_version': 'legacy',
                'trained': False, 'state_dict': model.state_dict()}, path)
    restored = load_checkpoint(path)
    assert restored.training_metadata == {}
    assert restored.model_version == 'legacy'
    sample = dataset()['windows'][0]
    features = [n['features'] for n in sample['nodes']]
    graph = build_graph([[0] * 6 for _ in range(6)], features)
    pairs = torch.tensor([[0, 1]])
    with torch.no_grad():
        assert torch.equal(restored(graph, pairs), model(graph, pairs))


def test_real_dataset_provenance_is_not_changed_to_synthetic(tmp_path):
    from ai_pipeline.training import train, evaluate
    # Structurally exercises the real-data branch; fabricated fixture is NOT a real evaluation.
    content = dataset()
    content.update(synthetic=False, dataset_version='test-fixture-not-real-data')
    data = load(tmp_path, content)
    train(data, tmp_path / 'fixture-run', epochs=1, hidden_dim=4)
    result = evaluate(data, tmp_path / 'fixture-run' / 'best.pt')
    assert result['synthetic'] is False
    assert result['real_world_acceptance'] is False
