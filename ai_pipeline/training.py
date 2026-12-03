"""CPU training and held-out evaluation for observable interaction classification."""
import hashlib
import math
from pathlib import Path
import random

import torch
from torch.nn import functional as F
import torch_geometric

from .gnn import RelationGNN, build_graph, load_checkpoint, save_checkpoint
from .training_data import NOTICE, split_dataset, write_json


def classification_metrics(labels, predictions):
    if not labels or len(labels) != len(predictions) or any(v not in (0, 1) for v in labels + predictions):
        raise ValueError('metrics require equal nonempty binary labels and predictions')
    matrix = [[0, 0], [0, 0]]
    for label, prediction in zip(labels, predictions):
        matrix[label][prediction] += 1
    f1 = []
    for c in (0, 1):
        tp, fp, fn = matrix[c][c], matrix[1-c][c], matrix[c][1-c]
        denominator = 2 * tp + fp + fn
        f1.append(2 * tp / denominator if denominator else 0.0)
    return {'accuracy': (matrix[0][0] + matrix[1][1]) / len(labels), 'macro_f1': sum(f1) / 2,
            'confusion_matrix': matrix, 'confusion_matrix_axes': 'rows=true, columns=predicted; order=[0,1]',
            'class_counts': {'0': labels.count(0), '1': labels.count(1)}, 'per_class_f1': f1}


def _prepared(dataset):
    return [(build_graph(s['matrix'], s['features']), torch.tensor(s['pairs'], dtype=torch.long).reshape(-1, 2),
             torch.tensor(s['labels'], dtype=torch.float32)) for s in dataset.samples]


@torch.inference_mode()
def _score(model, prepared, indices):
    model.eval()
    loss, labels, probabilities, strengths = 0.0, [], [], []
    for i in indices:
        graph, pairs, targets = prepared[i]
        if not len(targets):
            continue
        logits = model(graph, pairs)
        if not torch.isfinite(logits).all():
            raise ValueError('nonfinite model output')
        loss += F.binary_cross_entropy_with_logits(logits, targets, reduction='sum').item()
        labels.extend(targets.int().tolist())
        probabilities.extend(logits.sigmoid().tolist())
        strengths.extend(graph.cooccurrence[pairs[:, 0], pairs[:, 1]].tolist())
    if not labels:
        raise ValueError('evaluation split has no labeled candidates')
    return loss / len(labels), labels, probabilities, strengths


def train(dataset, output_dir, epochs=60, seed=42, hidden_dim=16, learning_rate=0.01,
          val_fraction=0.2, test_fraction=0.2):
    if type(epochs) is not int or epochs < 1 or type(hidden_dim) is not int or hidden_dim < 1:
        raise ValueError('epochs and hidden_dim must be positive integers')
    if not math.isfinite(learning_rate) or learning_rate <= 0:
        raise ValueError('learning_rate must be positive and finite')
    output_dir = Path(output_dir)
    if output_dir.exists():
        raise ValueError('output directory already exists; use a new run directory')
    splits = split_dataset(dataset, seed, val_fraction, test_fraction)
    prepared = _prepared(dataset)
    train_features = torch.cat([prepared[i][0].x for i in splits['train']])
    mean, std = train_features.mean(0), train_features.std(0, unbiased=False)
    std = torch.where(std < 1e-6, torch.ones_like(std), std)
    if not torch.isfinite(mean).all() or not torch.isfinite(std).all():
        raise ValueError('normalization is nonfinite')
    metadata = {'synthetic': dataset.synthetic, 'purpose': NOTICE if dataset.synthetic else 'Observable interaction experiment; independently evaluate before acceptance.',
                'dataset_version': dataset.dataset_version, 'dataset_fingerprint': dataset.fingerprint,
                'feature_spec': dataset.feature_spec, 'normalization': {'mean': mean.tolist(), 'std': std.tolist()},
                'splits': splits, 'split_groups': {name: sorted({dataset.samples[i]['group_id'] for i in ids}) for name, ids in splits.items()},
                'sample_keys': [[s['video_id'], s['window_start'], s['window_end']] for s in dataset.samples],
                'seed': seed, 'epochs': epochs, 'hidden_dim': hidden_dim, 'learning_rate': learning_rate,
                'val_fraction': val_fraction, 'test_fraction': test_fraction, 'device': 'cpu',
                'torch_version': str(torch.__version__), 'pyg_version': str(torch_geometric.__version__),
                'classification_threshold': 0.5, 'baseline_threshold': 0.5,
                'probability_calibrated': False}
    output_dir.mkdir(parents=True)
    history, best_loss, best_epoch = [], float('inf'), None
    model_version = f'interaction-gnn-v1-{dataset.fingerprint[:12]}-seed{seed}'
    with torch.random.fork_rng(devices=[]):
        torch.manual_seed(seed)
        model = RelationGNN(len(mean), hidden_dim).cpu()
        model.training_metadata = metadata
        optimizer = torch.optim.Adam(model.parameters(), lr=learning_rate)
        rng = random.Random(seed)
        for epoch in range(1, epochs + 1):
            model.train()
            order = list(splits['train'])
            rng.shuffle(order)
            total_loss, count = 0.0, 0
            for i in order:
                graph, pairs, targets = prepared[i]
                if not len(targets):
                    continue
                optimizer.zero_grad()
                logits = model(graph, pairs)
                loss = F.binary_cross_entropy_with_logits(logits, targets)
                if not torch.isfinite(loss):
                    raise ValueError('nonfinite training loss; no valid run completed')
                loss.backward()
                optimizer.step()
                total_loss += loss.item() * len(targets)
                count += len(targets)
            val_loss, labels, probabilities, _ = _score(model, prepared, splits['val'])
            row = {'epoch': epoch, 'train_loss': total_loss / count, 'val_loss': val_loss,
                   'val_metrics': classification_metrics(labels, [int(p >= 0.5) for p in probabilities])}
            history.append(row)
            if val_loss < best_loss:
                best_loss, best_epoch = val_loss, epoch
                metadata.update(best_epoch=epoch, best_val_loss=val_loss)
                save_checkpoint(model, output_dir / 'best.pt', model_version, trained=True)
    report = {'status': 'completed', 'synthetic': dataset.synthetic, 'purpose': metadata['purpose'],
              'real_world_acceptance': False, 'model_version': model_version,
              'best_epoch': best_epoch, 'best_val_loss': best_loss, 'history': history,
              'checkpoint': str(output_dir / 'best.pt'), 'training_metadata': metadata}
    write_json(output_dir / 'training-report.json', report)
    return report


