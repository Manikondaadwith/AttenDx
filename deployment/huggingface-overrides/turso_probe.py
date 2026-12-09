"""Private staging only: migrate empty schema and test libSQL HTTPS semantics."""
import base64
import os
import re
import secrets
import time
import threading
import traceback
from contextlib import closing
from urllib.parse import urlsplit
import httpx

_LOCK = threading.Lock()
_TRACE = threading.local()

def mark(phase, operation=None):
    _TRACE.phase = phase
    _TRACE.operation = operation

def label(sql):
    # Only labels derived from static probe SQL; never return SQL or arguments.
    sql=sql.strip().upper()
    if sql.startswith('PRAGMA FOREIGN_KEYS='): return 'enable_foreign_keys'
    if sql.startswith('PRAGMA FOREIGN_KEYS'): return 'read_foreign_keys'
    if sql.startswith('PRAGMA FOREIGN_KEY_CHECK'): return 'foreign_key_check'
    if sql == 'SELECT 1': return 'select_one'
    if 'FROM SQLITE_MASTER' in sql: return 'read_schema'
    if sql.startswith('CREATE '): return 'create_schema_object'
    if sql.startswith('INSERT INTO SCHEMA_MIGRATIONS'): return 'insert_migration_marker'
    if sql.startswith('INSERT INTO USERS'): return 'insert_synthetic_user'
    if sql.startswith('INSERT INTO PARTICIPANTS'): return 'insert_synthetic_participant'
    if sql.startswith('INSERT INTO AMFN_BEHAVIOR_SOURCES'): return 'insert_synthetic_blob'
    if sql.startswith('SELECT ISSUED_PDF'): return 'read_synthetic_blob'
    if sql.startswith('SELECT VERSION'): return 'read_migration_markers'
    if sql.startswith('SELECT COUNT'): return 'verify_rollback'
    if sql in ('BEGIN IMMEDIATE','COMMIT','ROLLBACK'): return sql.lower().replace(' ','_')
    return 'other_static_sql'

def category(exc):
    # Fixed categories only; no exception text ever returned or logged.
    msg=str(exc).lower()
    rules=[('outbound_network_restriction',('network access','outbound','network is disabled','networking is disabled','not allowed to connect','internet access','network calls','network request','external network')),
           ('authentication_or_permission',('unauthorized','forbidden','permission denied','invalid token','authentication','not authorized')),
           ('foreign_key_constraint',('foreign key constraint','foreign key mismatch')),
           ('missing_table_or_column',('no such table','no such column','has no column')),
           ('unsupported_sql_or_pragma',('not supported','unsupported','syntax error','not implemented')),
           ('dns_resolution',('name resolution','name or service not known','getaddrinfo')),
           ('tls_certificate',('certificate verify','ssl','tls handshake')),
           ('timeout',('timed out','timeout')),
           ('connection_failure',('connection refused','connection reset','connect error','failed to connect')),
           ('transaction_state',('transaction','baton','stream expired','stream not found')),
           ('gpu_or_queue_quota',('gpu quota','zerogpu','quota exceeded'))]
    return next((name for name,patterns in rules if any(x in msg for x in patterns)),'unclassified')

def annotate(exc):
    if not hasattr(exc,'attendx_context'):
        exc.attendx_context = (getattr(_TRACE,'phase','unknown'),getattr(_TRACE,'operation',None))
    return exc


class ProbeError(Exception):
    pass

class SqlError(ProbeError):
    def __init__(self, code, message="", extended_code=None):
        self.code = code
        self.extended_code = extended_code
        self.message_category = category(Exception(message))
        super().__init__('remote_sql_error')

def require(condition, reason):
    if not condition:
        raise ProbeError(reason)

def encode(v):
    if v is None: return {'type':'null'}
    if isinstance(v, int): return {'type':'integer','value':str(int(v))}
    if isinstance(v, float): return {'type':'float','value':v}
    if isinstance(v, bytes): return {'type':'blob','base64':base64.b64encode(v).decode('ascii')}
    if isinstance(v, str): return {'type':'text','value':v}
    raise ProbeError('unsupported_parameter')

def decode_blob(value):
    # Hrana servers may omit trailing Base64 padding. Accept only standard,
    # canonical Base64, either fully padded or entirely unpadded.
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9+/]*={0,2}', value):
        raise ProbeError('invalid_blob_base64')
    unpadded = value.rstrip('=')
    if len(unpadded) % 4 == 1:
        raise ProbeError('invalid_blob_base64')
    padded = unpadded + '=' * (-len(unpadded) % 4)
    if value not in (unpadded, padded):
        raise ProbeError('invalid_blob_base64')
    try:
        decoded = base64.b64decode(padded, validate=True)
    except ValueError:
        raise ProbeError('invalid_blob_base64') from None
    if base64.b64encode(decoded).decode('ascii') != padded:
        raise ProbeError('invalid_blob_base64')
    return decoded


