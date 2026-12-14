"""Render a reproducible, explicitly synthetic interaction clip and aligned annotation JSON."""
import argparse
import json
from math import hypot, sin, tau
from pathlib import Path

import cv2
import numpy as np

from .cooccurrence import compute_relations
from .training_data import NOTICE, write_json

WIDTH, HEIGHT, FPS, DURATION = 640, 360, 10, 10
PALETTE = ((73, 166, 255), (95, 217, 155), (255, 177, 92))  # BGR


def _position(track, t):
    if track == 1:
        return 0.29 + 0.009 * sin(tau * t / 10)
    if track == 2:
        return 0.52 - 0.009 * sin(tau * t / 10)
    return 0.79 + 0.012 * sin(tau * t / 5)


def _bbox(track, t):
    cx = _position(track, t)
    return [cx - 0.045, 0.27, cx + 0.045, 0.78]


def _person(frame, track, t):
    x = int(_position(track, t) * WIDTH)
    color = PALETTE[track - 1]
    bob = int(3 * sin(tau * t / 2 + track))
    head = (x, 127 + bob)
    shoulder = (x, 168 + bob)
    hip = (x, 226 + bob)
    cv2.circle(frame, head, 17, color, 3, cv2.LINE_AA)
    cv2.line(frame, shoulder, hip, color, 4, cv2.LINE_AA)
    cv2.line(frame, hip, (x - 20, 271 + bob), color, 4, cv2.LINE_AA)
    cv2.line(frame, hip, (x + 20, 271 + bob), color, 4, cv2.LINE_AA)

    waving = track in (1, 2) and 2 <= t < 5.2
    phase = tau * (t - 2) * 1.5
    amp = 10 * sin(phase)
    if track == 1:
        left_hand = (x - 34, 201 + bob)
        right_hand = (x + 40, (137 if waving else 199) + bob + int(amp if waving else 0))
    elif track == 2:
        left_hand = (x - 40, (137 if waving else 199) + bob - int(amp if waving else 0))
        right_hand = (x + 34, 201 + bob)
    else:
        left_hand = (x - 32, 207 + bob)
        right_hand = (x + 32, 207 + bob)
    cv2.line(frame, (x - 5, 174 + bob), left_hand, color, 4, cv2.LINE_AA)
    cv2.line(frame, (x + 5, 174 + bob), right_hand, color, 4, cv2.LINE_AA)
    cv2.circle(frame, head, 3, color, -1, cv2.LINE_AA)
    cv2.putText(frame, f'Track {track}', (x - 36, 300), cv2.FONT_HERSHEY_SIMPLEX,
                0.58, color, 2, cv2.LINE_AA)
    if track == 3:
        cv2.putText(frame, 'reading', (x - 32, 321), cv2.FONT_HERSHEY_SIMPLEX,
                    0.42, (195, 205, 215), 1, cv2.LINE_AA)


