"""Private authenticated gateway for the controlled research deployment."""
import hmac
import json
import os
import re
from fastapi.responses import JSONResponse
from assessment_policy import match_route, blocked_route
from starlette.concurrency import run_in_threadpool
from fastapi import HTTPException
from recording_uploads import dispatch as recording_dispatch

EMAIL_POST = frozenset('/api/auth/'+p for p in (
    'signup/request-code','signup/resend-code','signup/verify-code','signup',
    'password-reset/request-code','password-reset/resend-code','password-reset/verify-code',
    'password-reset','signin'))
SESSION = {('/api/auth/session','GET'),('/api/auth/signout','POST')}
WORKSPACE = {('/api/onboarding','GET'),('/api/onboarding','POST'),('/api/assessment-sessions','GET'),('/api/reports','GET')}
AMOEBA = {('/api/amoeba','GET'),('/api/amoeba/draft','PUT'),
          ('/api/amoeba/turn','POST'),('/api/amoeba/stop','POST'),('/api/amoeba/stream','GET')}
CHECK = ('/api/gateway-check','GET')

def error(status, detail):
    return JSONResponse({'detail':detail},status_code=status,headers={'Cache-Control':'no-store'})

def config():
    secret=os.getenv('ATTENDX_GATEWAY_SECRET','')
    signing=os.getenv('AUTH_TOKEN_SECRET','')
    owner=os.getenv('GMAIL_FROM_EMAIL','').strip().lower()
    return secret, signing, owner

def configured(secret, signing, owner):
    return (bool(re.fullmatch('[0-9a-f]{64}',secret)) and
            bool(re.fullmatch('[0-9a-f]{64}',signing)) and secret!=signing and
            bool(re.fullmatch(r'[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+',owner)))

async def handle_pilot(request, call_next, *, stable_signing_configured):
    """Return None for routes outside the pilot; otherwise enforce every boundary."""
    from auth import _session_claims
    from turso_adapter import Connection, probe_factory
    key=(request.url.path,request.method)
    email_post=key[0] in EMAIL_POST and key[1]=='POST'
    assessment = match_route(request.method, request.url.path, request.query_params)
    blocked = blocked_route(request.method, request.url.path)
    if not (email_post or key in SESSION or key in WORKSPACE or key in AMOEBA or key==CHECK or assessment or blocked): return None
    secret, signing, owner=config()
    if not stable_signing_configured or not configured(secret, signing, owner):
        return error(503,'Private application gateway is not configured.')
    supplied=request.headers.getlist('x-attendx-gateway')
    if len(supplied)!=1 or not hmac.compare_digest(supplied[0].encode(),secret.encode()):
        return error(403,'Gateway access required.')
    if request.url.query and not assessment and not blocked: return error(400,'Unexpected query string.')
    parsed={}
    if not blocked and (email_post or key in {('/api/onboarding','POST'),('/api/amoeba/turn','POST'),('/api/amoeba/draft','PUT')} or (assessment and assessment[0])):
        binary=bool(assessment and assessment[1]=='binary')
        expected='application/octet-stream' if binary else 'application/json'
        if request.headers.get('content-type','').split(';')[0].lower()!=expected:
            return error(415,'Unexpected request content type.')
        # Read at most 16KiB even if the caller omits Content-Length.
        limit=assessment[0] if assessment and assessment[0] else (40000 if key==('/api/amoeba/draft','PUT') else 16384)
        body=bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body)>limit: return error(413,'Request too large.')
        # Starlette's BaseHTTPMiddleware replays its cached body downstream.
        request._body=bytes(body)
        if binary:
            parsed=bytes(body)
            email=None
        else:
            try:
                parsed=json.loads(body)
                if not isinstance(parsed,dict): return error(400,'JSON object required.')
                email=parsed.get('email')
            except (ValueError,UnicodeError): return error(400,'Invalid JSON.')
        if email_post and not isinstance(email,str):
            return error(400,'Email address required.')
    # Hugging Face uses Authorization for its own access token. Never pass it
    # to the app. Restore the independently forwarded AttenDx session token.
    app_auth=request.headers.getlist('x-attendx-session')
    headers=[(k,v) for k,v in request.scope['headers'] if k.lower() not in
             (b'authorization',b'x-attendx-session',b'x-attendx-gateway')]
    if key in SESSION or key in WORKSPACE or key in AMOEBA or assessment or blocked:
        if len(app_auth)!=1 or not app_auth[0].startswith('Bearer ') or len(app_auth[0])>4096:
            return error(401,'Sign in required.')
        claims=_session_claims(app_auth[0][7:])
        if not claims or not isinstance(claims.get('email'),str): return error(401,'Sign in required.')
        headers.append((b'authorization',app_auth[0].encode('latin-1')))
    if blocked: return error(409,'This direct scientific operation is disabled. Use the guided recording upload; report jobs remain disabled.')
    request.scope['headers']=headers
    # Context-local, including AnyIO sync endpoint/background task copies.
    scope=probe_factory.set(Connection)
    try:
        try:
            if assessment and key[0].startswith("/api/recording-uploads/"):
                try:
                    result=await run_in_threadpool(recording_dispatch,key[0],parsed,app_auth[0])
                    return JSONResponse(result,headers={"Cache-Control":"no-store"})
                except HTTPException as exc:
                    return error(exc.status_code,exc.detail)
            if assessment and key[0].endswith('/original-source'):
                from original_source_api import import_source
                try:
                    result=await run_in_threadpool(import_source,key[0].split('/')[3],parsed,app_auth[0])
                    return JSONResponse(result,headers={'Cache-Control':'no-store'})
                except HTTPException as exc:
                    return error(exc.status_code,exc.detail)
            response=await call_next(request)
        except Exception as exc:
            if assessment:
                print('ATTENDX_ASSESSMENT_FAILURE',request.method,type(exc).__name__,flush=True)
                return error(500,'Assessment service failed. Check private backend logs.')
            raise
        response.headers['Cache-Control']='no-store'
        return response
    finally:
        probe_factory.reset(scope)
