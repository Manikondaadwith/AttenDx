"""Bounded, owner-scoped recording uploads; only structural validation, no inference."""
import base64, binascii, hashlib, json, os, re, shutil, tempfile, threading, time
from contextlib import closing, ExitStack
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4
from datetime import datetime, timezone
from fastapi import HTTPException
from concurrent.futures import ThreadPoolExecutor

CHUNK=2*1024*1024
LARGE_CHUNK=3*1024*1024
BINARY_CHUNK=4*1024*1024
MAX_FILE=200*1024**2
MAX_SIDE=1024**2
TTL=1800
MAX_ACTIVE_UPLOADS=3
TEMP_HEADROOM=512*1024**2
ACTIVE_STATES=frozenset(('receiving','checking'))
ROOT=Path('/data/attendx-recordings-v1')
LOCK=threading.RLock()
JOBS={}
POOL=ThreadPoolExecutor(max_workers=1,thread_name_prefix='recording-intake')
NAME=re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,199}')
ID=re.compile(r'[A-Za-z0-9_-]{1,80}')

def enabled():
    return os.getenv('ATTENDX_RECORDING_UPLOADS')=='authorized' and os.path.ismount('/data') and Path('/data').is_dir()

def fail(code,msg): raise HTTPException(code,msg)

def clean(job): shutil.rmtree(job['tmp'],ignore_errors=True)

def prune():
    now=time.monotonic()
    for key,j in list(JOBS.items()):
        if j['state']!='checking' and now-j['touched']>TTL:
            clean(j); del JOBS[key]

def digest(path):
    with path.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()

def manifest(body):
    session=body.get('session_id'); modality=body.get('modality'); entries=body.get('files')
    if not isinstance(session,str) or not ID.fullmatch(session) or modality not in ('eeg','mri') or not isinstance(entries,list) or not 2<=len(entries)<=3:
        fail(422,'Choose a recording and its matching sidecars.')
    files=[]
    for i,e in enumerate(entries):
        if not isinstance(e,dict) or set(e)!={'name','size'} or not isinstance(e['name'],str) or not NAME.fullmatch(e['name']) or type(e['size']) is not int or not 0<e['size']<=MAX_FILE:
            fail(422,'Invalid file name or size (maximum 200 MiB per recording/FDT).')
        files.append({'name':e['name'],'size':e['size'],'received':0})
    names=[f['name'] for f in files]; p=Path(names[0]); low=p.name.lower()
    if modality=='eeg' and low.endswith('.set'):
        required=p.stem.removesuffix('_eeg')+'_channels.tsv'; allowed={required,p.with_suffix('.fdt').name}
    elif modality=='mri' and (low.endswith('.nii') or low.endswith('.nii.gz')):
        required=(p.name[:-7] if low.endswith('.nii.gz') else p.stem)+'.json'; allowed={required}
    else: fail(422,'Use EEGLAB SET or T1 NIfTI, as appropriate.')
    if len(set(names))!=len(names) or required not in names[1:] or not set(names[1:])<=allowed:
        fail(422,'Include exactly the matching channels.tsv and referenced FDT, or acquisition JSON.')
    if any(f['size']>MAX_SIDE for f in files[1:] if not f['name'].endswith('.fdt')): fail(413,'Metadata sidecar exceeds 1 MiB.')
    return session,modality,files

def check_session(session,owner,modality):
    from auth import db
    from multimodal import require_recording_intake,owned_session
    with closing(db()) as c:
        row=owned_session(c,session,owner)
        rev=require_recording_intake(c,session,owner,modality)
        participant=row['participant_id']
        if not all(isinstance(x,str) and ID.fullmatch(x) for x in (participant,session)):fail(422,'Invalid assessment identity.')
        return participant,rev