def _frame(t):
    frame = np.full((HEIGHT, WIDTH, 3), (28, 25, 22), dtype=np.uint8)
    for y in range(HEIGHT):
        frame[y, :] = (28 + y // 38, 25 + y // 42, 22 + y // 48)
    cv2.rectangle(frame, (0, 0), (WIDTH, 52), (24, 21, 19), -1)
    cv2.putText(frame, 'SYNTHETIC SAMPLE  /  NOT REAL FOOTAGE', (18, 32),
                cv2.FONT_HERSHEY_SIMPLEX, 0.66, (230, 232, 235), 2, cv2.LINE_AA)
    cv2.line(frame, (0, 277), (WIDTH, 277), (100, 105, 110), 1, cv2.LINE_AA)
    for track in (1, 2, 3):
        _person(frame, track, t)
    cv2.rectangle(frame, (12, 329), (WIDTH - 12, HEIGHT - 10), (35, 31, 29), -1)
    cv2.putText(frame, '1 <-> 2  reciprocal wave      Track 3  independent', (23, 351),
                cv2.FONT_HERSHEY_SIMPLEX, 0.48, (225, 225, 225), 1, cv2.LINE_AA)
    cv2.putText(frame, f'{t:04.1f}s', (WIDTH - 74, 78), cv2.FONT_HERSHEY_SIMPLEX,
                0.55, (210, 210, 210), 1, cv2.LINE_AA)
    return frame


def generate_demo(output_dir):
    output_dir = Path(output_dir)
    if output_dir.exists():
        raise FileExistsError(f'output directory already exists: {output_dir}')
    output_dir.mkdir(parents=True)
    video_path = output_dir / 'interaction-demo.mp4'
    annotation_path = output_dir / 'samples.json'
    writer = cv2.VideoWriter(str(video_path), cv2.VideoWriter_fourcc(*'mp4v'), FPS, (WIDTH, HEIGHT))
    if not writer.isOpened():
        writer.release()
        raise OSError('MP4 video encoder is unavailable')

    frames, centers = [], {track: [] for track in (1, 2, 3)}
    try:
        for frame_index in range(FPS * DURATION):
            timestamp = frame_index / FPS
            tracks = []
            for track in (1, 2, 3):
                box = _bbox(track, timestamp)
                tracks.append({'track_id': f'track-{track}', 'bbox': box})
                centers[track].append(((box[0] + box[2]) / 2, (box[1] + box[3]) / 2))
            frames.append({'timestamp': timestamp, 'duration': 1 / FPS, 'tracks': tracks})
            writer.write(_frame(timestamp))
    finally:
        writer.release()

    relations = compute_relations(frames, window_seconds=DURATION)
    nodes = []
    for track in (1, 2, 3):
        path_length = sum(hypot(b[0] - a[0], b[1] - a[1])
                          for a, b in zip(centers[track], centers[track][1:]))
        nodes.append({'id': f'track-{track}', 'features': [
            sum(point[0] for point in centers[track]) / len(centers[track]),
            sum(point[1] for point in centers[track]) / len(centers[track]),
            path_length, len(centers[track]) / len(frames)]})
    edges = [{'source': row['source'], 'target': row['target'], 'weight': row['strength'],
              'co_occurrence_count': row['co_occurrence_count'],
              'total_duration_seconds': row['total_duration_seconds'],
              'avg_normalized_distance': row['avg_normalized_distance'],
              'algorithm_version': row['algorithm_version']} for row in relations]
    pair_labels = [
        {'source': 'track-1', 'target': 'track-2', 'label': 1, 'label_status': 'labeled',
         'annotation_version': 'synthetic-scripted-v1', 'review_status': 'synthetic_scripted',
         'evidence': [{'start_seconds': 2.0, 'end_seconds': 5.2, 'start_frame': 20, 'end_frame_exclusive': 52,
                       'description': 'Track 1 raises an arm and Track 2 reciprocates with a raised arm in the same interval.'}]},
        {'source': 'track-1', 'target': 'track-3', 'label': 0, 'label_status': 'labeled',
         'annotation_version': 'synthetic-scripted-v1', 'review_status': 'synthetic_scripted',
         'evidence': [{'start_seconds': 0.0, 'end_seconds': 10.0, 'start_frame': 0, 'end_frame_exclusive': 100,
                       'description': 'Track 3 reads independently throughout; no reciprocal response with Track 1 is scripted.'}]},
        {'source': 'track-2', 'target': 'track-3', 'label': 0, 'label_status': 'labeled',
         'annotation_version': 'synthetic-scripted-v1', 'review_status': 'synthetic_scripted',
         'evidence': [{'start_seconds': 0.0, 'end_seconds': 10.0, 'start_frame': 0, 'end_frame_exclusive': 100,
                       'description': 'Track 3 reads independently throughout; no reciprocal response with Track 2 is scripted.'}]}
    ]
    document = {'dataset_version': 'synthetic-interaction-video-v1', 'feature_spec':
                'synthetic-video-track-v1:mean_bbox_center_xy,total_normalized_path_length,observed_fraction',
                'synthetic': True, 'purpose': NOTICE,
                'media': {'path': video_path.name, 'fps': FPS, 'width': WIDTH, 'height': HEIGHT,
                          'duration_seconds': DURATION, 'renderer': 'OpenCV vector animation'},
                'windows': [{'schema_version': 'interaction-window-v0.1', 'group_id': 'synthetic-demo-group-001',
                             'video_id': 'synthetic-demo-video-001', 'window_start': 0.0,
                             'window_end': float(DURATION), 'nodes': nodes, 'edges': edges,
                             'pair_labels': pair_labels}]}
    write_json(annotation_path, document)
    return video_path, annotation_path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, default=Path('data/interaction-demo-001'))
    args = parser.parse_args()
    try:
        video, annotations = generate_demo(args.output_dir)
    except (FileExistsError, OSError, ValueError) as exc:
        parser.exit(2, f'Error: {exc}\n')
    print(f'{NOTICE}\nVideo: {video}\nAnnotations and features: {annotations}')


if __name__ == '__main__':
    main()
