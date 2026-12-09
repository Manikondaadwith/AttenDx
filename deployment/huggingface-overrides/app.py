"""Private AttenDx gateway and runtime diagnostics."""
import spaces  # before any scientific imports
import os
import sys
import json
import secrets
import tempfile
from pathlib import Path
from contextlib import closing

# Isolated, deliberately nonpersistent staging data; do not use operator's DB.
_scratch = tempfile.TemporaryDirectory(prefix='attendx-api-stage-')
os.environ['ATTENDX_AUTH_DB_PATH'] = str(Path(_scratch.name)/'auth.sqlite3')
os.environ['ATTENDX_UPLOAD_DIR'] = '/data/attendx-recordings-v1' if os.getenv('ATTENDX_RECORDING_UPLOADS')=='authorized' and os.path.ismount('/data') else str(Path(_scratch.name)/'uploads')
os.environ['ATTENDX_SCIENTIFIC_PYTHON'] = sys.executable
_stable_signing = bool(os.getenv('AUTH_TOKEN_SECRET', '').strip())
if not _stable_signing:
    os.environ['AUTH_TOKEN_SECRET'] = secrets.token_urlsafe(48)
_bridge_root = Path(_scratch.name)/'private-mri-bridge'
_bridge_root.mkdir(mode=0o700)
os.environ['ATTENDX_MRI_BRIDGE_ROOT'] = str(_bridge_root)
os.environ['ATTENDX_MRI_DEVICE'] = 'queue'

# Provision before importing the scientific application or starting the report queue.
# ZeroGPU allocations inherit the same installed runtime files. Never import
# DeepMRIPrep before its pinned assets have been verified.
os.environ['ATTENDX_MRI_ASSETS_READY'] = '0'
try:
    from amfn.mri_assets import provision
    provision()
    os.environ['ATTENDX_MRI_ASSETS_READY'] = '1'
    print('ATTENDX_MRI_ASSETS_READY 25/25', flush=True)
except Exception as exc:
    print('ATTENDX_MRI_ASSETS_FAILED', type(exc).__name__, str(exc), flush=True)

import gradio as gr
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.testclient import TestClient
from main import app as api
from auth import db, ensure_email_preference_schema
from report_lifecycle import ensure_schema as ensure_report_lifecycle_schema

# Check real API behavior locally, before installing the external staging guard.
# Do not launch a queue against the diagnostic database.
with closing(TestClient(api)) as c:
    assert c.get('/api/health').status_code == 200
    assert c.get('/api/participants').status_code in (401,403)
    assert c.get('/api/auth/session').status_code in (401,403)
    paths = c.get('/openapi.json').json()['paths']
    expected = {'/api/health', '/api/auth/signup/request-code', '/api/auth/signin',
                '/api/participants', '/api/uploads/{modality}', '/api/reports',
                '/api/analysis-sessions/{session_id}'}
    assert expected.issubset(paths), sorted(expected-set(paths))
with closing(db()) as conn:
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {'users', 'report_jobs', 'assessment_sessions'}.issubset(tables)

# Guard the externally served app separately from the tested backend.
outer = FastAPI(docs_url=None,redoc_url=None,openapi_url=None)

@outer.get('/')
def home():
    return RedirectResponse('/diagnostics/')

from pilot_gateway import handle_pilot
from report_jobs import email_worker_running, start_worker, stop_worker
from turso_adapter import Connection, probe_factory
from model3_intake import runtime_blocker

@outer.on_event('startup')
def start_cloud_queue():
    scope=probe_factory.set(Connection)
    try:
        # Production auth returns the remote connection before local schema setup.
        # Apply only the guarded additive DDL before serving requests or jobs.
        with closing(db()) as conn, conn:
            ensure_email_preference_schema(conn)
            ensure_report_lifecycle_schema(conn)
    finally:
        probe_factory.reset(scope)
    scope=probe_factory.set(Connection)
    try:
        start_worker()
        print('ATTENDX_REPORT_QUEUE_STARTED', flush=True)
    except Exception as exc:
        print('ATTENDX_REPORT_QUEUE_START_FAILED',type(exc).__name__,flush=True)
    finally:
        probe_factory.reset(scope)

@outer.on_event('startup')
def start_operator_mail_diagnostic():
    if not os.getenv("ATTENDX_GMAIL_PROBE_ARM"):
        return
    try:
        from gmail_probe import start_armed_gmail_probe
        start_armed_gmail_probe()
    except Exception:
        print('ATTENDX_GMAIL_OPERATOR_PROBE {"status":"STARTUP_FAILED"}', flush=True)


@outer.on_event('startup')
def start_release_email_verification():
    if os.getenv('ATTENDX_REPORT_EMAIL_RELEASE_PROBE_ARM'):
        from report_email_release_probe import start_armed_report_email_release_probe
        start_armed_report_email_release_probe()


@outer.on_event('shutdown')
def stop_cloud_queue():
    stop_worker()


@outer.middleware('http')
async def stage_guard(request: Request, call_next):
    pilot = await handle_pilot(request, call_next, stable_signing_configured=_stable_signing)
    if pilot is not None:
        return pilot
    path = request.url.path
    # No external application endpoints except two read-only GET diagnostics.
    if (path == '/api' or path.startswith('/api/') or path in ('/docs','/redoc','/openapi.json','/docs/oauth2-redirect')):
        if request.method != 'GET' or path not in ('/api/health','/api/deployment-check'):
            return JSONResponse({'detail':'Private deployment staging: application endpoints disabled.'},status_code=503)
    return await call_next(request)

