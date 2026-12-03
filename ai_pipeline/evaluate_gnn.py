"""Evaluate the frozen test split and a fixed cooccurrence-threshold baseline."""
import argparse
import json
from pathlib import Path

import torch

from .training import evaluate
from .training_data import load_dataset, write_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, default=Path('data/training'))
    parser.add_argument('--checkpoint', type=Path, required=True)
    parser.add_argument('--output', type=Path, default=Path('data/gnn-evaluation.json'))
    args = parser.parse_args()
    try:
        if args.output.exists() or args.output.resolve() in (args.input.resolve(), args.checkpoint.resolve()):
            raise ValueError('output must be a new file, separate from inputs/checkpoint')
        if args.input.is_dir() and args.output.resolve().is_relative_to(args.input.resolve()):
            raise ValueError('output must be outside the dataset directory')
        torch.set_num_threads(1)
        result = evaluate(load_dataset(args.input), args.checkpoint)
        write_json(args.output, result)
    except (ValueError, OSError, KeyError) as exc:
        parser.exit(2, f'Error: {exc}\n')
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
