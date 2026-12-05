"""Bind a browser report to its immutable, account-owned completed task record."""
import base64
import binascii
import hmac
import hashlib
import json
import re

from fastapi import HTTPException

PREFIX = "browser-proxy-"
RECEIPT = b"%ATTENDX-COGNITIVE-V1 "
MAX_PDF_BYTES = 2 * 1024 * 1024
ATTEMPT = re.compile(r"[A-Za-z0-9_-]{1,65}")


def render_cognitive_pdf(analysis_id, attempt_id, data, completed_at, version, *,
                         participant_id=None, age=None, sex_male=None, generated_at=None):
    from report_jobs import behavioral_report, render_pdf

    experimental = data.get("experimental")
    estimates = experimental.get("illustrative_scale_estimates") if isinstance(experimental, dict) else None
    report = {"report_type": "cognitive", "session_id": analysis_id,
              "behavioral": behavioral_report(data, "completed", version),
              "cognitive_presentation": {"participant_id": participant_id, "age": age, "sex_male": sex_male,
                                          "assessment_date": completed_at, "browser_estimates": estimates}}
    pdf = render_pdf(report, generated_at if generated_at is not None else completed_at, analysis_id)
    trailer = pdf.rfind(b"startxref\n")
    if trailer >= 0 and ATTEMPT.fullmatch(attempt_id):
        pdf = pdf[:trailer] + RECEIPT + attempt_id.encode("ascii") + b"\n" + pdf[trailer:]
    return pdf


def decode_pdf(encoded):
    try:
        pdf = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error):
        raise HTTPException(422, "Choose an unchanged AttenDx cognitive PDF.") from None
    if len(pdf) > MAX_PDF_BYTES:
        raise HTTPException(413, "Choose a cognitive PDF no larger than 2 MB.")
    if not pdf.startswith(b"%PDF-") or not pdf.rstrip().endswith(b"%%EOF"):
        raise HTTPException(422, "Choose a valid cognitive PDF.")
    return pdf


def pdf_attempt(pdf):
    if RECEIPT not in pdf[-256:]:
        return None
    value = pdf[-256:].rsplit(RECEIPT, 1)[1].partition(b"\n")[0].decode("ascii", errors="replace")
    if not ATTEMPT.fullmatch(value):
        raise HTTPException(422, "This report’s verification reference is invalid.")
    return value


def browser_rows(conn, session, details):
    if not details or session["consent_status"] != "acknowledged":
        return []
    # Independent assessments can only be matched for adults taking both assessments
    # themselves. Unrelated people under a research account share no identity binding.
    return conn.execute("""SELECT b.session_id,b.assessment_session_id,b.task_version,b.payload_json,
        b.completed_at,b.cognitive_pdf IS NOT NULL AS has_pdf,s.session_id AS origin_id,
        s.analysis_type AS origin_type,s.participant_id AS origin_participant_id
        FROM behavioral_sessions b JOIN assessment_sessions s
          ON s.session_id=b.assessment_session_id AND s.owner_user_id=b.owner_user_id
          AND s.participant_id=b.participant_id
        LEFT JOIN multimodal_intake origin ON origin.session_id=s.session_id
        WHERE b.owner_user_id=? AND s.consent_status='acknowledged' AND s.status<>'cancelled'
          AND b.status='completed' AND b.completed_at IS NOT NULL
          AND (s.session_id=? OR (?='self' AND ?>=18 AND (
              (origin.subject='self' AND origin.age=? AND origin.sex_male=?) OR
              (s.analysis_type='cognitive' AND
               ( (json_extract(s.consent_data_json,'$.consent_version')='attendx-focus-self-v2' AND
               json_extract(s.consent_data_json,'$.cognitive_age')=?) OR
               (json_extract(s.consent_data_json,'$.consent_version')='attendx-focus-adult-v1' AND
                json_extract(s.consent_data_json,'$.legacy_reuse_attested_age')=?))))))
        ORDER BY b.created_at DESC,b.rowid DESC""",
        (session["owner_user_id"], session["session_id"],
         details["subject"], details["age"], details["age"], details["sex_male"], details["age"], details["age"])).fetchall()


def browser_sources(conn, session, details, assets, granted):
    if set(assets) != {"eeg", "mri"}:
        return []
    from browser_proxy import source_from_row
    from report_jobs import LIVE_FOCUS_VERSIONS

    sources = []
    fresh_available = True
    for row in browser_rows(conn, session, details):
        linked = row["origin_id"] == session["session_id"]
        if not linked and row["task_version"] not in LIVE_FOCUS_VERSIONS:
            continue
        source_id = PREFIX + row["session_id"]
        source = source_from_row(row, details["age"], assets)
        if not source:
            continue
        source.update(issuer=None, source_kind="browser", origin_id=row["origin_id"],
                      source_category="standalone" if row["origin_type"] == "cognitive" else "multimodal_browser",
                      origin_participant_id=row["origin_participant_id"], attempt_id=row["session_id"],
                      task_version=row["task_version"], attempt_payload_sha256=hashlib.sha256(row["payload_json"].encode()).hexdigest(),
                      issued_pdf_sha256=None, pdf_available=True, pdf_status="ready" if row["has_pdf"] else "preparable",
                      selected=source_id in granted, fresh=linked and fresh_available)
        if linked:
            fresh_available = False
        sources.append(source)
    return sources


