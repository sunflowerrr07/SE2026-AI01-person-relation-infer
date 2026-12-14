from math import isfinite
from pathlib import Path
import os
from neo4j import GraphDatabase
from .main import create_app
from .repositories import InMemoryGraphRepository, Neo4jRepository


def create_from_environment():
    return create_configured_app(os.environ)


def create_configured_app(environ):
    token = environ.get('API_TOKEN', '')
    user = environ.get('API_USER', '')
    if not token or not user:
        raise ValueError('API_TOKEN and API_USER are required')
    mode = environ.get('GRAPH_REPOSITORY', 'memory')
    if mode == 'memory':
        repository = InMemoryGraphRepository()
    elif mode == 'neo4j':
        uri, username, password = (environ.get(k) for k in ('NEO4J_URI', 'NEO4J_USER', 'NEO4J_PASSWORD'))
        if not all((uri, username, password)):
            raise ValueError('Neo4j configuration is incomplete')
        driver = GraphDatabase.driver(uri, auth=(username, password))
        driver.verify_connectivity()
        repository = Neo4jRepository(driver, environ.get('NEO4J_DATABASE', 'neo4j'))
        repository.ensure_schema()
    else:
        raise ValueError('unknown graph repository')
    yolo_weights = environ.get('YOLO_WEIGHTS', '').strip() or None
    pipeline_mode = environ.get('PIPELINE_MODE', '').strip().lower() or 'yolo'
    if pipeline_mode not in ('mock', 'yolo'):
        raise ValueError('PIPELINE_MODE must be mock or yolo')
    if pipeline_mode == 'yolo':
        if not yolo_weights:
            project_root = Path(__file__).resolve().parents[2]
            for candidate in (project_root / 'models' / 'yolov8n.pt', project_root / 'yolov8n.pt'):
                if candidate.is_file():
                    yolo_weights = str(candidate)
                    break
        if not yolo_weights or not Path(yolo_weights).is_file():
            raise ValueError('YOLO_WEIGHTS must point to an existing local .pt file when PIPELINE_MODE=yolo (set PIPELINE_MODE=mock explicitly for synthetic mode)')
    gnn_checkpoint = environ.get('GNN_CHECKPOINT', '').strip() or None
    if gnn_checkpoint and not Path(gnn_checkpoint).is_file():
        raise ValueError('GNN_CHECKPOINT must point to an existing checkpoint file')
    window_raw = environ.get('PIPELINE_WINDOW_SECONDS', '').strip()
    window_seconds = None
    if window_raw:
        window_seconds = float(window_raw)
        if not isfinite(window_seconds) or window_seconds <= 0:
            raise ValueError('PIPELINE_WINDOW_SECONDS must be a positive number')
    max_frames_raw = environ.get('PIPELINE_MAX_FRAMES', '').strip()
    max_frames = 300
    if max_frames_raw:
        max_frames = int(max_frames_raw)
        if max_frames <= 0:
            raise ValueError('PIPELINE_MAX_FRAMES must be a positive integer')
    directory = Path(environ.get('APP_DATA_DIR', 'data'))
    directory.mkdir(parents=True, exist_ok=True)
    return create_app(
        repository=repository,
        audit_path=directory / 'audit.sqlite3',
        task_path=directory / 'tasks.sqlite3',
        tokens={token: (user, environ.get('API_ROLE', 'analyst'))},
        pipeline_mode=pipeline_mode,
        yolo_weights=yolo_weights,
        gnn_checkpoint=gnn_checkpoint,
        window_seconds=window_seconds,
        max_frames=max_frames,
    )
