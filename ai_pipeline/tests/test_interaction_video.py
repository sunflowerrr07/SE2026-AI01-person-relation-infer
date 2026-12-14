import json

import cv2


def test_generated_synthetic_video_and_window_json_match(tmp_path):
    from ai_pipeline.generate_interaction_video import generate_demo
    from ai_pipeline.training_data import load_dataset

    video_path, annotation_path = generate_demo(tmp_path / 'demo')
    document = json.loads(annotation_path.read_text(encoding='utf-8'))
    dataset = load_dataset(annotation_path)
    assert document['synthetic'] is True
    assert document['purpose'].startswith('Synthetic pipeline verification only')
    assert len(document['windows']) == 1
    window = document['windows'][0]
    assert window['window_end'] == 10.0
    labels = {(row['source'], row['target']): row['label'] for row in window['pair_labels']}
    assert labels == {('track-1', 'track-2'): 1,
                      ('track-1', 'track-3'): 0,
                      ('track-2', 'track-3'): 0}
    assert all('evidence' in row and row['evidence'] for row in window['pair_labels'])
    assert len(window['edges']) == 3
    assert len(dataset.samples) == 1
    assert len(dataset.samples[0]['features'][0]) == 4

    capture = cv2.VideoCapture(str(video_path))
    assert capture.isOpened()
    assert int(capture.get(cv2.CAP_PROP_FRAME_COUNT)) == 100
    assert capture.get(cv2.CAP_PROP_FPS) == 10
    ok, frame = capture.read()
    capture.release()
    assert ok and frame.shape == (360, 640, 3)


def test_video_generator_refuses_to_overwrite_existing_output(tmp_path):
    from ai_pipeline.generate_interaction_video import generate_demo
    import pytest

    output = tmp_path / 'demo'
    output.mkdir()
    with pytest.raises(FileExistsError):
        generate_demo(output)
