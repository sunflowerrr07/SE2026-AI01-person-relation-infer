import json
import sys

import pytest


def invoke(monkeypatch, module, args):
    monkeypatch.setattr(sys, 'argv', ['command', *map(str, args)])
    module.main()


def test_cli_generate_train_evaluate_and_refuse_overwriting(tmp_path, monkeypatch, capsys):
    from ai_pipeline import generate_training_data, train_gnn, evaluate_gnn
    data_dir, run = tmp_path / 'samples', tmp_path / 'run'
    data = data_dir / 'data.json'
    invoke(monkeypatch, generate_training_data, ['--output', data, '--groups', 6])
    invoke(monkeypatch, train_gnn, ['--input', data_dir, '--output-dir', run, '--epochs', 2, '--hidden-dim', 4])
    output = run / 'evaluation.json'
    invoke(monkeypatch, evaluate_gnn, ['--input', data_dir, '--checkpoint', run / 'best.pt', '--output', output])
    result = json.loads(output.read_text())
    assert result['synthetic'] is True
    assert result['sample_count'] == 26
    assert 'Synthetic pipeline verification only' in capsys.readouterr().out
    for module, args in [
        (generate_training_data, ['--output', data]),
        (train_gnn, ['--input', data_dir, '--output-dir', run]),
        (train_gnn, ['--input', data_dir, '--output-dir', data_dir / 'run']),
        (evaluate_gnn, ['--input', data_dir, '--checkpoint', run / 'best.pt', '--output', output]),
        (evaluate_gnn, ['--input', data_dir, '--checkpoint', run / 'best.pt', '--output', data_dir / 'eval.json']),
    ]:
        with pytest.raises(SystemExit) as exc:
            invoke(monkeypatch, module, args)
        assert exc.value.code == 2


def test_cli_reports_bad_input_without_traceback(tmp_path, monkeypatch, capsys):
    from ai_pipeline import generate_training_data, train_gnn, evaluate_gnn
    for module, args in [
        (generate_training_data, ['--output', tmp_path / 'bad.json', '--groups', 1]),
        (train_gnn, ['--input', tmp_path / 'missing.json', '--output-dir', tmp_path / 'run']),
        (evaluate_gnn, ['--input', tmp_path / 'missing.json', '--checkpoint', tmp_path / 'missing.pt']),
    ]:
        with pytest.raises(SystemExit) as exc:
            invoke(monkeypatch, module, args)
        assert exc.value.code == 2
    assert 'Error:' in capsys.readouterr().err
