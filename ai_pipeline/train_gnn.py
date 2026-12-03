"""Train RelationGNN on CPU; select weights using validation loss only."""
import argparse
from pathlib import Path

import torch

from .training import train
from .training_data import load_dataset


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, default=Path('data/training'))
    parser.add_argument('--output-dir', type=Path, default=Path('data/gnn-training/run-001'))
    parser.add_argument('--epochs', type=int, default=60)
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--hidden-dim', type=int, default=16)
    parser.add_argument('--learning-rate', type=float, default=0.01)
    parser.add_argument('--val-fraction', type=float, default=0.2)
    parser.add_argument('--test-fraction', type=float, default=0.2)
    args = parser.parse_args()
    try:
        if args.input.is_dir() and args.output_dir.resolve().is_relative_to(args.input.resolve()):
            raise ValueError('output must be outside the dataset directory')
        torch.set_num_threads(1)
        result = train(load_dataset(args.input), args.output_dir, args.epochs, args.seed, args.hidden_dim,
                       args.learning_rate, args.val_fraction, args.test_fraction)
    except (ValueError, OSError) as exc:
        parser.exit(2, f'Error: {exc}\n')
    print(f'{result["purpose"]}\nCPU training completed; best epoch={result["best_epoch"]}; checkpoint={result["checkpoint"]}')


if __name__ == '__main__':
    main()
