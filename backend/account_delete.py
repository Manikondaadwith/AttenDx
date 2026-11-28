from pathlib import Path
import hmac
import json
import shutil
import os
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field
from auth import db, password_hash
from participants import current_user

router = APIRouter(prefix='/api/account', tags=['account'])

class DeleteRequest(BaseModel):
    password: str = Field(min_length=1, max_length=200)

@router.post('/delete')
def delete_account(body: DeleteRequest, authorization: str | None = Header(default=None)):
    user = current_user(authorization)
    conn = db()
    try:
        conn.execute('BEGIN IMMEDIATE')
        row = conn.execute('SELECT password_hash FROM users WHERE user_id=?', (user['user_id'],)).fetchone()
        if not row:
            raise HTTPException(404, 'Account not found.')
        salt = bytes.fromhex(row['password_hash'].split(':', 1)[0])
        if not hmac.compare_digest(password_hash(body.password, salt), row['password_hash']):
            raise HTTPException(403, 'Password is incorrect.')
        paths = list(conn.execute('SELECT storage_path,validation_details_json FROM uploaded_assets WHERE owner_user_id=?', (user['user_id'],)))
        for table in ('classification_reports','analysis_runs','report_jobs','behavioral_sessions','uploaded_assets','guided_profiles','assessment_sessions','participants'):
            conn.execute(f'DELETE FROM {table} WHERE owner_user_id=?', (user['user_id'],))
        conn.execute('DELETE FROM users WHERE user_id=?', (user['user_id'],))
        conn.commit()
        root = Path(os.getenv('ATTENDX_UPLOAD_DIR', Path(__file__).with_name('uploads'))).resolve()
        for stored in paths:
            path = (root / stored['storage_path']).resolve()
            if path.is_relative_to(root):
                details = json.loads(stored['validation_details_json'] or '{}')
                if details.get('sidecar_sha256') and len(path.relative_to(root).parts) == 5:
                    shutil.rmtree(path.parent, ignore_errors=True)
                else:
                    path.unlink(missing_ok=True)
        return {'deleted': True}
    finally:
        conn.close()