def evaluate(dataset, checkpoint):
    model = load_checkpoint(checkpoint)
    metadata = model.training_metadata
    if not model.trained or not metadata.get('splits'):
        raise ValueError('evaluation requires a training-pipeline checkpoint')
    if metadata.get('dataset_fingerprint') != dataset.fingerprint:
        raise ValueError('dataset fingerprint differs from checkpoint; do not resplit evaluation data')
    if metadata.get('feature_spec') != dataset.feature_spec or metadata.get('synthetic') != dataset.synthetic:
        raise ValueError('feature specification or provenance differs from checkpoint')
    test_indices = metadata['splits']['test']
    loss, labels, probabilities, strengths = _score(model, _prepared(dataset), test_indices)
    predictions = [int(p >= metadata['classification_threshold']) for p in probabilities]
    baseline = [int(s >= metadata['baseline_threshold']) for s in strengths]
    errors, offset = [], 0
    for i in test_indices:
        sample = dataset.samples[i]
        for (a, b), label in zip(sample['pairs'], sample['labels']):
            if predictions[offset] != label and len(errors) < 20:
                errors.append({'video_id': sample['video_id'], 'window_start': sample['window_start'],
                               'source': sample['ids'][a], 'target': sample['ids'][b],
                               'label': label, 'prediction': predictions[offset], 'probability': probabilities[offset]})
            offset += 1
    return {'synthetic': dataset.synthetic, 'purpose': metadata['purpose'], 'real_world_acceptance': False,
            'dataset_version': dataset.dataset_version, 'dataset_fingerprint': dataset.fingerprint,
            'checkpoint_sha256': hashlib.sha256(Path(checkpoint).read_bytes()).hexdigest(),
            'model_version': model.model_version, 'best_epoch': metadata['best_epoch'],
            'feature_spec': dataset.feature_spec, 'device': 'cpu', 'split': 'test',
            'groups': metadata['split_groups']['test'], 'sample_count': len(labels),
            'window_count': len(test_indices), 'filtered_pairs': sum(dataset.samples[i]['filtered_pairs'] for i in test_indices),
            'test_loss': loss, 'classification_threshold': metadata['classification_threshold'],
            'baseline_threshold': metadata['baseline_threshold'], 'probability_calibrated': False,
            'gnn': classification_metrics(labels, predictions),
            'cooccurrence_baseline': classification_metrics(labels, baseline), 'error_examples': errors}
