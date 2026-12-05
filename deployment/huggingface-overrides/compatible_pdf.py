"""Verify issuer-signed Model 3 reports without trusting arbitrary PDF text."""
import base64
import hashlib
import json
import math
import os
import re
import time
from uuid import uuid4

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from fastapi import HTTPException

from model3_intake import SITE_CODES, recording_assets

MARKER = b"%ATTENDX-MODEL3-V1 "
B64 = re.compile(rb"[A-Za-z0-9_-]+")


def encode(value):
    return base64.urlsafe_b64encode(value).rstrip(b"=")


def decode(value):
    if not B64.fullmatch(value):
        raise ValueError("Invalid encoding")
    return base64.urlsafe_b64decode(value + b"=" * (-len(value) % 4))


def bundle_binding(assets):
    if set(assets) != {"eeg", "mri"}:
        return None
    return {key: {"sha256": assets[key]["sha256"], "sidecars": sorted(assets[key]["sidecars"].values())}
            for key in ("eeg", "mri")}


def sign_pdf(pdf, claims, key):
    index = pdf.rfind(b"startxref\n")
    if index < 0 or not pdf.endswith(b"%%EOF\n"):
        raise ValueError("Expected a complete PDF with a standard trailer")
    payload = json.dumps({**claims, "schema_version": 1, "pdf_sha256": hashlib.sha256(pdf).hexdigest()},
                         sort_keys=True, allow_nan=False, separators=(",", ":")).encode()
    if len(payload) > 32 * 1024:
        raise ValueError("Report payload exceeds the supported size")
    proof = encode(payload) + b"." + encode(key.sign(payload))
    return pdf[:index] + MARKER + proof + b"\n" + pdf[index:]


def read_claims(pdf, *, retained=False):
    index = pdf.rfind(MARKER)
    if index < 0:
        return None
    end = pdf.find(b"\n", index)
    if end < 0 or end - index > 48 * 1024 or not pdf[end + 1:].startswith(b"startxref\n"):
        raise HTTPException(422, "This signed report could not be verified.")
    try:
        binary, signature = (decode(item) for item in pdf[index + len(MARKER):end].split(b"."))
        claims = json.loads(binary)
        issuers = json.loads(os.getenv("ATTENDX_MODEL3_ISSUER_KEYS", "{}"))
        key = Ed25519PublicKey.from_public_bytes(decode(issuers[claims["issuer"]].encode()))
        key.verify(signature, binary)
        original = pdf[:index] + pdf[end + 1:]
        if (claims["schema_version"] != 1 or claims["pdf_sha256"] != hashlib.sha256(original).hexdigest()
                or type(claims["expires_at"]) is not int or (not retained and claims["expires_at"] <= int(time.time()))):
            raise ValueError("Invalid report binding")
    except (ValueError, InvalidSignature, TypeError, AttributeError, KeyError):
        raise HTTPException(422, "This report has an untrusted issuer, expired authorization, or failed integrity checks.") from None
    return claims


HISTORICAL_ISSUER = "hbn-research-demo-v1"
HISTORICAL_MODE = "historical_hbn_participant_v1"


def source_date(claims):
    """Return a stored ISO date, or empty string for explicitly undated HBN records."""
    from datetime import date
    if claims.get("research_use_authorized") is not True:
        raise ValueError("Research authorization required")
    if claims.get("source_mode") == HISTORICAL_MODE:
        if (claims.get("issuer") != HISTORICAL_ISSUER
                or claims.get("same_participant_verified") is not True
                or claims.get("visit_verified") is not False
                or "assessment_date" not in claims or claims["assessment_date"] is not None
                or claims.get("nih_score_kind") != "hbn_release_nih7_age_adjusted"):
            raise ValueError("Invalid historical source provenance")
        return ""
    if claims.get("source_mode") is not None or claims.get("visit_verified") is not True:
        raise ValueError("Verified visit required")
    day = date.fromisoformat(claims["assessment_date"])
    if day > date.today():
        raise ValueError("Future assessment date")
    return day.isoformat()


def source_age_matches(claims, source_age, entered_age):
    """Ordinary reports require exact age; historical signed records may use completed years."""
    if (type(source_age) not in (int, float) or type(entered_age) not in (int, float)
            or not math.isfinite(source_age) or not math.isfinite(entered_age)
            or not 0 < source_age <= 120 or not 0 <= entered_age <= 120):
        return False
    if source_age == entered_age:
        return True
    return (claims.get("source_mode") == HISTORICAL_MODE
            and claims.get("issuer") == HISTORICAL_ISSUER
            and entered_age == math.floor(source_age))


