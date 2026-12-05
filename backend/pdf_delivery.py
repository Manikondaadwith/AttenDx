"""Owner-scoped report presentations, separate from immutable assessment evidence."""
import hashlib
import hmac
import json
import os
import sqlite3
from datetime import datetime, timezone

# Keep the approved combined PDF and previously issued cognitive bytes intact.
PRESENTATION = "presentation_pdf_v2"
COGNITIVE_PRESENTATION = "presentation_pdf_v3"
COGNITIVE_SHA = "presentation_sha256_v3"
_ALLOWED_TABLES = frozenset({"classification_reports", "behavioral_sessions", "amfn_behavior_sources"})
_ALLOWED_MIGRATIONS = {
    ("classification_reports", PRESENTATION): "BLOB",
    ("behavioral_sessions", COGNITIVE_PRESENTATION): "BLOB",
    ("amfn_behavior_sources", COGNITIVE_PRESENTATION): "BLOB",
    ("amfn_behavior_sources", COGNITIVE_SHA): "TEXT",
}
_MAX_PDF_BYTES = 4_000_000


def _columns(conn, table):
    if table not in _ALLOWED_TABLES:
        raise ValueError("Unexpected report table")
    return {row[0] for row in conn.execute("SELECT name FROM pragma_table_info(?)", (table,)).fetchall()}


def _ensure_cache(conn, table, column):
    # Cloud database connections bypass the local startup schema. An additive
    # per-table migration works on both SQLite and Turso without changing any
    # source PDF, report JSON, analytics job, or consent row.
    sql_type = _ALLOWED_MIGRATIONS[table, column]
    if column not in _columns(conn, table):
        try:
            with conn:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {sql_type}")
        except sqlite3.OperationalError:
            if column not in _columns(conn, table):
                raise


def _issued_pdf(pdf):
    if not isinstance(pdf, bytes) or not pdf.startswith(b"%PDF-") or len(pdf) > _MAX_PDF_BYTES or not pdf.rstrip().endswith(b"%%EOF"):
        raise ValueError("Unable to issue a valid report PDF.")
    return pdf


def _cache(conn, table, key, value, owner, generate, *, column=PRESENTATION, original_if_empty=False):
    if table not in _ALLOWED_TABLES or (table, key) not in {
        ("behavioral_sessions", "session_id"), ("classification_reports", "report_id"),
    }:
        raise ValueError("Unexpected report table or key")
    _ensure_cache(conn, table, column)
    where = f"{key}=? AND owner_user_id=?"
    stored = conn.execute(f"SELECT {column} FROM {table} WHERE {where}", (value, owner)).fetchone()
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
        conn.execute(f"UPDATE {table} SET {column}=?{extras} WHERE {where} AND {column} IS NULL", args)
        stored = conn.execute(f"SELECT {column} FROM {table} WHERE {where}", (value, owner)).fetchone()
    return _issued_pdf(stored[0]) if stored and stored[0] is not None else None