def start(body,owner):
    session,modality,files=manifest(body)
    participant,revision=check_session(session,owner,modality)
    binary=body.get("binary_chunks") is True and body.get("parallel_chunks") is True and body.get("chunk_bytes")==BINARY_CHUNK
    chunk_bytes=BINARY_CHUNK if binary else LARGE_CHUNK if body.get("chunk_bytes") in (LARGE_CHUNK,BINARY_CHUNK) else CHUNK
    with LOCK:
        prune()
        # Admission is atomic under the existing lock. Validation stays on the
        # existing one-worker pool; three accounts may transfer independently.
        active=[j for j in JOBS.values() if j['state'] in ACTIVE_STATES]
        if any(j['owner']==owner for j in active):
            fail(409,'You already have a recording upload or check in progress. Finish or cancel it first.')
        if len(active)>=MAX_ACTIVE_UPLOADS:
            fail(409,'All three recording upload slots are busy. Try again when another upload finishes.')
        if len(JOBS)>=32:
            for k,j in list(JOBS.items()):
                if j['state'] not in ('receiving','checking'):
                    clean(j);del JOBS[k];break
        # Conservatively reserve full peak temporary usage for every active
        # bundle, even though some bytes may already be counted in disk usage.
        # With one user, this is exactly the previous admission threshold.
        reserved=sum(3*sum(f['size'] for f in j['files']) for j in active)
        required=3*sum(f['size'] for f in files)+reserved+TEMP_HEADROOM
        if shutil.disk_usage(tempfile.gettempdir()).free<required:
            fail(507,'Insufficient temporary disk space for this upload. Try again after active uploads finish.')
        tmp=Path(tempfile.mkdtemp(prefix='attendx-intake-'))
        try:
            for i in range(len(files)):(tmp/str(i)).touch(mode=0o600,exist_ok=False)
        except BaseException:
            shutil.rmtree(tmp,ignore_errors=True);raise
        key=uuid4().hex
        JOBS[key]={'owner':owner,'session':session,'participant':participant,'modality':modality,'revision':revision,'files':files,'tmp':tmp,'state':'receiving','touched':time.monotonic(),'chunk_bytes':chunk_bytes,'parallel':body.get('parallel_chunks') is True,'binary':binary}
        return {'upload_id':key,'chunk_bytes':chunk_bytes,'parallel_chunks':JOBS[key]['parallel'],'binary_chunks':binary}