def prior_source_participant_matches(conn, session, source_id, *, historical_signature_matches=False):
    """Distinguish a workspace alias from identity attested by an exact trusted source."""
    prior = conn.execute("""SELECT s.participant_id,s.consent_status,s.status,m.subject,m.age
        FROM amfn_behavior_grants g JOIN assessment_sessions s ON s.session_id=g.session_id
        LEFT JOIN multimodal_intake m ON m.session_id=s.session_id
        WHERE g.source_id=? AND s.owner_user_id=? AND s.session_id<>? ORDER BY g.rowid""",
        (source_id, session["owner_user_id"], session["session_id"])).fetchall()
    if not prior:
        return True
    # A draft's Abandon action changes only its lifecycle status. A consent
    # change is separate and cannot be treated as ordinary draft cancellation.
    origin = prior[0]
    if origin["consent_status"] != "acknowledged":
        return False
    target = conn.execute("SELECT subject,age FROM multimodal_intake WHERE session_id=?",
                          (session["session_id"],)).fetchone()
    if historical_signature_matches:
        # This exception is only set after verifying the historical issuer's
        # same-participant attestation AND matching the exact issued PDF, owner,
        # complete recording bundle, demographics, and acquisition. Do not apply
        # it to a change in consent or the declared self/other relationship.
        if (not target or session["consent_status"] != "acknowledged"
                or session["status"] == "cancelled"
                or any(row["consent_status"] != "acknowledged" for row in prior)):
            return False
        if all(row["subject"] == target["subject"] for row in prior):
            return True
    if origin["status"] == "cancelled":
        return False
    others = [row for row in prior if row["consent_status"] == "acknowledged" and row["status"] != "cancelled"
              and row["participant_id"] != session["participant_id"]]
    if not others:
        return True
    return bool(target and target["subject"] == "self" and target["age"] >= 18
                and all(row["subject"] == "self" and row["age"] == target["age"] for row in others))


def verified_historical_identity(claims):
    """Call only after signature, authorization, and contextual binding checks."""
    return (claims.get("issuer") == HISTORICAL_ISSUER
            and claims.get("source_mode") == HISTORICAL_MODE
            and claims.get("same_participant_verified") is True)


def verified_behavior(claims):
    """Normalize the signed data using exactly the frozen source adapter."""
    from register_model3_behavior import validate_record

    provenance = {"kind": "original_hbn_nih7"}
    if claims.get("source_mode") == HISTORICAL_MODE:
        provenance.update(source_mode=HISTORICAL_MODE, visit_verified=False, assessment_date=None)
    raw = claims["behavior"]
    if claims["nih_score_kind"] == "hbn_r11_original_computed_scores":
        from research_behavior import convert_verified_computed_source
        raw, provenance = convert_verified_computed_source(claims)
    elif claims["nih_score_kind"] != "hbn_release_nih7_age_adjusted":
        raise ValueError("Unsupported signed cognitive score type")
    return {**validate_record(raw), "score_provenance": provenance}


