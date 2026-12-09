"""Restricted sqlite-style adapter for guarded application integration tests."""
import sqlite3
from contextvars import ContextVar
from turso_probe import Stream, SqlError, encode, decode

# Only the explicitly scoped diagnostic uses the remote database in this stage.
probe_factory = ContextVar('attendx_turso_probe_factory', default=None)

class Row(tuple):
    def __new__(cls, names, values):
        obj = super().__new__(cls, values)
        obj.names = tuple(names)
        return obj
    def keys(self): return list(self.names)
    def __getitem__(self, key):
        if isinstance(key, str):
            try: key = self.names.index(key)
            except ValueError:
                try: key = tuple(n.lower() for n in self.names).index(key.lower())
                except ValueError: raise IndexError('No item with that key') from None
        return super().__getitem__(key)

class Cursor:
    def __init__(self, result, write):
        names = [c['name'] for c in result['cols']]
        self.rows = iter([Row(names, [decode(v) for v in row]) for row in result['rows']])
        self.rowcount = int(result['affected_row_count']) if write else -1
    def __iter__(self): return self
    def __next__(self): return next(self.rows)
    def fetchone(self): return next(self.rows, None)
    def fetchall(self): return list(self.rows)

# Only these fixed additive presentation migrations are allowed in addition
# to ordinary writes. No arbitrary schema changes or new PRAGMA are enabled.
_PDF_CACHE_MIGRATIONS = frozenset({
    "ALTER TABLE CLASSIFICATION_REPORTS ADD COLUMN PRESENTATION_PDF_V2 BLOB",
    "ALTER TABLE BEHAVIORAL_SESSIONS ADD COLUMN PRESENTATION_PDF_V2 BLOB",
    "ALTER TABLE BEHAVIORAL_SESSIONS ADD COLUMN PRESENTATION_PDF_V3 BLOB",
    "ALTER TABLE AMFN_BEHAVIOR_SOURCES ADD COLUMN PRESENTATION_PDF_V3 BLOB",
    "ALTER TABLE AMFN_BEHAVIOR_SOURCES ADD COLUMN PRESENTATION_SHA256_V3 TEXT",
})

# Exact additive migrations only, never arbitrary CREATE or ALTER.
_REPORT_EMAIL_DDL = frozenset({
    "CREATE TABLE IF NOT EXISTS REPORT_JOB_PROGRESS ( JOB_ID TEXT PRIMARY KEY REFERENCES REPORT_JOBS(JOB_ID) ON DELETE CASCADE, QUEUED_AT REAL NOT NULL DEFAULT 0, PHASE_STARTED_AT REAL NOT NULL DEFAULT 0, INTERRUPTED_AT REAL NOT NULL DEFAULT 0, DOCUMENT_ATTEMPTS INTEGER NOT NULL DEFAULT 0, DOCUMENT_STATUS TEXT NOT NULL DEFAULT 'UNKNOWN', ATTACHMENT_COUNT INTEGER )",
    "CREATE TABLE IF NOT EXISTS REPORT_JOB_NOTICES ( JOB_ID TEXT NOT NULL REFERENCES REPORT_JOBS(JOB_ID) ON DELETE CASCADE, KIND TEXT NOT NULL, STATUS TEXT NOT NULL DEFAULT 'PENDING', ATTEMPTS INTEGER NOT NULL DEFAULT 0, NEXT_AT REAL NOT NULL DEFAULT 0, PRIMARY KEY(JOB_ID, KIND) )",
    'CREATE INDEX IF NOT EXISTS IDX_REPORT_JOB_NOTICES_PENDING ON REPORT_JOB_NOTICES(STATUS, NEXT_AT)',
    'CREATE TABLE IF NOT EXISTS ACCOUNT_EMAIL_PREFERENCES (OWNER_USER_ID TEXT NOT NULL PRIMARY KEY REFERENCES USERS(USER_ID) ON DELETE CASCADE, ENABLED INTEGER NOT NULL CHECK(ENABLED IN (0,1)))',
})

class Connection:
    def __init__(self, stream_factory=Stream):
        self.stream = stream_factory()
        self.in_transaction = False
        self.closed = False
        self.broken = False
        try:
            self.execute('PRAGMA foreign_keys=ON')
            if self.execute('PRAGMA foreign_keys').fetchone()[0] != 1:
                raise sqlite3.OperationalError('foreign keys not enforced')
        except BaseException:
            self.close()
            raise
    def _execute(self, sql, args=(), write=False):
        if self.closed or self.broken: raise sqlite3.ProgrammingError('connection unavailable')
        try:
            result = self.stream.request([{'type':'execute','stmt':{'sql':sql,'args':[encode(v) for v in args],'want_rows':True}}])[0]['result']
            return Cursor(result, write)
        except SqlError as exc:
            if str(exc.code).startswith('SQLITE_CONSTRAINT'):
                raise sqlite3.IntegrityError('remote constraint violation') from None
            raise sqlite3.OperationalError('remote SQL operation failed') from None
        except Exception:
            # Never retry ambiguous writes or reuse an uncertain transaction.
            self.broken = True
            raise sqlite3.OperationalError('remote stream unavailable') from None
    def execute(self, sql, parameters=()):
        command = sql.strip().split(None,1)[0].upper()
        if command == 'BEGIN':
            if self.in_transaction: raise sqlite3.OperationalError('transaction already active')
            if sql.strip().upper() != 'BEGIN IMMEDIATE': raise sqlite3.NotSupportedError('unsupported BEGIN')
            cursor = self._execute(sql, parameters)
            self.in_transaction = True
            return cursor
        if command in ('COMMIT','ROLLBACK'):
            raise sqlite3.NotSupportedError('use commit or rollback methods')
        write = command in ('INSERT','UPDATE','DELETE','REPLACE') or sql.strip().upper() in _PDF_CACHE_MIGRATIONS
        if command == 'CREATE':
            if parameters or ' '.join(sql.upper().split()) not in _REPORT_EMAIL_DDL:
                raise sqlite3.NotSupportedError('unsupported schema change')
            write = True
        if not write and command not in ('SELECT','PRAGMA'):
            raise sqlite3.NotSupportedError('unsupported SQL in guarded adapter')
        if command == 'PRAGMA' and sql.strip().upper() not in ('PRAGMA FOREIGN_KEYS=ON','PRAGMA FOREIGN_KEYS','PRAGMA FOREIGN_KEY_CHECK'):
            raise sqlite3.NotSupportedError('unsupported pragma')
        if write and not self.in_transaction:
            self.execute('BEGIN IMMEDIATE')
        return self._execute(sql, parameters, write)
    def commit(self):
        if self.in_transaction:
            self._execute('COMMIT')
            self.in_transaction = False
    def rollback(self):
        if self.in_transaction:
            self._execute('ROLLBACK')
            self.in_transaction = False
    def close(self):
        if self.closed: return
        try:
            if self.in_transaction and not self.broken: self.rollback()
        finally:
            self.closed = True
            self.stream.__exit__(None,None,None)
    def __enter__(self): return self
    def __exit__(self, typ, value, tb):
        if typ is None:
            try: self.commit()
            except Exception:
                if not self.broken: self.rollback()
                raise
        elif not self.broken: self.rollback()
        return False