def add_chunk(job,body):
    if job['state']!='receiving':fail(409,'Upload is no longer accepting chunks.')
    i=body.get('file_index'); offset=body.get('offset'); data=body.get('data')
    if type(i) is not int or not 0<=i<len(job['files']) or type(offset) is not int or offset<0 or not isinstance(data,str) or len(data)>4*((job.get("chunk_bytes",CHUNK)+2)//3):fail(422,'Invalid upload chunk.')
    try: raw=base64.b64decode(data,validate=True)
    except (ValueError,binascii.Error):fail(422,'Invalid binary chunk encoding.')
    return add_bytes(job,i,offset,raw)

def add_bytes(job,i,offset,raw):
    if job['state']!='receiving':fail(409,'Upload is no longer accepting chunks.')
    if type(i) is not int or not 0<=i<len(job['files']) or type(offset) is not int or offset<0 or not isinstance(raw,bytes):fail(422,'Invalid upload chunk.')
    f=job['files'][i]; path=job['tmp']/str(i)
    if not 0<len(raw)<=job.get("chunk_bytes",CHUNK) or offset+len(raw)>f['size']:fail(413,'Chunk exceeds declared file size.')
    if job.get('parallel'):
        # Fixed nonoverlapping ranges; finish requires every range, not just file length.
        step=job['chunk_bytes']
        if offset%step or len(raw)!=min(step,f['size']-offset):fail(422,'Invalid aligned chunk range.')
        parts=f.setdefault('parts',set())
        with path.open('r+b') as stream:
            stream.seek(offset)
            if offset in parts:
                if stream.read(len(raw))!=raw:fail(409,'Repeated chunk differs from saved bytes.')
            else:
                stream.write(raw);parts.add(offset);f['received']+=len(raw)
        return {'received':f['received'],'offset':offset,'length':len(raw)}
    current=f['received']
    if offset<current and offset+len(raw)<=current:
        with path.open('rb') as stream:
            stream.seek(offset)
            if stream.read(len(raw))!=raw:fail(409,'Repeated chunk differs from saved bytes.')
        return {'received':current}
    if offset!=current:fail(409,'Unexpected chunk offset. Retry the upload.')
    with path.open('r+b') as stream:
        stream.seek(current);stream.write(raw);stream.truncate(current+len(raw))
    f['received']+=len(raw)
    return {'received':f['received']}

def copy_verified(src,dst,expected):
    # No rename or SQLite locking assumptions on the object-backed mount.
    with src.open('rb') as inp,dst.open('xb') as out:
        shutil.copyfileobj(inp,out,1024**2);out.flush();os.fsync(out.fileno())
    if digest(dst)!=expected:raise OSError('storage integrity failure')

def phase(job,name):
    now=time.monotonic()
    with LOCK:
        previous=job.get('phase')
        if previous: job.setdefault('timings',{})[previous]=round(now-job['phase_started'],3)
        job.update(phase=name,phase_started=now)

def validate_and_save(job,authorization):
    phase(job,'authorizing')
    from auth import db
    from participants import current_user
    from multimodal import require_recording_intake
    from file_validation import validate_research_file
    from scientific_upload import inspect_bundle
    if not enabled():fail(503,'Recording storage is not authorized or mounted.')
    if current_user(authorization)['user_id']!=job['owner']:fail(401,'Sign in required.')
    participant,rev=check_session(job['session'],job['owner'],job['modality'])
    if (participant,rev)!=(job['participant'],job['revision']):fail(409,'Assessment changed during upload. Reload and try again.')
    phase(job,'validating')
    folder=job['tmp']/'validated';folder.mkdir(mode=0o700)
    files=job['files'];primary=folder/files[0]['name']
    (job['tmp']/'0').rename(primary)
    try:
        mark=time.monotonic()
        details=validate_research_file(job['modality'],primary,primary.name)
        with LOCK:job.setdefault('timings',{})['structural_check']=round(time.monotonic()-mark,3)
        mark=time.monotonic()
        companions=[SimpleNamespace(filename=f['name']) for f in files[1:]]
        details.update(inspect_bundle(folder,primary,companions,staged_paths=[job['tmp']/str(i) for i in range(1,len(files))]))
        with LOCK:job.setdefault('timings',{})['scientific_inspection']=round(time.monotonic()-mark,3)
    except (ValueError,OSError,EOFError,OverflowError) as exc:
        fail(422,'Recording validation failed. Check the file and matching sidecars.')
    mark=time.monotonic()
    primary_hash=digest(primary);details['primary_sha256']=primary_hash
    with LOCK:job.setdefault('timings',{})['primary_hash']=round(time.monotonic()-mark,3)
    hashes={primary.name:primary_hash,**details['sidecar_sha256']}
    if set(hashes)!={f['name'] for f in files}:fail(422,'Recording sidecar mismatch.')
    bundle_hash=hashlib.sha256(json.dumps([primary_hash,details['sidecar_sha256']],sort_keys=True).encode()).hexdigest()
    asset_id=str(uuid4());modality=job['modality'];session=job['session'];owner=job['owner']
    relative=Path(modality)/participant/session/asset_id
    remote=ROOT/relative
    # Validate first, then publish and independently read back every file before DB linkage.
    if not enabled():fail(503,'Recording storage is unavailable.')
    phase(job,'storing')
    remote.mkdir(parents=True,mode=0o700,exist_ok=False)
    try:
        for name,expected in hashes.items():copy_verified(folder/name,remote/name,expected)
    except BaseException:
        shutil.rmtree(remote,ignore_errors=True);raise
    phase(job,'linking')
    now=datetime.now(timezone.utc).isoformat()
    # Keep published bytes on ambiguous database commit failures. Never delete a possibly linked recording.
    try:
        with closing(db()) as c:
            c.execute('BEGIN IMMEDIATE')
            if require_recording_intake(c,session,owner,modality)!=rev:fail(409,'Assessment changed during upload. Reload and try again.')
            if c.execute('SELECT 1 FROM uploaded_assets WHERE session_id=? AND modality=? AND sha256=?',(session,modality,bundle_hash)).fetchone():fail(409,'This recording is already attached. Refresh the assessment.')
            c.execute("UPDATE uploaded_assets SET upload_status='superseded',processing_status='invalidated' WHERE session_id=? AND modality=? AND upload_status='uploaded'",(session,modality))
            c.execute('UPDATE multimodal_intake SET revision=revision+1 WHERE session_id=?',(session,))
            c.execute("""INSERT INTO uploaded_assets (asset_id,owner_user_id,participant_id,session_id,modality,original_filename,stored_filename,storage_path,content_type,size_bytes,uploaded_at,upload_status,validation_status,processing_status,validation_details_json,sha256) VALUES (?,?,?,?,?,?,?,?,?,?,?,'uploaded','passed','pending',?,?)""",(asset_id,owner,participant,session,modality,primary.name,primary.name,str(relative/primary.name),'application/octet-stream',files[0]['size'],now,json.dumps(details),bundle_hash))
            c.execute("UPDATE assessment_sessions SET status='inputs_pending',updated_at=? WHERE session_id=? AND owner_user_id=?",(int(time.time()),session,owner))
            c.commit()
    except HTTPException:
        shutil.rmtree(remote,ignore_errors=True);raise
    except Exception:
        print('ATTENDX_RECORDING_LINK_UNCERTAIN',flush=True)
        fail(503,'Recording linkage could not be confirmed. Refresh the assessment before retrying.')
    return {'asset_id':asset_id,'status':'uploaded','participant_id':participant,'session_id':session,'modality':modality,'original_filename':primary.name,'filename':primary.name,'size_bytes':files[0]['size'],'uploaded_at':now,'upload_status':'uploaded','validation_status':'passed','processing_status':'pending','validation_details':details}

def worker(job,authorization):
    from turso_adapter import Connection,probe_factory
    scope=probe_factory.set(Connection)
    try:
        result=validate_and_save(job,authorization)
        state='complete';detail=None
    except HTTPException as exc:
        state='failed';result=None;detail=exc.detail if isinstance(exc.detail,str) else 'Recording validation failed.'
    except Exception as exc:
        print('ATTENDX_RECORDING_FAILURE',type(exc).__name__,flush=True)
        state='failed';result=None;detail='Recording validation or storage failed. Check private backend logs.'
    finally:
        probe_factory.reset(scope);clean(job)
    phase(job,'finished')
    with LOCK: job.update(state=state,result=result,detail=detail,touched=time.monotonic())
    print('ATTENDX_RECORDING_TIMING',job['modality'],state,dict(job.get('timings',{})),flush=True)

def dispatch(path,body,authorization):
    from participants import current_user
    if not enabled():fail(503,'Recording uploads require authorized private storage. Ask the operator.')
    owner=current_user(authorization)['user_id']
    if path=='/api/recording-uploads/start':return start(body,owner)
    binary_match=re.fullmatch(r'/api/recording-uploads/([0-9a-f]{32})/chunk-binary/([0-2])/([0-9]{1,9})',path)
    match=re.fullmatch(r'/api/recording-uploads/([0-9a-f]{32})/(chunk|finish|status|cancel)',path)
    if binary_match:key,action=binary_match[1],'chunk-binary'
    elif match:key,action=match.groups()
    else:fail(404,'Upload operation not found.')
    with LOCK:
        prune();job=JOBS.get(key)
        if not job or job['owner']!=owner:fail(404,'Upload expired or unavailable. Refresh the assessment and retry if needed.')
        job['touched']=time.monotonic()
        if action=='chunk-binary':
            if not job.get('binary'):fail(409,'Binary upload was not negotiated.')
            return add_bytes(job,int(binary_match[2]),int(binary_match[3]),body)
        if action=='chunk':
            if job.get('binary'):fail(409,'Use the negotiated binary upload protocol.')
            return add_chunk(job,body)
        if action=='cancel':
            if job['state']=='checking':fail(409,'Validation is already running. Refresh the assessment when finished.')
            if job['state']=='receiving':clean(job);job['state']='cancelled'
            return {'state':job['state']}
        if action=='finish' and job['state']=='receiving':
            if any(f['received']!=f['size'] for f in job['files']):fail(409,'Upload incomplete.')
            job['state']='checking'
            try:POOL.submit(worker,job,authorization)
            except Exception:job['state']='receiving';raise
        return {k:job[k] for k in ('state','result','detail','phase','timings') if k in job}
