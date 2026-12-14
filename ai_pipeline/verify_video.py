"""Export single-video YOLOv8/ByteTrack observations and co-occurrence evidence."""
import argparse
import hashlib
import importlib.metadata
import json
from pathlib import Path

from ai_pipeline.cooccurrence import compute_relations
from ai_pipeline.media import iter_frames
from ai_pipeline.tracking import YOLOByteTrack


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True, help='authorized local single-camera video')
    parser.add_argument('--weights', type=Path, required=True, help='local YOLOv8 .pt file')
    parser.add_argument('--output', type=Path, required=True, help='new JSON output path')
    parser.add_argument('--window-seconds', type=float, default=10.0)
    parser.add_argument('--max-frames', type=int, default=300)
    args = parser.parse_args()
    if not args.source.is_file() or args.source.suffix.lower() not in {'.mp4', '.avi', '.mov', '.mkv'}:
        parser.error('source must be an existing single video file')
    if not args.weights.is_file() or args.weights.suffix.lower() != '.pt':
        parser.error('weights must be an existing local .pt file')
    if args.output.exists() or args.output.resolve() in (args.source.resolve(), args.weights.resolve()):
        parser.error('output must be a new file distinct from source and weights')
    try:
        tracker = YOLOByteTrack(args.weights)
        frames = []
        for index, frame in enumerate(iter_frames(args.source, max_frames=args.max_frames)):
            frames.append({'frame_index': index, 'timestamp': frame['timestamp'], 'duration': frame['duration'],
                           'tracks': tracker.track(frame['image'])})
        relations = compute_relations(frames, window_seconds=args.window_seconds)
        result = {'mode': 'yolo', 'synthetic': False, 'identity_scope': 'single_sequence_track',
                  'source_name': args.source.name, 'source_sha256': sha256(args.source),
                  'weights_name': args.weights.name, 'weights_sha256': sha256(args.weights),
                  'ultralytics_version': importlib.metadata.version('ultralytics'),
                  'window_seconds': args.window_seconds, 'frames_processed': len(frames),
                  'coordinate_system': 'normalized_image_xyxy', 'frames': frames, 'relations': relations}
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open('x', encoding='utf-8') as stream:
            json.dump(result, stream, ensure_ascii=False, indent=2, allow_nan=False)
    except (ImportError, OSError, ValueError, importlib.metadata.PackageNotFoundError) as exc:
        parser.exit(2, f'Error: {exc}\n')
    print(f"Processed {len(frames)} frames; wrote {len(relations)} window relations to {args.output}")


if __name__ == '__main__':
    main()