CONFIRM_PREFIX = "confirm-browser-"


def legacy_candidates(conn, session, details, assets):
    from browser_proxy import source_from_row
    from report_jobs import LIVE_FOCUS_VERSIONS
    from model3_intake import browser_proxies_enabled
    if not browser_proxies_enabled() or not details or details["subject"] != "self" or details["age"] < 18 or session["consent_status"] != "acknowledged" or set(assets) != {"eeg", "mri"}:
        return []
    rows=conn.execute("""SELECT b.session_id,b.assessment_session_id,b.task_version,b.payload_json,b.completed_at,
        s.session_id AS origin_id,s.consent_data_json
        FROM behavioral_sessions b JOIN assessment_sessions s ON s.session_id=b.assessment_session_id
        AND s.owner_user_id=b.owner_user_id AND s.participant_id=b.participant_id
        WHERE b.owner_user_id=? AND s.analysis_type='cognitive' AND s.consent_status='acknowledged'
        AND s.status<>'cancelled' AND b.status='completed' AND b.completed_at IS NOT NULL AND b.cognitive_pdf IS NOT NULL
        AND json_extract(s.consent_data_json,'$.consent_version')='attendx-focus-adult-v1'
        AND json_extract(s.consent_data_json,'$.adult_acknowledged')=1
        AND json_extract(s.consent_data_json,'$.legacy_reuse_attested_age') IS NULL
        ORDER BY b.created_at DESC,b.rowid DESC""",(session['owner_user_id'],)).fetchall()
    return [row for row in rows if row['task_version'] in LIVE_FOCUS_VERSIONS and source_from_row(row,details['age'],assets)]


def attest_legacy(conn, session, details, assets, attempt):
    if not ATTEMPT.fullmatch(attempt):raise HTTPException(422,"Invalid assessment reference.")
    row=next((r for r in legacy_candidates(conn,session,details,assets) if r['session_id']==attempt),None)
    if not row:raise HTTPException(409,"This assessment is not eligible for age confirmation.")
    consent=json.loads(row['consent_data_json'])
    from datetime import datetime, timezone
    consent.update(legacy_reuse_attested_age=details['age'],legacy_reuse_attested_at=datetime.now(timezone.utc).isoformat(),legacy_reuse_target=session['session_id'])
    conn.execute("UPDATE assessment_sessions SET consent_data_json=? WHERE session_id=? AND owner_user_id=?",(json.dumps(consent),row['origin_id'],session['owner_user_id']))
    return PREFIX+attempt


def stored_browser_pdf(conn, owner, attempt):
    row = conn.execute("""SELECT b.cognitive_pdf FROM behavioral_sessions b JOIN assessment_sessions s
        ON s.session_id=b.assessment_session_id AND s.owner_user_id=b.owner_user_id
        AND s.participant_id=b.participant_id
        WHERE b.session_id=? AND b.owner_user_id=? AND b.status='completed'
          AND s.consent_status='acknowledged' AND s.status<>'cancelled'""", (attempt, owner)).fetchone()
    return row["cognitive_pdf"] if row else None


def verify_browser_pdf(conn, session, sources, pdf):
    attempt = pdf_attempt(pdf)
    legacy_without_receipt = attempt is None
    if legacy_without_receipt:
        legacy = conn.execute("""SELECT session_id FROM behavioral_sessions
            WHERE owner_user_id=? AND cognitive_pdf=? AND status='completed'""",
            (session["owner_user_id"], pdf)).fetchone()
        if not legacy:
            return None
        attempt = legacy["session_id"]
    source_id = PREFIX + attempt
    source = next((record for record in sources if record["source_id"] == source_id
                   and record.get("source_kind") == "browser"), None)
    if not source:
        return None
    canonical = stored_browser_pdf(conn, session["owner_user_id"], attempt) if source else None
    from pdf_delivery import cognitive_presentations
    if not any(hmac.compare_digest(issued, pdf) for issued in
               ((canonical,) if canonical else ()) + cognitive_presentations(conn, session["owner_user_id"], attempt)):
        raise HTTPException(422, "This PDF was changed or cannot be matched to these recordings and your account.")
    return source


def grant_browser_source(conn, session, assets, source):
    # The grants table carries only the selection. The immutable task record supplies
    # all scientific inputs again when the job snapshot is created.
    conn.execute("""INSERT INTO amfn_behavior_sources
        (source_id,owner_user_id,assessment_date,record_json,evidence_json)
        VALUES (?,?,?,'{}',?) ON CONFLICT(source_id) DO NOTHING""",
        (source["source_id"], session["owner_user_id"], source["assessment_date"], source["evidence_json"]))
    conn.execute("""INSERT INTO amfn_behavior_grants
        (session_id,source_id,eeg_asset_id,mri_asset_id,site_acquisition,association_json)
        VALUES (?,?,?,?,?,'{}') ON CONFLICT(session_id,source_id) DO UPDATE SET
        eeg_asset_id=excluded.eeg_asset_id,mri_asset_id=excluded.mri_asset_id,site_acquisition=excluded.site_acquisition""",
        (session["session_id"], source["source_id"], assets["eeg"]["asset_id"],
         assets["mri"]["asset_id"], source["site_acquisition"]))
