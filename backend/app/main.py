import hmac
import json
import sqlite3
from uuid import uuid4
from pathlib import Path

from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, Header, HTTPException, Request, Query, UploadFile
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from neo4j.exceptions import ServiceUnavailable, SessionExpired, Neo4jError

from .audit import PersistentAuditLog


class TaskInput(BaseModel):
    media_id: str = Field(min_length=1, max_length=128)


class GraphInput(BaseModel):
    task_id: str = Field(min_length=1, max_length=128)
    properties: dict = Field(default_factory=dict)


def _select_entity_features(info, input_dim):
    mean_x, mean_y = info['mean_center']
    if input_dim == 2:
        return [float(mean_x), float(mean_y)]
    if input_dim == 4:
        return [float(mean_x), float(mean_y), float(info.get('path_length', 0.0)), float(info.get('observed_fraction', 0.0))]
    features = info.get('features')
    if isinstance(features, list) and len(features) == input_dim:
        return [float(v) for v in features]
    raise ValueError(f'GNN expects {input_dim} features per entity')


def create_app(*, repository, audit_path, task_path, tokens,
               pipeline_mode='yolo', yolo_weights=None, gnn_checkpoint=None,
               window_seconds=None, max_frames=300):
    if pipeline_mode not in ('mock', 'yolo'):
        raise ValueError('pipeline_mode must be mock or yolo')
    effective_window_seconds = (10.0 if pipeline_mode == 'yolo' else 1.0) if window_seconds is None else float(window_seconds)
    app = FastAPI()
    app.add_middleware(CORSMiddleware, allow_origins=['http://localhost:5173', 'http://127.0.0.1:5173'], allow_methods=['GET', 'POST', 'PUT', 'DELETE', 'OPTIONS'], allow_headers=['Authorization', 'Content-Type'])
    audit = PersistentAuditLog(audit_path)
    with sqlite3.connect(task_path) as db:
        db.execute('CREATE TABLE IF NOT EXISTS tasks (id TEXT PRIMARY KEY, owner TEXT NOT NULL, media_id TEXT NOT NULL, status TEXT NOT NULL)')
        columns = {row[1] for row in db.execute('PRAGMA table_info(tasks)')}
        for name, definition in [('progress', 'INTEGER NOT NULL DEFAULT 0'), ('result', 'TEXT'), ('error', 'TEXT')]:
            if name not in columns:
                db.execute(f'ALTER TABLE tasks ADD COLUMN {name} {definition}')
        db.execute('CREATE TABLE IF NOT EXISTS media (id TEXT PRIMARY KEY, owner TEXT NOT NULL, path TEXT NOT NULL)')

    def envelope(request, data, code=0):
        return {'request_id': request.state.request_id, 'code': code, 'data': data}

    @app.middleware('http')
    async def audit_request(request: Request, call_next):
        request.state.request_id = uuid4().hex
        request.state.actor = 'anonymous'
        response = await call_next(request)
        audit.record(actor=request.state.actor, action=request.method, target=request.url.path,
                     outcome='denied' if response.status_code in (401, 403) else ('success' if response.status_code < 400 else 'error'),
                     details={'status': response.status_code, 'request_id': request.state.request_id})
        response.headers['X-Request-ID'] = request.state.request_id
        return response

    @app.exception_handler(HTTPException)
    async def handle_http(request, exc):
        return JSONResponse(status_code=exc.status_code, content=envelope(request, None, exc.status_code * 100 + 1))

    @app.exception_handler(ServiceUnavailable)
    @app.exception_handler(SessionExpired)
    async def handle_database_unavailable(request, exc):
        return JSONResponse(status_code=503, content=envelope(request, None, 50301))

    @app.exception_handler(Neo4jError)
    async def handle_database_error(request, exc):
        status = 504 if 'TransactionTimedOut' in (exc.code or '') else 503
        return JSONResponse(status_code=status, content=envelope(request, None, status * 100 + 1))

    def principal(request: Request, authorization: str = Header(default='')):
        prefix = 'Bearer '
        supplied = authorization[len(prefix):] if authorization.startswith(prefix) else ''
        match = next((value for key, value in tokens.items() if supplied and hmac.compare_digest(key, supplied)), None)
        if not match:
            raise HTTPException(401)
        request.state.actor = match[0]
        return match

    def role(user, allowed):
        if user[1] not in allowed:
            raise HTTPException(403)

    def task_row(task_id, user):
        with sqlite3.connect(task_path) as db:
            row = db.execute('SELECT id, owner, media_id, status, progress, error FROM tasks WHERE id = ?', (task_id,)).fetchone()
        if not row:
            raise HTTPException(404)
        if row[1] != user[0] and user[1] != 'admin':
            raise HTTPException(403)
        return dict(zip(('task_id', 'owner', 'media_id', 'status', 'progress', 'error'), row))

    @app.get('/health')
    def health(request: Request):
        return envelope(request, {'status': 'ok', 'pipeline_mode': pipeline_mode, 'gnn_checkpoint_loaded': bool(gnn_checkpoint)})

    @app.post('/api/v1/tasks/analyze', status_code=201)
    def create_task(body: TaskInput, request: Request, user=Depends(principal)):
        role(user, {'analyst', 'admin'})
        task = uuid4().hex
        with sqlite3.connect(task_path) as db:
            db.execute('INSERT INTO tasks (id, owner, media_id, status) VALUES (?, ?, ?, ?)', (task, user[0], body.media_id, 'queued'))
        return envelope(request, task_row(task, user))

    @app.get('/api/v1/tasks')
    def list_tasks(request: Request, user=Depends(principal)):
        role(user, {'analyst', 'admin'})
        with sqlite3.connect(task_path) as db:
            if user[1] == 'admin':
                rows = db.execute('SELECT id FROM tasks ORDER BY rowid DESC LIMIT 100').fetchall()
            else:
                rows = db.execute('SELECT id FROM tasks WHERE owner = ? ORDER BY rowid DESC LIMIT 100', (user[0],)).fetchall()
        return envelope(request, [task_row(row[0], user) for row in rows])

    @app.post('/api/v1/media', status_code=201)
    async def upload_media(request: Request, file: UploadFile = File(...), authorized: bool = Form(...), user=Depends(principal)):
        role(user, {'analyst', 'admin'})
        if not authorized:
            raise HTTPException(403)
        extension = Path(file.filename or '').suffix.lower()
        if extension not in {'.png', '.jpg', '.jpeg', '.mp4', '.avi', '.mov'}:
            raise HTTPException(422)
        content = await file.read(16 * 1024 * 1024 + 1)
        if not content or len(content) > 16 * 1024 * 1024:
            raise HTTPException(422)
        import cv2
        import numpy as np
        if extension in {'.png', '.jpg', '.jpeg'} and cv2.imdecode(np.frombuffer(content, dtype=np.uint8), cv2.IMREAD_COLOR) is None:
            raise HTTPException(422)
        media_id = uuid4().hex
        directory = Path(task_path).parent / 'media'
        directory.mkdir(parents=True, exist_ok=True)
        destination = directory / (media_id + extension)
        destination.write_bytes(content)
        if extension in {'.mp4', '.avi', '.mov'}:
            capture = cv2.VideoCapture(str(destination))
            try:
                valid, _ = capture.read()
            finally:
                capture.release()
            if not valid:
                destination.unlink(missing_ok=True)
                raise HTTPException(422)
        with sqlite3.connect(task_path) as db:
            db.execute('INSERT INTO media VALUES (?, ?, ?)', (media_id, user[0], str(destination)))
        return envelope(request, {'media_id': media_id})

    @app.get('/api/v1/tasks/{task_id}')
    def get_task(task_id: str, request: Request, user=Depends(principal)):
        return envelope(request, task_row(task_id, user))

    def transition(task_id, user, before, after):
        task_row(task_id, user)
        with sqlite3.connect(task_path) as db:
            cursor = db.execute('UPDATE tasks SET status = ? WHERE id = ? AND status = ?', (after, task_id, before))
            if cursor.rowcount != 1:
                raise HTTPException(409)
        return task_row(task_id, user)

    @app.post('/api/v1/tasks/{task_id}/cancel')
    def cancel(task_id: str, request: Request, user=Depends(principal)):
        return envelope(request, transition(task_id, user, 'queued', 'cancelled'))

    @app.post('/api/v1/tasks/{task_id}/retry')
    def retry(task_id: str, request: Request, user=Depends(principal)):
        return envelope(request, transition(task_id, user, 'cancelled', 'queued'))

    def run_demo(task_id, path):
        inserted_persons = []
        try:
            from ai_pipeline.run import run_pipeline
            from ai_pipeline.gnn import RelationGNN, load_checkpoint
            from ai_pipeline.gnn_run import infer_m2_report
            import torch
            with sqlite3.connect(task_path) as db:
                db.execute('UPDATE tasks SET progress = 20 WHERE id = ?', (task_id,))
            report = run_pipeline(
                path,
                mode=pipeline_mode,
                window_seconds=effective_window_seconds,
                max_frames=max_frames,
                weights=yolo_weights,
            )
            with sqlite3.connect(task_path) as db:
                db.execute('UPDATE tasks SET progress = 60 WHERE id = ?', (task_id,))
            if gnn_checkpoint:
                model = load_checkpoint(gnn_checkpoint)
            else:
                with torch.random.fork_rng(devices=[]):
                    torch.manual_seed(42)
                    model = RelationGNN(2)
            entities = report.get('entities')
            if entities is None:
                fallback_ids = sorted({edge['source'] for edge in report['relations']} | {edge['target'] for edge in report['relations']})
                entities = {identifier: {'first_seen': 0.0, 'last_seen': 0.0, 'mean_center': [0.5, 0.5], 'path_length': 0.0, 'observed_fraction': 1.0} for identifier in fallback_ids}
            entity_features = {identifier: _select_entity_features(info, model.input_dim) for identifier, info in sorted(entities.items())}
            if entity_features and report['relations']:
                result = infer_m2_report(model, report, entity_features)
            else:
                result = {'synthetic_input': report['synthetic'], 'probability_calibrated': False, 'windows': []}
            result['mode'] = report['mode']
            result['tracking'] = report['tracking']
            result['frames_processed'] = report['frames_processed']
            result['detected_entities'] = sorted(entity_features)
            for identifier, info in sorted(entities.items()):
                repository.put_person(task_id, identifier, {
                    'version': 1,
                    'first_seen': info.get('first_seen', 0.0),
                    'last_seen': info.get('last_seen', 0.0),
                })
                inserted_persons.append(identifier)
            edge_strengths = {
                (edge['window_start'], tuple(sorted((edge['source'], edge['target'])))): edge['strength']
                for edge in report['relations']
            }
            aggregated = {}
            for window in result['windows']:
                for prediction in window['predictions']:
                    pair = tuple(sorted((prediction['source'], prediction['target'])))
                    strength = edge_strengths[(window['window_start'], pair)]
                    entry = aggregated.setdefault(pair, {
                        'source': pair[0],
                        'target': pair[1],
                        'strengths': [],
                        'confidences': [],
                        'uncertain': False,
                        'model_version': prediction['model_version'],
                        'model_status': prediction['model_status'],
                    })
                    entry['strengths'].append(strength)
                    entry['confidences'].append(prediction['probability'])
                    entry['uncertain'] = entry['uncertain'] or bool(prediction['uncertain'])
            for entry in aggregated.values():
                repository.put_relation(task_id, entry['source'], entry['target'], {
                    'strength': sum(entry['strengths']) / len(entry['strengths']),
                    'confidence': sum(entry['confidences']) / len(entry['confidences']),
                    'uncertain': entry['uncertain'],
                    'model_version': entry['model_version'],
                    'model_status': entry['model_status'],
                    'synthetic': report['synthetic'],
                })
            with sqlite3.connect(task_path) as db:
                db.execute('UPDATE tasks SET status = ?, progress = 100, result = ?, error = NULL WHERE id = ?', ('succeeded', json.dumps(result), task_id))
        except Exception as exc:
            for identifier in inserted_persons:
                try:
                    repository.delete_person(task_id, identifier)
                except Exception:
                    pass
            message = '分析失败，请检查 YOLOv8/PyG 依赖或权重配置。' if isinstance(exc, (ImportError, FileNotFoundError)) else '分析失败，请检查服务配置或媒体文件。'
            with sqlite3.connect(task_path) as db:
                db.execute('UPDATE tasks SET status = ?, error = ? WHERE id = ?', ('failed', message, task_id))

    @app.post('/api/v1/tasks/{task_id}/run-demo', status_code=202)
    def start_demo(task_id: str, request: Request, background: BackgroundTasks, user=Depends(principal)):
        task = task_row(task_id, user)
        with sqlite3.connect(task_path) as db:
            media = db.execute('SELECT path FROM media WHERE id = ? AND owner = ?', (task['media_id'], task['owner'])).fetchone()
            if not media:
                raise HTTPException(404)
            changed = db.execute('UPDATE tasks SET status = ?, progress = 0 WHERE id = ? AND status = ?', ('running', task_id, 'queued'))
            if changed.rowcount != 1:
                raise HTTPException(409)
        background.add_task(run_demo, task_id, media[0])
        return envelope(request, task_row(task_id, user))

    @app.get('/api/v1/tasks/{task_id}/result')
    def task_result(task_id: str, request: Request, user=Depends(principal)):
        task = task_row(task_id, user)
        if task['status'] != 'succeeded':
            raise HTTPException(409)
        with sqlite3.connect(task_path) as db:
            raw = db.execute('SELECT result FROM tasks WHERE id = ?', (task_id,)).fetchone()[0]
        return envelope(request, json.loads(raw))

    def graph_access(task_id, user):
        role(user, {'analyst', 'admin'})
        task_row(task_id, user)

    def safe_properties(properties, allowed):
        return {key: value for key, value in properties.items() if key in allowed and isinstance(value, (str, int, float, bool))}

    @app.put('/api/v1/graph/persons/{person_id}')
    def put_person(person_id: str, body: GraphInput, request: Request, user=Depends(principal)):
        graph_access(body.task_id, user)
        repository.put_person(body.task_id, person_id, safe_properties(body.properties, {'version', 'first_seen', 'last_seen'}))
        return envelope(request, repository.get_person(body.task_id, person_id))

    @app.get('/api/v1/graph/persons')
    def persons(task_id: str, request: Request, user=Depends(principal)):
        graph_access(task_id, user)
        return envelope(request, repository.list_persons(task_id))

    @app.get('/api/v1/graph/persons/{person_id}/neighbors')
    def neighbors(person_id: str, task_id: str, request: Request, max_hops: int = Query(2, ge=1, le=4), limit: int = Query(100, ge=1, le=1000), user=Depends(principal)):
        graph_access(task_id, user)
        try:
            result = repository.neighbors(task_id, person_id, max_hops, limit)
        except KeyError:
            raise HTTPException(404)
        return envelope(request, result)

    @app.delete('/api/v1/graph/persons/{person_id}')
    def delete_person(person_id: str, task_id: str, request: Request, user=Depends(principal)):
        graph_access(task_id, user)
        repository.delete_person(task_id, person_id)
        return envelope(request, None)

    @app.put('/api/v1/graph/relations/{source}/{target}')
    def put_relation(source: str, target: str, body: GraphInput, request: Request, user=Depends(principal)):
        graph_access(body.task_id, user)
        try:
            repository.put_relation(body.task_id, source, target, safe_properties(body.properties, {'strength', 'confidence', 'category', 'model_version'}))
        except ValueError:
            raise HTTPException(422)
        return envelope(request, None)

    @app.get('/api/v1/graph/relations')
    def relations(task_id: str, request: Request, user=Depends(principal)):
        graph_access(task_id, user)
        return envelope(request, repository.list_relations(task_id))

    @app.delete('/api/v1/graph/relations/{source}/{target}')
    def delete_relation(source: str, target: str, task_id: str, request: Request, user=Depends(principal)):
        graph_access(task_id, user)
        repository.delete_relation(task_id, source, target)
        return envelope(request, None)

    @app.get('/api/v1/audit/events')
    def audit_events(request: Request, user=Depends(principal)):
        role(user, {'admin', 'auditor'})
        return envelope(request, audit.events())

    return app
