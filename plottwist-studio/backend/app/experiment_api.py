"""Curator preparation endpoints and an intentionally separate blinded projection."""
from typing import Literal
from fastapi import BackgroundTasks, Query, Request
from fastapi.responses import Response, FileResponse
from pydantic import BaseModel, ConfigDict, Field
from .domain import Problem
from .experiment import Experiments


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class Decision(Strict):
    kind: Literal['choices', 'none', 'unclear']
    options: list[str] = Field(max_length=100)
    reason: str = Field(min_length=1, max_length=6000)


class BlindLink(Strict):
    clue_id: str = Field(min_length=1, max_length=200)
    revision: str = Field(min_length=64, max_length=64)
    rater: str = Field(min_length=1, max_length=200)


class Adjudication(Strict):
    clue_id: str = Field(min_length=1, max_length=200)
    revision: str = Field(min_length=64, max_length=64)
    decision: Decision
    actor: dict[str, str]


class ExportExperiment(Strict):
    parent: str = '.'
    name: str = Field(min_length=1, max_length=100)


def install_experiment_routes(app):
    def experiments(request):
        return Experiments(request.app.state.service)

    def png(raw):
        return Response(raw, media_type='image/png', headers={'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff'})

    @app.get('/api/workspaces/{wid}/items/{iid}/experiment')
    def plan(wid: str, iid: str, request: Request):
        return experiments(request).plan(wid, iid)

    @app.get('/api/workspaces/{wid}/items/{iid}/experiment/preview')
    def preview(wid: str, iid: str, request: Request, condition: str, revision: str):
        exp = experiments(request)
        row, root, current = exp.context(wid, iid)
        if current != revision:
            raise Problem('The preview is stale. Refresh preparation.', 409)
        plan = exp.plan(wid, iid, row)
        selected = next((c for c in plan['conditions'] if c['id'] == condition), None)
        if selected is None:
            raise Problem('Unknown experimental layout.', 404)
        return png(exp.render(wid, row, selected))

    @app.post('/api/workspaces/{wid}/items/{iid}/blind-reviews')
    def create_blind(wid: str, iid: str, body: BlindLink, request: Request):
        return experiments(request).create_session(wid, iid, body.clue_id, body.revision, body.rater)

    @app.post('/api/workspaces/{wid}/items/{iid}/adjudications')
    def adjudicate(wid: str, iid: str, body: Adjudication, request: Request):
        if set(body.actor) != {'name', 'openreview_id'}:
            raise Problem('Adjudication needs contributor name and OpenReview ID.')
        return experiments(request).adjudicate(wid, iid, body.clue_id, body.revision, body.decision.model_dump(), body.actor)

    @app.get('/api/blind-reviews/{token}')
    def blind(token: str, request: Request):
        return experiments(request).blind_state(token)

    @app.get('/api/blind-reviews/{token}/image')
    def blind_image(token: str, request: Request):
        return png(experiments(request).blind_image(token))

    @app.post('/api/blind-reviews/{token}/clean')
    def clean(token: str, body: Decision, request: Request):
        return experiments(request).blind_response(token, body.model_dump(), clean=True)

    @app.post('/api/blind-reviews/{token}/vote')
    def vote(token: str, body: Decision, request: Request):
        return experiments(request).blind_response(token, body.model_dump())

    @app.get('/api/workspaces/{wid}/experiment-cohort')
    def cohort(wid: str, request: Request):
        svc = request.app.state.service
        svc.workspace(wid)
        with svc.store.connection() as db:
            rows = db.execute('SELECT data_json,experiment_json,image_hash FROM items WHERE workspace_id=? AND deleted=0', (wid,)).fetchall()
        from .domain import load_json
        included = [r for r in rows if load_json(r['experiment_json']).get('enabled')]
        return {'planned_unique_images': 75, 'question_count': len(included),
                'unique_image_count': len({(load_json(r['data_json'])['image']['path'], r['image_hash']) for r in included})}

    @app.post('/api/workspaces/{wid}/experiment-exports', status_code=202)
    def export(wid: str, body: ExportExperiment, tasks: BackgroundTasks, request: Request):
        exp = experiments(request)
        job = exp.svc.export_request(wid, body.parent, body.name, kind='experiment-export')
        tasks.add_task(exp.run_export, wid, job['id'])
        return job

    @app.get('/api/workspaces/{wid}/experiment-exports/{jid}/download')
    def download(wid: str, jid: str, request: Request):
        svc = request.app.state.service
        if svc.job(wid, jid)['kind'] != 'experiment-export':
            raise Problem('This is not an experiment export.', 404)
        path, filename = svc.archive(wid, jid)
        return FileResponse(path, media_type='application/zip', filename=filename)
