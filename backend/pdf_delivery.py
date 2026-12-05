"""Owner-scoped report presentations, separate from immutable assessment evidence."""
import json
import sqlite3

# Add a new column rather than overwriting an earlier issued presentation.
# When introducing v3, keep recognizing issued v2 cognitive bytes on re-import.
PRESENTATION = "presentation_pdf_v2"
_ALLOWED_TABLES = frozenset({"classification_reports", "behavioral_sessions"})
_MAX_PDF_BYTES = 4_000_000


def _columns(conn, table):
    if table not in _ALLOWED_TABLES:
        raise ValueError("Unexpected report table")
    return {row[0] for row in conn.execute("SELECT name FROM pragma_table_info(?)", (table,)).fetchall()}


def _ensure_cache(conn, table):
    # Cloud database connections bypass the local startup schema. An additive
    # per-table migration works on both SQLite and Turso without changing any
    # source PDF, report JSON, analytics job, or consent row.
    if PRESENTATION not in _columns(conn, table):
        try:
            with conn:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {PRESENTATION} BLOB")
        except sqlite3.OperationalError:
            if PRESENTATION not in _columns(conn, table):
                raise


def _issued_pdf(pdf):
    if not isinstance(pdf, bytes) or not pdf.startswith(b"%PDF-") or len(pdf) > _MAX_PDF_BYTES or not pdf.rstrip().endswith(b"%%EOF"):
        raise ValueError("Unable to issue a valid report PDF.")
    return pdf


def _cache(conn, table, key, value, owner, generate, *, original_if_empty=False):
    if table not in _ALLOWED_TABLES or (table, key) not in {
        ("behavioral_sessions", "session_id"), ("classification_reports", "report_id"),
    }:
        raise ValueError("Unexpected report table or key")
    _ensure_cache(conn, table)
    where = f"{key}=? AND owner_user_id=?"
    stored = conn.execute(f"SELECT {PRESENTATION} FROM {table} WHERE {where}", (value, owner)).fetchone()
    if not stored:
        return None
    if stored[0] is not None:
        return _issued_pdf(stored[0])
    pdf = _issued_pdf(generate())
    # Concurrent requests may render twice, but only the first PDF is issued.
    # A cognitive attempt without any earlier PDF can use these same bytes as
    # its original; historical issued bytes must never be replaced.
    extras = ", cognitive_pdf=COALESCE(cognitive_pdf, ?)" if original_if_empty else ""
    args = (pdf, pdf, value, owner) if original_if_empty else (pdf, value, owner)
    with conn:
        conn.execute(f"UPDATE {table} SET {PRESENTATION}=?{extras} WHERE {where} AND {PRESENTATION} IS NULL", args)
        stored = conn.execute(f"SELECT {PRESENTATION} FROM {table} WHERE {where}", (value, owner)).fetchone()
    return _issued_pdf(stored[0]) if stored and stored[0] is not None else None


def saved_report_pdf(conn, report_id, owner, renderer):
    row = conn.execute("""SELECT r.report_json,r.created_at,r.session_id,r.owner_user_id
        FROM classification_reports r JOIN analysis_runs a ON a.run_id=r.run_id
        WHERE r.report_id=? AND r.owner_user_id=? AND a.status='completed'""", (report_id, owner)).fetchone()
    if not row:
        return None
    def generate():
        from participants import enrich_original_nih_display
        from report_visual_api import artifact_folder
        report = enrich_original_nih_display(conn, row, report_id, json.loads(row["report_json"]))
        return renderer(report, row["created_at"], report_id, artifact_folder(conn, row, report))
    return _cache(conn, "classification_reports", "report_id", report_id, owner, generate)


def saved_cognitive_pdf(conn, session_id, owner, *, attempt_id=None):
    from cognitive_reuse import render_cognitive_pdf
    from report_jobs import complete_tasks

    row = conn.execute("""SELECT b.session_id AS attempt_id,b.payload_json,b.completed_at,b.task_version
        FROM behavioral_sessions b JOIN assessment_sessions s ON s.session_id=b.assessment_session_id
        WHERE s.session_id=? AND s.owner_user_id=? AND b.owner_user_id=? AND b.status='completed'
        AND s.status<>'cancelled'
        AND s.consent_status='acknowledged' AND b.participant_id=s.participant_id
        AND (? IS NULL OR b.session_id=?)
        ORDER BY b.created_at DESC,b.rowid DESC LIMIT 1""", (session_id, owner, owner, attempt_id, attempt_id)).fetchone()
    if not row or not row["completed_at"]:
        return None
    data = json.loads(row["payload_json"])
    if not complete_tasks(data, row["task_version"]):
        return None
    return _cache(conn, "behavioral_sessions", "session_id", row["attempt_id"], owner,
                  lambda: render_cognitive_pdf(session_id, row["attempt_id"], data, row["completed_at"], row["task_version"]),
                  original_if_empty=True)


def cognitive_presentations(conn, owner, attempt):
    """Previously issued and current ordinary PDFs, without writing on import."""
    if PRESENTATION not in _columns(conn, "behavioral_sessions"):
        return ()
    row = conn.execute(f"""SELECT b.{PRESENTATION} FROM behavioral_sessions b JOIN assessment_sessions s
        ON s.session_id=b.assessment_session_id AND s.owner_user_id=b.owner_user_id
        AND s.participant_id=b.participant_id
        WHERE b.session_id=? AND b.owner_user_id=? AND b.status='completed'
        AND s.consent_status='acknowledged' AND s.status<>'cancelled'""", (attempt, owner)).fetchone()
    return (row[0],) if row and isinstance(row[0], bytes) else ()


def pdf_headers(filename, preview=False):
    return {"Content-Disposition": f'{"inline" if preview else "attachment"}; filename="{filename}"',
            "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}
