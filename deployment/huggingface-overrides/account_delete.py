"""Password-confirmed, owner-scoped removal of active application data."""
import time
from pathlib import Path
from contextlib import nullcontext
import hmac
import shutil
import os
import re
import uuid
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field
from auth import db, password_hash
from participants import current_user

router = APIRouter(prefix='/api/account', tags=['account'])

class DeleteRequest(BaseModel):
    password: str = Field(min_length=1, max_length=1024)

@router.post('/delete')
def delete_account(body: DeleteRequest, authorization: str | None = Header(default=None)):
    user = current_user(authorization)
    owner = user['user_id']
    # The private cloud upload worker publishes within this same process. Never
    # delete an assessment during validation or an active report/email job.
    try:
        import recording_uploads as uploads
    except ModuleNotFoundError as exc:
        if exc.name != 'recording_uploads': raise
        uploads = None
    lock = uploads.LOCK if uploads is not None else nullcontext()
    root = Path(os.getenv('ATTENDX_UPLOAD_DIR', Path(__file__).with_name('uploads'))).resolve()
    quarantine = root / ('.account-delete-' + uuid.uuid4().hex)
    moved=[]
    committed=False
    with lock:
        conn = db()
        try:
            conn.execute('BEGIN IMMEDIATE')
            row = conn.execute('SELECT password_hash FROM users WHERE user_id=?', (owner,)).fetchone()
            if not row: raise HTTPException(404, 'Account not found.')
            salt = bytes.fromhex(row['password_hash'].split(':', 1)[0])
            if not hmac.compare_digest(password_hash(body.password, salt), row['password_hash']):
                raise HTTPException(403, 'Password is incorrect.')
            if conn.execute("""SELECT 1 FROM report_jobs AS j WHERE j.owner_user_id=?
                    AND (j.status IN ('queued','running') OR j.email_status='sending'
                         OR EXISTS (SELECT 1 FROM report_job_notices n WHERE n.job_id=j.job_id
                                    AND n.status='sending' AND n.next_at>?))""",
                            (owner, time.time())).fetchone():
                raise HTTPException(409, 'An analysis or email delivery is in progress. Try deleting the account after it finishes.')
            owned_jobs = [j for j in uploads.JOBS.values() if j['owner']==owner] if uploads is not None else []
            if any(j['state']=='checking' for j in owned_jobs):
                raise HTTPException(409, 'A recording check is in progress. Try again after it finishes.')
            ids = [r['participant_id'] for r in conn.execute('SELECT participant_id FROM participants WHERE owner_user_id=?',(owner,))]
            if any(not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', pid) for pid in ids):
                raise HTTPException(409, 'Stored participant identifiers require operator-assisted deletion.')
            # Validate every linked path against a participant owned by this user.
            # A missing private recording mount must not be mistaken for deletion.
            for asset in conn.execute('SELECT storage_path,participant_id,modality FROM uploaded_assets WHERE owner_user_id=?',(owner,)):
                rel=Path(asset['storage_path'])
                if rel.is_absolute() or len(rel.parts)<4 or rel.parts[:2]!=(asset['modality'],asset['participant_id']) or asset['participant_id'] not in ids or '..' in rel.parts:
                    raise HTTPException(409, 'Stored recording paths require operator-assisted deletion.')
                if not (root/rel).is_file() or not (root/rel).resolve().is_relative_to(root):
                    raise HTTPException(409, 'Private recording storage is unavailable. Contact the team to complete deletion.')
            # Move complete participant trees (including sidecars and derived files)
            # out of the live namespace. Restore them on a confirmed rollback.
            for pid in ids:
                for modality in ('eeg','mri'):
                    source=root/modality/pid
                    if not source.exists(): continue
                    if source.is_symlink() or source.resolve()!=source or not source.is_dir():
                        raise HTTPException(409, 'Storage path requires operator-assisted deletion.')
                    target=quarantine/modality/pid
                    target.parent.mkdir(parents=True,mode=0o700,exist_ok=True)
                    source.rename(target);moved.append((source,target))
            for table in ('classification_reports','analysis_runs','report_jobs','behavioral_sessions','uploaded_assets','guided_profiles','assessment_sessions','participants'):
                conn.execute(f'DELETE FROM {table} WHERE owner_user_id=?',(owner,))
            for table in ('auth_email_challenges','pending_signups','signup_email_codes'):
                conn.execute(f'DELETE FROM {table} WHERE email=?',(user['email'],))
            conn.execute('DELETE FROM users WHERE user_id=?',(owner,))
            conn.commit();committed=True
            for job in owned_jobs:
                uploads.clean(job);job['state']='cancelled'
            if uploads is not None:
                for key,job in list(uploads.JOBS.items()):
                    if job['owner']==owner: del uploads.JOBS[key]
        except BaseException:
            if not committed:
                conn.rollback()
                for source,target in reversed(moved):
                    source.parent.mkdir(parents=True,exist_ok=True)
                    target.rename(source)
                if quarantine.exists(): shutil.rmtree(quarantine)
            raise
        finally:
            conn.close()
    from amoeba import revoke
    revoke(owner)
    if quarantine.exists():
        try: shutil.rmtree(quarantine)
        except OSError:
            # Account is already removed; report a separate cleanup issue rather
            # than pretending the account still exists or exposing file paths.
            print('ATTENDX_ACCOUNT_DELETE_STORAGE_CLEANUP_REQUIRED',flush=True)
            return {'deleted':True,'storage_cleanup_pending':True}
    return {'deleted':True,'storage_cleanup_pending':False}