def decode(v):
    t=v['type']
    if t=='null': return None
    if t=='integer': return int(v['value'])
    if t=='float': return float(v['value'])
    if t=='text': return v['value']
    if t=='blob': return decode_blob(v['base64'])
    raise ProbeError('unsupported_result_type')

_AUTH_CLIENT=None
_AUTH_CLIENT_ID=None
_AUTH_CLIENT_LOCK=threading.Lock()

def auth_client(url,token):
    global _AUTH_CLIENT,_AUTH_CLIENT_ID
    with _AUTH_CLIENT_LOCK:
        identity=(url,token)
        if _AUTH_CLIENT is None or _AUTH_CLIENT_ID!=identity:
            # Configuration is immutable in a running Space; do not close an in-flight client on change.
            _AUTH_CLIENT=httpx.Client(headers={'Authorization':'Bearer '+token},timeout=30,follow_redirects=False,trust_env=False,limits=httpx.Limits(max_connections=12,max_keepalive_connections=8,keepalive_expiry=30))
            _AUTH_CLIENT_ID=identity
        return _AUTH_CLIENT

class Stream:
    def __init__(self, *, reuse_auth_client=False):
        url=urlsplit(os.environ.get('TURSO_DATABASE_URL','').strip())
        token=os.environ.get('TURSO_AUTH_TOKEN','').strip()
        require(bool(token),'missing_database_token')
        require(url.scheme in ('libsql','https') and bool(url.hostname) and url.hostname.endswith('.turso.io') and not url.username and not url.password and not url.query and not url.fragment and url.path in ('','/') and url.port in (None,443),'invalid_database_url')
        self.url='https://'+url.hostname+'/v2/pipeline'
        self.baton=None
        self.owns_client=not reuse_auth_client
        self.client=(auth_client(self.url,token) if reuse_auth_client else httpx.Client(headers={'Authorization':'Bearer '+token},timeout=30,follow_redirects=False,trust_env=False))
    def __enter__(self): return self
    def __exit__(self,*exc):
        try:
            if self.baton is not None: self.request([{'type':'close'}])
        except Exception: pass
        finally:
            if self.owns_client:self.client.close()
    def request(self, requests):
        response=self.client.post(self.url,json={'baton':self.baton,'requests':requests})
        if response.status_code!=200: raise ProbeError('http_status_'+str(response.status_code))
        payload=response.json(); self.baton=payload.get('baton')
        if payload.get('base_url'):
            base=urlsplit(payload['base_url'])
            require(base.scheme=='https' and bool(base.hostname) and base.hostname.endswith('.turso.io') and not base.username and not base.password and base.port in (None,443) and not base.query and not base.fragment,'unexpected_stream_host')
            self.url=payload['base_url'].rstrip('/')+'/v2/pipeline'
        results=payload['results']; require(len(results)==len(requests),'response_count_mismatch')
        for r in results:
            if r['type']=='error':
                err=r['error']
                raise SqlError(err.get('code','UNKNOWN'),err.get('message',''),err.get('extended_code'))
            require(r['type']=='ok','unexpected_response')
        return [r['response'] for r in results]
    def many(self, statements):
        mark(getattr(_TRACE,'phase','unknown'),label(statements[0][0]) if len(statements)==1 else 'schema_or_migration_batch')
        req=[{'type':'execute','stmt':{'sql':sql,'args':[encode(v) for v in args],'want_rows':True}} for sql,args in statements]
        try:
            return [[tuple(decode(v) for v in row) for row in r['result']['rows']] for r in self.request(req)]
        except Exception as exc:
            annotate(exc)
            raise
    def execute(self, sql, args=()): return self.many([(sql,args)])[0]

SCHEMA_QUERY="SELECT type,name,tbl_name,sql FROM sqlite_master WHERE sql IS NOT NULL AND name NOT LIKE 'sqlite_%' ORDER BY rowid"

def normalized(rows):
    return {(kind,name,table):re.sub(r'\s+',' ',sql.strip()).rstrip(';') for kind,name,table,sql in rows}