def attach_signed_pdf(conn, session, owner, pdf):
    from multimodal import intake
    from pdf_delivery import signed_presentation_original

    claims = read_claims(pdf)
    if claims is None:
        original = signed_presentation_original(conn, owner, pdf)
        if original is None:
            return None
        # Exact owner-scoped bytes resolve to the retained original; always run
        # the entire signed import path again (including expiry and consent).
        pdf = original
        claims = read_claims(pdf)
        if claims is None:
            raise HTTPException(422, "This cognitive report could not be matched to its verified source.")
    details = intake(conn, session["session_id"])
    assets = recording_assets(conn, session)
    binding = bundle_binding(assets)
    try:
        if (session["owner_user_id"] != owner or session["consent_status"] != "acknowledged"
                or not details or claims["audience"] != os.environ["ATTENDX_MODEL3_AUDIENCE"]
                or claims["owner_user_id"] != owner):
            raise ValueError()
        if (binding is None or claims["recordings"] != binding or type(claims["sex_male"]) is not int
                or claims["sex_male"] != details["sex_male"]):
            raise ValueError()
        assessment_date = source_date(claims)
        behavior = verified_behavior(claims)
        if not source_age_matches(claims, behavior["age"], details["age"]):
            raise ValueError()
        site = claims["mri_site_acquisition"]
        declared_site = assets["mri"].get("declared_site_acquisition")
        if site not in SITE_CODES or declared_site and site != declared_site:
            raise ValueError()
        evidence = {k: claims[k] for k in ("saat_reference", "nih_reference", "association_reference")}
        if any(not isinstance(v, str) or not v.strip() or len(v) > 240 for v in evidence.values()):
            raise ValueError()
    except (KeyError, TypeError, ValueError, OSError):
        raise HTTPException(422, "The signed report does not match this account, recording pair, visit or original Model 3 measurements.") from None

    # The signed TSV age is the frozen recipe input, whose meaning is
    # distinct from the age entered in collection and an age at MRI.
    age_association = {}
    if claims.get("source_mode") == HISTORICAL_MODE:
        age_association = {"entered_age_years": details["age"],
                           "source_age_years": behavior["age"],
                           "age_source": "verified_historical_hbn_pdf",
                           "acquisition_age_verified": False}
    digest = hashlib.sha256(pdf).hexdigest()
    prior = conn.execute("SELECT source_id FROM amfn_behavior_sources WHERE owner_user_id=? AND issued_pdf_sha256=?", (owner, digest)).fetchone()
    source_id = prior["source_id"] if prior else str(uuid4())
    if prior and not prior_source_participant_matches(
            conn, session, source_id, historical_signature_matches=verified_historical_identity(claims)):
        raise HTTPException(422, "This signed source is bound to a different participant.")
    if not prior:
        conn.execute("""INSERT INTO amfn_behavior_sources
            (source_id,owner_user_id,assessment_date,record_json,evidence_json,issued_pdf,issued_pdf_sha256,
             recordings_json,encoded_sex,acquisition,issuer,expires_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (source_id, owner, assessment_date, json.dumps(behavior, allow_nan=False),
             json.dumps({**evidence, "issuer": claims["issuer"], "source_mode": claims.get("source_mode"), "visit_verified": claims["visit_verified"]}), pdf, digest, json.dumps(binding),
             details["sex_male"], site, claims["issuer"], claims["expires_at"]))
    conn.execute("""INSERT INTO amfn_behavior_grants
        (session_id,source_id,eeg_asset_id,mri_asset_id,site_acquisition,association_json)
        VALUES (?,?,?,?,?,?) ON CONFLICT(session_id,source_id) DO UPDATE SET
        eeg_asset_id=excluded.eeg_asset_id,mri_asset_id=excluded.mri_asset_id,site_acquisition=excluded.site_acquisition""",
        (session["session_id"], source_id, assets["eeg"]["asset_id"], assets["mri"]["asset_id"], site, json.dumps(age_association)))
    if age_association:
        # Older versions replaced intake age. Keep their original entered age
        # if the existing grant recorded it.
        row = conn.execute("SELECT association_json FROM amfn_behavior_grants WHERE session_id=? AND source_id=?",
                           (session["session_id"], source_id)).fetchone()
        previous = json.loads(row["association_json"])
        age_association["entered_age_years"] = previous.get("entered_age_years", details["age"])
        conn.execute("UPDATE amfn_behavior_grants SET association_json=? WHERE session_id=? AND source_id=?",
                     (json.dumps(age_association), session["session_id"], source_id))
    return source_id


def reusable_sources(conn, session, assets, details):
    binding = bundle_binding(assets)
    if binding is None or not details or session["consent_status"] != "acknowledged":
        return []
    try:
        allowlist = json.loads(os.getenv("ATTENDX_MODEL3_ISSUER_KEYS", "{}"))
    except ValueError:
        return []
    if not isinstance(allowlist, dict):
        return []
    rows = conn.execute("""SELECT source_id,owner_user_id,assessment_date,record_json,
        evidence_json,pdf_sha256,issued_pdf,issued_pdf_sha256,recordings_json,encoded_sex,acquisition,issuer,expires_at
        FROM amfn_behavior_sources WHERE owner_user_id=?
        AND recordings_json=? AND encoded_sex=? AND expires_at>? ORDER BY assessment_date DESC""",
        (session["owner_user_id"], json.dumps(binding), details["sex_male"], int(time.time())))
    eligible = []
    for row in rows:
        if (row["issuer"] not in allowlist
                or assets["mri"].get("declared_site_acquisition", row["acquisition"]) != row["acquisition"]):
            continue
        try:
            claims = read_claims(row["issued_pdf"])
            if claims:
                source_date(claims)
        except (HTTPException, ValueError, TypeError, KeyError):
            continue
        if (claims and claims.get("audience") == os.getenv("ATTENDX_MODEL3_AUDIENCE")
                and claims.get("owner_user_id") == session["owner_user_id"]
                and claims.get("recordings") == binding and claims.get("sex_male") == details["sex_male"]
                and claims.get("issuer") == row["issuer"]
                and claims.get("mri_site_acquisition") == row["acquisition"]
                and row["acquisition"] in SITE_CODES
                and hashlib.sha256(row["issued_pdf"]).hexdigest() == row["issued_pdf_sha256"]
                and source_age_matches(claims, json.loads(row["record_json"])["age"], details["age"])
                and (claims.get("nih_score_kind") != "hbn_r11_original_computed_scores" or os.getenv("ATTENDX_EXPERIMENTAL_SCORE_ADAPTER")=="1")
                and prior_source_participant_matches(
                    conn, session, row["source_id"], historical_signature_matches=verified_historical_identity(claims))):
            eligible.append(row)
    return eligible