def combined_pdf_projection(conn):
    """SQL projection only; don't pull the PDF blob into History."""
    if PRESENTATION in _columns(conn, "classification_reports"):
        return f"r.{PRESENTATION} IS NOT NULL"
    return "0"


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

    row = conn.execute("""SELECT b.session_id AS attempt_id,b.payload_json,b.completed_at,b.task_version,s.participant_id,
               m.age AS multimodal_age,m.sex_male,
               json_extract(s.consent_data_json,'$.cognitive_age') AS standalone_age
        FROM behavioral_sessions b JOIN assessment_sessions s ON s.session_id=b.assessment_session_id
        LEFT JOIN multimodal_intake m ON m.session_id=s.session_id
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
    age = row["multimodal_age"] if row["multimodal_age"] is not None else row["standalone_age"]
    return _cache(conn, "behavioral_sessions", "session_id", row["attempt_id"], owner,
                  lambda: render_cognitive_pdf(session_id, row["attempt_id"], data, row["completed_at"], row["task_version"],
                                               participant_id=row["participant_id"], age=age, sex_male=row["sex_male"],
                                               generated_at=datetime.now(timezone.utc).isoformat()),
                  column=COGNITIVE_PRESENTATION, original_if_empty=True)


def cognitive_presentations(conn, owner, attempt):
    """Previously issued and current ordinary PDFs, without writing on import."""
    columns = _columns(conn, "behavioral_sessions")
    projections = [f"b.{column}" for column in (PRESENTATION, COGNITIVE_PRESENTATION) if column in columns]
    if not projections:
        return ()
    row = conn.execute(f"""SELECT {','.join(projections)} FROM behavioral_sessions b JOIN assessment_sessions s
        ON s.session_id=b.assessment_session_id AND s.owner_user_id=b.owner_user_id
        AND s.participant_id=b.participant_id
        WHERE b.session_id=? AND b.owner_user_id=? AND b.status='completed'
        AND s.consent_status='acknowledged' AND s.status<>'cancelled'""", (attempt, owner)).fetchone()
    return tuple(item for item in row if isinstance(item, bytes)) if row else ()


def signed_presentation_original(conn, owner, pdf):
    """An unchanged presentation can only resolve to its owner's retained original."""
    if not {COGNITIVE_PRESENTATION, COGNITIVE_SHA} <= _columns(conn, "amfn_behavior_sources"):
        return None
    digest = hashlib.sha256(pdf).hexdigest()
    rows = conn.execute(f"""SELECT {COGNITIVE_PRESENTATION},issued_pdf,issued_pdf_sha256
        FROM amfn_behavior_sources WHERE owner_user_id=? AND {COGNITIVE_SHA}=?
        AND issuer IS NOT NULL LIMIT 2""", (owner, digest)).fetchall()
    if len(rows) != 1:
        return None
    presentation, original, original_digest = rows[0]
    if (not isinstance(presentation, bytes) or not hmac.compare_digest(presentation, pdf)
            or not isinstance(original, bytes) or not isinstance(original_digest, str)
            or not hmac.compare_digest(hashlib.sha256(original).hexdigest(), original_digest)):
        return None
    return original


def _signed_presentation(conn, owner, source_id, source, fallback=None):
    from report_pdf import render_imported_cognitive_pdf

    _ensure_cache(conn, "amfn_behavior_sources", COGNITIVE_PRESENTATION)
    _ensure_cache(conn, "amfn_behavior_sources", COGNITIVE_SHA)
    where = "source_id=? AND owner_user_id=? AND issued_pdf_sha256=?"
    args = (source_id, owner, source["issued_pdf_sha256"])

    def load():
        return conn.execute(f"""SELECT {COGNITIVE_PRESENTATION},{COGNITIVE_SHA}
            FROM amfn_behavior_sources WHERE {where}""", args).fetchone()

    def stored(row):
        if row and row[0] is not None:
            pdf = _issued_pdf(row[0])
            if row[1] != hashlib.sha256(pdf).hexdigest():
                raise ValueError("Issued cognitive PDF does not match its retained fingerprint.")
            return pdf
        return None

    row = load()
    if (pdf := stored(row)) is not None:
        return pdf
    if not row:
        return None
    origin = conn.execute("""SELECT s.session_id,s.participant_id FROM amfn_behavior_grants g
        JOIN assessment_sessions s ON s.session_id=g.session_id
        WHERE g.source_id=? AND s.owner_user_id=? AND s.consent_status='acknowledged'
        ORDER BY g.rowid LIMIT 1""", (source_id, owner)).fetchone() or fallback
    if not origin:
        return None
    pdf = _issued_pdf(render_imported_cognitive_pdf(
        source_id, origin["session_id"], json.loads(source["record_json"]), datetime.now(timezone.utc).isoformat(),
        participant_id=origin["participant_id"], sex_male=source["encoded_sex"],
        assessment_date=source["assessment_date"] or None,
    ))
    digest = hashlib.sha256(pdf).hexdigest()
    # Compare-and-set: concurrent generations return only the first issued bytes.
    with conn:
        conn.execute(f"""UPDATE amfn_behavior_sources SET {COGNITIVE_PRESENTATION}=?,{COGNITIVE_SHA}=?
            WHERE {where} AND {COGNITIVE_PRESENTATION} IS NULL AND {COGNITIVE_SHA} IS NULL""",
            (pdf, digest, *args))
        row = load()
    return stored(row)


def cognitive_document_reference(session, details, source):
    """Record only document linkage/provenance in the immutable job snapshot."""
    if not source:
        return None
    source_id = source["source_id"]
    common = {"source_id": source_id, "owner_user_id": session["owner_user_id"],
              "participant_id": session["participant_id"], "session_id": session["session_id"],
              "assessment_date": source.get("assessment_date") or None,
              "recorded_age": json.loads(source["record_json"])["age"],
              "intake_age": details["age"], "sex_male": details["sex_male"]}
    if source.get("source_kind") == "browser":
        return {**common, "kind": "browser_attempt", "attempt_id": source["attempt_id"],
                "origin_id": source["origin_id"], "origin_participant_id": source["origin_participant_id"],
                "task_version": source["task_version"], "fingerprint": source["attempt_payload_sha256"]}
    if source.get("issuer") and source.get("issued_pdf_sha256"):
        return {**common, "kind": "signed_original", "fingerprint": source["issued_pdf_sha256"],
                "issuer": source["issuer"]}
    # Operator-registered measurements are valid scientific inputs in their own
    # scope but do not imply a retained PDF or an invented task attempt.
    return None


def _completed_source(conn, report_id, owner):
    """Return only a source named by this completed analysis, never a latest attempt."""
    row = conn.execute("""SELECT j.inputs_json,r.session_id,r.participant_id
        FROM classification_reports r JOIN analysis_runs a ON a.run_id=r.run_id AND a.status='completed'
          AND a.owner_user_id=r.owner_user_id AND a.session_id=r.session_id AND a.participant_id=r.participant_id
        JOIN report_jobs j ON j.job_id=r.run_id AND j.report_id=r.report_id AND j.session_id=r.session_id
          AND j.owner_user_id=r.owner_user_id AND j.status='completed' AND j.kind='multimodal'
        JOIN assessment_sessions s ON s.session_id=r.session_id AND s.owner_user_id=r.owner_user_id
          AND s.participant_id=r.participant_id AND s.consent_status='acknowledged' AND s.status='completed'
        WHERE r.report_id=? AND r.owner_user_id=?""", (report_id, owner)).fetchone()
    if not row:
        return None, None
    snapshot = json.loads(row["inputs_json"])
    ref = snapshot.get("cognitive_pdf_reference")
    if (not ref or snapshot.get("session_id") != row["session_id"]
            or snapshot.get("participant_id") != row["participant_id"]
            or (snapshot.get("behavior_source_id") and snapshot["behavior_source_id"] != ref.get("source_id"))
            or any(ref.get(k, v) != v for k, v in (("owner_user_id", owner),
                ("participant_id", row["participant_id"]), ("session_id", row["session_id"])))):
        return None, None
    return snapshot, ref


def _bound_browser(conn, owner, ref):
    from cognitive_reuse import ATTEMPT, PREFIX
    from report_jobs import complete_tasks

    source_id = ref.get("source_id")
    if not isinstance(source_id, str) or not source_id.startswith(PREFIX):
        return None
    attempt = source_id.removeprefix(PREFIX)
    if not ATTEMPT.fullmatch(attempt) or ref.get("attempt_id", attempt) != attempt:
        return None
    row = conn.execute("""SELECT b.session_id,b.assessment_session_id,b.participant_id,b.task_version,
        b.payload_json,b.completed_at,b.cognitive_pdf IS NOT NULL AS has_pdf
        FROM behavioral_sessions b JOIN assessment_sessions s ON s.session_id=b.assessment_session_id
          AND s.owner_user_id=b.owner_user_id AND s.participant_id=b.participant_id
        WHERE b.session_id=? AND b.owner_user_id=? AND b.status='completed'
          AND s.consent_status='acknowledged' AND s.status<>'cancelled'""", (attempt, owner)).fetchone()
    if (not row or not row["completed_at"] or any(ref.get(k, row[v]) != row[v] for k, v in (
            ("origin_id", "assessment_session_id"), ("origin_participant_id", "participant_id"),
            ("task_version", "task_version"), ("assessment_date", "completed_at")))):
        return None
    if ref.get("fingerprint") and not hmac.compare_digest(
            ref["fingerprint"], hashlib.sha256(row["payload_json"].encode()).hexdigest()):
        return None
    if not complete_tasks(json.loads(row["payload_json"]), row["task_version"]):
        return None
    return row


def _bound_signed(conn, owner, snapshot, ref, *, include_pdf=False):
    from compatible_pdf import bundle_binding, read_claims, source_date, source_age_matches, verified_behavior
    from fastapi import HTTPException

    row = conn.execute(f"""SELECT issuer,issued_pdf_sha256,issued_pdf IS NOT NULL AS has_pdf
        {",issued_pdf,record_json,assessment_date,encoded_sex,acquisition" if include_pdf else ""} FROM amfn_behavior_sources
        WHERE source_id=? AND owner_user_id=?""", (ref.get("source_id"), owner)).fetchone()
    if not row or not row["issuer"] or not row["has_pdf"] or not row["issued_pdf_sha256"]:
        return None
    try:
        keys = json.loads(os.getenv("ATTENDX_MODEL3_ISSUER_KEYS", "{}"))
    except ValueError:
        return None
    if not isinstance(keys, dict) or row["issuer"] not in keys or any(ref.get(k, row[v]) != row[v] for k, v in (
            ("issuer", "issuer"), ("fingerprint", "issued_pdf_sha256"))):
        return None
    if not include_pdf:
        return row
    pdf = row["issued_pdf"]
    try:
        if not isinstance(pdf, bytes) or not pdf.startswith(b"%PDF-") or len(pdf) > 8 * 1024 * 1024 or b"%%EOF" not in pdf[-1024:]:
            return None
        claims = read_claims(pdf, retained=True)
        if not claims or source_date(claims) != row["assessment_date"]:
            return None
        record = json.loads(row["record_json"])
        verified = verified_behavior(claims)
        if any(record.get(field) != value for field, value in verified.items() if field != "score_provenance"):
            return None
        if "intake_age" in ref and not source_age_matches(claims, verified["age"], ref["intake_age"]):
            return None
        if "recorded_age" in ref and verified["age"] != ref["recorded_age"]:
            return None
    except (HTTPException, KeyError, TypeError, ValueError):
        return None
    if (not claims or not hmac.compare_digest(hashlib.sha256(pdf).hexdigest(), row["issued_pdf_sha256"])
            or claims.get("issuer") != row["issuer"] or claims.get("owner_user_id") != owner
            or claims.get("audience") != os.getenv("ATTENDX_MODEL3_AUDIENCE")
            or claims.get("recordings") != bundle_binding(snapshot.get("assets") or {})
            or claims.get("sex_male") != row["encoded_sex"]
            or claims.get("mri_site_acquisition") != row["acquisition"]
            or ("site_acquisition" in snapshot and snapshot["site_acquisition"] != row["acquisition"])
            or ("sex_male" in snapshot and claims.get("sex_male") != snapshot["sex_male"])):
        return None
    return row


def cognitive_document_states(conn, owner, report_id=None):
    """One metadata-only SELECT for History; never reads PDF blobs or task payloads.

    This is a hint about ready/preparable documents. Every download still checks
    the archived cryptographic claims or exact attempt again.
    """
    from cognitive_reuse import PREFIX

    try:
        keys = json.loads(os.getenv("ATTENDX_MODEL3_ISSUER_KEYS", "{}"))
    except ValueError:
        keys = {}
    if not isinstance(keys, dict):
        keys = {}
    b_cache = f"b.{COGNITIVE_PRESENTATION} IS NOT NULL" if COGNITIVE_PRESENTATION in _columns(conn, "behavioral_sessions") else "0"
    v_cache = f"v.{COGNITIVE_PRESENTATION} IS NOT NULL" if COGNITIVE_PRESENTATION in _columns(conn, "amfn_behavior_sources") else "0"
    rows = conn.execute(f"""SELECT bound.report_id,bound.reference,
        b.session_id AS attempt_id,b.assessment_session_id AS origin_id,b.participant_id AS origin_participant,
        b.task_version,b.completed_at,b.cognitive_pdf IS NOT NULL AS browser_pdf,
        v.issuer,v.issued_pdf_sha256,v.issued_pdf IS NOT NULL AS signed_pdf,
        {b_cache} AS browser_presentation,{v_cache} AS signed_presentation
        FROM (SELECT r.report_id,
                 json_extract(j.inputs_json,'$.cognitive_pdf_reference') AS reference,
                 json_extract(j.inputs_json,'$.cognitive_pdf_reference.source_id') AS source_id
              FROM classification_reports r JOIN analysis_runs a ON a.run_id=r.run_id AND a.status='completed'
                AND a.owner_user_id=r.owner_user_id AND a.session_id=r.session_id AND a.participant_id=r.participant_id
              JOIN report_jobs j ON j.job_id=r.run_id AND j.report_id=r.report_id AND j.session_id=r.session_id
                AND j.owner_user_id=r.owner_user_id AND j.status='completed' AND j.kind='multimodal'
              JOIN assessment_sessions s ON s.session_id=r.session_id AND s.owner_user_id=r.owner_user_id
                AND s.participant_id=r.participant_id AND s.consent_status='acknowledged' AND s.status='completed'
              WHERE r.owner_user_id=? AND (? IS NULL OR r.report_id=?)
                AND json_valid(j.inputs_json)
                AND json_extract(j.inputs_json,'$.session_id')=r.session_id
                AND json_extract(j.inputs_json,'$.participant_id')=r.participant_id
                AND COALESCE(json_extract(j.inputs_json,'$.behavior_source_id'),
                             json_extract(j.inputs_json,'$.cognitive_pdf_reference.source_id'))
                         =json_extract(j.inputs_json,'$.cognitive_pdf_reference.source_id')
                AND COALESCE(json_extract(j.inputs_json,'$.cognitive_pdf_reference.owner_user_id'), r.owner_user_id)=r.owner_user_id
                AND COALESCE(json_extract(j.inputs_json,'$.cognitive_pdf_reference.participant_id'), r.participant_id)=r.participant_id
                AND COALESCE(json_extract(j.inputs_json,'$.cognitive_pdf_reference.session_id'), r.session_id)=r.session_id
             ) AS bound
        LEFT JOIN (behavioral_sessions b JOIN assessment_sessions origin
              ON origin.session_id=b.assessment_session_id AND origin.owner_user_id=b.owner_user_id
               AND origin.participant_id=b.participant_id AND origin.consent_status='acknowledged'
               AND origin.status<>'cancelled')
            ON b.session_id=substr(bound.source_id,15) AND substr(bound.source_id,1,14)='browser-proxy-'
             AND b.owner_user_id=? AND b.status='completed' AND b.completed_at IS NOT NULL
        LEFT JOIN amfn_behavior_sources v ON v.source_id=bound.source_id AND v.owner_user_id=?""",
        (owner, report_id, report_id, owner, owner))
    states = {}
    for row in rows:
        ref = json.loads(row["reference"])
        source_id, kind = ref.get("source_id"), ref.get("kind")
        if kind == "browser_attempt" or (kind == "verified_source_pdf" and isinstance(source_id, str)
                                           and source_id.startswith(PREFIX)):
            if row["attempt_id"] and all(ref.get(k, row[v]) == row[v] for k, v in (
                    ("attempt_id", "attempt_id"), ("origin_id", "origin_id"),
                    ("origin_participant_id", "origin_participant"), ("task_version", "task_version"),
                    ("assessment_date", "completed_at"))):
                if row["browser_presentation"]:
                    states[row["report_id"]] = "ready"
                elif row["browser_pdf"] or not ref.get("pdf_fingerprint"):
                    states[row["report_id"]] = "preparable"
        elif (kind in ("signed_original", "verified_source_pdf") and row["signed_pdf"]
              and row["issuer"] in keys and row["issued_pdf_sha256"]
              and ref.get("issuer", row["issuer"]) == row["issuer"]
              and ref.get("fingerprint", row["issued_pdf_sha256"]) == row["issued_pdf_sha256"]):
            states[row["report_id"]] = "ready" if row["signed_presentation"] else "preparable"
    return states


def associated_cognitive_document(conn, report_id, owner, *, prepare=False):
    """Return (state, bytes) for the report's retained immutable cognitive source."""
    from cognitive_reuse import PREFIX, stored_browser_pdf
    snapshot, ref = _completed_source(conn, report_id, owner)
    if not ref:
        return "unavailable", None
    kind, source_id = ref.get("kind"), ref.get("source_id")
    if kind == "browser_attempt" or (kind == "verified_source_pdf" and isinstance(source_id, str) and source_id.startswith(PREFIX)):
        row = _bound_browser(conn, owner, ref)
        if row is None:
            return "unavailable", None
        if ref.get("pdf_fingerprint") and not row["has_pdf"]:
            return "unavailable", None
        if not prepare:
            return cognitive_document_states(conn, owner, report_id).get(report_id, "unavailable"), None
        if ref.get("pdf_fingerprint"):
            issued = _issued_pdf(stored_browser_pdf(conn, owner, row["session_id"]))
            if not hmac.compare_digest(ref["pdf_fingerprint"], hashlib.sha256(issued).hexdigest()):
                return "unavailable", None
        pdf = saved_cognitive_pdf(conn, row["assessment_session_id"], owner, attempt_id=row["session_id"])
        return ("ready", pdf) if pdf is not None else ("unavailable", None)
    if kind in ("signed_original", "verified_source_pdf"):
        signed = _bound_signed(conn, owner, snapshot, ref, include_pdf=prepare)
        if signed is None:
            return "unavailable", None
        if not prepare:
            return cognitive_document_states(conn, owner, report_id).get(report_id, "unavailable"), None
        pdf = _signed_presentation(conn, owner, source_id, signed, fallback=snapshot)
        return ("ready", pdf) if pdf is not None else ("unavailable", None)
    return "unavailable", None


def signed_history_cognitive_pdf(conn, session, owner, source):
    """Render an already eligible History source; do not select it or run analysis."""
    from model3_intake import recording_assets

    if session["owner_user_id"] != owner or session["consent_status"] != "acknowledged" or session["status"] == "cancelled":
        return None
    snapshot = {"assets": recording_assets(conn, session)}
    ref = {"source_id": source["source_id"], "issuer": source["issuer"], "fingerprint": source["issued_pdf_sha256"]}
    signed = _bound_signed(conn, owner, snapshot, ref, include_pdf=True)
    return _signed_presentation(conn, owner, source["source_id"], signed) if signed else None


def pdf_headers(filename, preview=False):
    return {"Content-Disposition": f'{"inline" if preview else "attachment"}; filename="{filename}"',
            "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}