def probe(factory, schema, migrations):
    mark('schema_initialization')
    expected=normalized(schema)
    tables = {name for kind, name, _ in expected if kind == 'table'}
    additions = {'account_email_preferences', 'report_job_progress', 'report_job_notices'}
    require(additions.issubset(tables) and len(tables - additions) == 20, 'unexpected_local_schema')
    with factory() as s:
        require(s.execute('SELECT 1')==[(1,)],'connection_check')
        s.execute('PRAGMA foreign_keys=ON')
        require(s.execute('PRAGMA foreign_keys')==[(1,)],'foreign_keys_disabled')
        actual=s.execute(SCHEMA_QUERY)
        if not actual:
            s.execute('BEGIN IMMEDIATE')
            try:
                # Re-check under lock. Never overwrite an existing database.
                require(not s.execute(SCHEMA_QUERY),'database_not_empty_under_lock')
                s.many([(r[3],()) for r in schema])
                s.many([('INSERT INTO schema_migrations(version,applied_at) VALUES (?,?)',r) for r in migrations])
                require(normalized(s.execute(SCHEMA_QUERY))==expected,'schema_mismatch_before_commit')
                s.execute('COMMIT')
            except Exception:
                try: s.execute('ROLLBACK')
                except Exception: pass
                raise
        else:
            require(normalized(actual)==expected,'existing_schema_mismatch_no_changes_made')
    # Fresh stream: prove the migration is committed remotely.
    mark('fresh_schema_and_transaction')
    with factory() as s:
        require(normalized(s.execute(SCHEMA_QUERY))==expected,'schema_mismatch_after_commit')
        require({r[0] for r in migrations}.issubset({r[0] for r in s.execute('SELECT version FROM schema_migrations')}),'migration_markers_missing')
        s.execute('PRAGMA foreign_keys=ON')
        require(s.execute('PRAGMA foreign_keys')==[(1,)],'foreign_keys_disabled')
        tag='probe-'+secrets.token_hex(16); email=tag+'@example.invalid'; blob=b'\x00synthetic\xff'
        s.execute('BEGIN IMMEDIATE')
        try:
            s.execute('INSERT INTO users(email,name,participant_id,password_hash,created_at,user_id) VALUES (?,?,?,?,?,?)',(email,'Synthetic',tag,'not-a-password-hash',int(time.time()),tag))
            s.execute('INSERT INTO participants(participant_id,owner_user_id,created_at) VALUES (?,?,?)',(tag,tag,1))
            s.execute('INSERT INTO amfn_behavior_sources(source_id,owner_user_id,assessment_date,record_json,evidence_json,issued_pdf) VALUES (?,?,?,?,?,?)',(tag,tag,'2000-01-01','{}','{}',blob))
            require(s.execute('SELECT issued_pdf FROM amfn_behavior_sources WHERE source_id=?',(tag,))==[(blob,)],'blob_roundtrip_failed')
            try:
                s.execute('INSERT INTO participants(participant_id,owner_user_id,created_at) VALUES (?,?,?)',(tag+'-orphan',tag+'-missing',1))
            except SqlError as exc:
                require(exc.code in ('SQLITE_CONSTRAINT_FOREIGNKEY','SQLITE_CONSTRAINT'),'foreign_key_error_unexpected')
            else: raise ProbeError('foreign_key_not_enforced')
        except Exception as exc:
            annotate(exc)
            try: s.execute('ROLLBACK')
            except Exception: pass
            raise
        else:
            s.execute('ROLLBACK')
    mark('rollback_verification')
    with factory() as s:
        for table,column,value in [('users','email',email),('participants','participant_id',tag),('amfn_behavior_sources','source_id',tag)]:
            require(s.execute(f'SELECT count(*) FROM {table} WHERE {column}=?',(value,))==[(0,)],'rollback_failed')
        require(not s.execute('PRAGMA foreign_key_check'),'foreign_key_integrity_failed')
    return {'status':'PASS','https_connection':'PASS','schema_tables':len(tables),'explicit_indexes':sum(k[0]=='index' for k in expected),'fresh_connection_schema':'PASS','foreign_keys':'PASS','blob_roundtrip':'PASS','transaction_rollback':'PASS','synthetic_records_retained':False,'live_application_database_enabled':False,'external_writes_enabled':False}

def safe_code(value):
    return value if isinstance(value,str) and re.fullmatch(r'SQLITE_[A-Z0-9_]{1,80}',value) else 'OTHER'

def run_turso_probe():
    checks={}
    try:
        with _LOCK:
            mark('local_schema')
            from auth import db
            with closing(db()) as conn:
                schema=[tuple(r) for r in conn.execute(SCHEMA_QUERY)]
                migrations=[tuple(r) for r in conn.execute('SELECT version,applied_at FROM schema_migrations')]
            checks['local_schema']='PASS'
            checks['local_tables']=sum(r[0]=='table' for r in schema)
            checks['local_indexes']=sum(r[0]=='index' for r in schema)
            mark('credential_validation')
            with Stream() as stream:
                checks['credential_format']='PASS'
                mark('read_only_https_connection')
                require(stream.execute('SELECT 1')==[(1,)],'connection_check')
                checks['https_select_one']='PASS'
            return {**probe(Stream,schema,migrations),'diagnostic_checks':checks}
    except Exception as exc:
        phase,operation=getattr(exc,'attendx_context',(getattr(_TRACE,'phase','unknown'),getattr(_TRACE,'operation',None)))
        result={'status':'FAIL','phase':phase,'operation':operation,'checks':checks,
                'error_type':type(exc).__name__,'error_module':type(exc).__module__,
                'category':category(exc),'external_writes_enabled':False}
        if isinstance(exc,SqlError):
            result.update(reason='remote_sql_error',code=safe_code(exc.code),extended_code=safe_code(exc.extended_code),category=exc.message_category)
        elif isinstance(exc,ProbeError):
            # ProbeError messages are all fixed strings in this module.
            result['reason']=str(exc)
        # The source locations are only our own static file/line/function names.
        result['probe_frames']=[{'function':f.name,'line':f.lineno} for f in traceback.extract_tb(exc.__traceback__) if f.filename==__file__][-5:]
        return result