@outer.get('/api/gateway-check')
def gateway_check():
    from auth import db
    with closing(db()) as conn:
        if conn.execute('SELECT 1').fetchone()[0] != 1:
            raise RuntimeError('Database check failed')
    return {'status':'PASS','gateway':'PASS','turso':'PASS','owner_auth_pilot':False,'account_limit':20,'uploads_enabled':__import__('recording_uploads').enabled(),'report_worker_enabled':runtime_blocker() is None,'email_worker_running':email_worker_running()}

@outer.get('/api/deployment-check')
def deployment_check():
    return {'status':'PASS','api_paths':len(paths),'database_tables':len(tables),
            'unauthenticated_access_checks':'PASS','report_worker_enabled':runtime_blocker() is None,
            'persistent_storage_mounted':os.path.ismount('/data'),
            'recording_uploads_enabled':__import__('recording_uploads').enabled(),
            'email_worker_running':email_worker_running(), 'diagnostic_mode':'read_only'}

# Preserve the previously verified synthetic model test and GPU availability.
def model_probe():
    from amfn.cloud_probe import run
    return run()

@spaces.GPU(duration=30)
def gpu_probe():
    import torch
    if not torch.cuda.is_available():
        raise RuntimeError('CUDA unavailable inside allocation')
    x=torch.ones((64,64),device='cuda')
    assert (x@x)[0,0].item()==64.0
    return {'status':'PASS','gpu':torch.cuda.get_device_name(0),'scope':'GPU allocation only'}

from worker_bridge_probe import worker_mri_probe, bridge_probe, public_mri_smoke
from cloud_mri_callback import scientific_mri
from subprocess_bridge_probe import subprocess_probe
from full_report_probe import run_full_report_probe
from storage_probe import run_storage_probe
from turso_probe import run_turso_probe
from turso_app_probe import run_turso_app_probe
from amoeba_probe import run_amoeba_probe
from worker_dispatch_diagnostics import worker_dispatch_diagnostics

with gr.Blocks() as demo:
    gr.Markdown('# AttenDx — private backend integration\nControlled multi-account research application. Authorized recordings and verified original behavior only.')
    gr.Button('Run backend checks').click(deployment_check,outputs=gr.JSON(label='Backend checks'))
    gr.Button('Run Model 3 parity test').click(model_probe,outputs=gr.JSON(label='Model parity'),concurrency_limit=1)
    gr.Button('Check ZeroGPU allocation').click(gpu_probe,outputs=gr.JSON(label='GPU check'),concurrency_limit=1)
    gr.Button('Run authenticated worker bridge test').click(bridge_probe, outputs=gr.JSON(label='Worker bridge'), concurrency_limit=1, api_name='worker_bridge_probe')
    gr.Button('Run scientific subprocess integration test').click(subprocess_probe, outputs=gr.JSON(label='Subprocess integration'), concurrency_limit=1, api_name='scientific_subprocess_probe')
    gr.Button("Run full synthetic report test").click(run_full_report_probe, outputs=gr.JSON(label="Full report test"), concurrency_limit=1, api_name="full_report_probe")
    gr.Button("Run persistent storage test").click(run_storage_probe, outputs=gr.JSON(label="Storage test"), concurrency_limit=1, api_name="storage_probe")
    gr.Button("Run Turso database test").click(run_turso_probe, outputs=gr.JSON(label="Turso database test"), concurrency_limit=1, api_name="turso_probe")
    gr.Button("Run Turso application test").click(lambda: run_turso_app_probe(), outputs=gr.JSON(label="Turso application test"), concurrency_limit=1, api_name="turso_application_probe")
    gr.Button("Run AMOEBA connectivity test").click(run_amoeba_probe, outputs=gr.JSON(label="AMOEBA connectivity"), concurrency_limit=1, api_name=False)
    gr.Button("Check report worker dispatch").click(
        worker_dispatch_diagnostics, outputs=gr.JSON(label="Report worker dispatch"),
        concurrency_limit=1, api_name="worker_dispatch_diagnostics",
    )
    gr.Button("Check public MRI preprocessing").click(
        public_mri_smoke, outputs=gr.JSON(label="Public MRI preprocessing"),
        concurrency_limit=1, api_name="public_mri_smoke",
    )
    scientific_ticket = gr.Textbox(visible=False)
    gr.Button(visible=False).click(scientific_mri, inputs=scientific_ticket, outputs=gr.JSON(visible=False), api_name='scientific_mri', concurrency_limit=1)
    ticket = gr.Textbox(visible=False)
    internal = gr.Button(visible=False)
    internal.click(worker_mri_probe, inputs=ticket, outputs=gr.JSON(visible=False), api_name='worker_mri_probe', concurrency_limit=1)

if __name__=='__main__':
    # A loopback launch registers the decorated functions with the ZeroGPU runtime.
    # The mounted FastAPI server then serves the actual routes on 7860.
    old_port=os.environ.get('GRADIO_SERVER_PORT')
    os.environ['GRADIO_SERVER_PORT']='7861'
    try:
        demo.queue().launch(server_name='127.0.0.1',server_port=7861,
                            prevent_thread_lock=True,quiet=True,ssr_mode=False,
                            blocked_paths=[_scratch.name,str(Path(__file__).parent/'model3_private'),'/data'])
    finally:
        if old_port is None: os.environ.pop('GRADIO_SERVER_PORT',None)
        else: os.environ['GRADIO_SERVER_PORT']=old_port
    # Retain the Gradio server for the GPU queue while serving the mounted interface.
    app=gr.mount_gradio_app(outer,demo,path='/diagnostics',ssr_mode=False,blocked_paths=[_scratch.name,str(Path(__file__).parent/'model3_private'),'/data'])
    app.mount('/',api)
    print('ATTENDX_API_STAGE',json.dumps(deployment_check()),flush=True)
    uvicorn.run(app,host='0.0.0.0',port=7860)
