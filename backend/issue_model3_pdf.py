"""Internal offline issuer for independently verified research data."""
import argparse
import json
import os
import time
from datetime import date
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from compatible_pdf import encode, sign_pdf
from register_model3_behavior import validate_record
from original_behavior_csv import load_original_behavior
from report_pdf import render_pdf


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("private_key", type=Path)
    parser.add_argument("--generate-key", action="store_true")
    parser.add_argument("--claims", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--saat-csv", type=Path)
    parser.add_argument("--nih-csv", type=Path)
    parser.add_argument("--participant")
    args = parser.parse_args()
    if args.generate_key:
        key = Ed25519PrivateKey.generate()
        descriptor = os.open(args.private_key, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
        print(encode(key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode())
        return
    if not args.claims or not args.output:
        parser.error("Issuing requires --claims and --output.")
    key = serialization.load_pem_private_key(args.private_key.read_bytes(), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        parser.error("The issuer key must be Ed25519.")
    claims = json.loads(args.claims.read_text())
    if any((args.saat_csv, args.nih_csv, args.participant)):
        if not all((args.saat_csv, args.nih_csv, args.participant)):
            parser.error("Supply both original exports and the matching original participant reference.")
        with args.saat_csv.open("rb") as saat, args.nih_csv.open("rb") as nih:
            behavior, saat_hash, nih_hash = load_original_behavior(saat, nih, args.participant, claims["age"])
        claims.update(behavior=behavior, nih_score_kind="hbn_release_nih7_age_adjusted", saat_reference="HBN ACE_SAAT SHA-256 " + saat_hash,
                      nih_reference="HBN NIH exports SHA-256 " + nih_hash)
    record = validate_record(claims["behavior"])
    if (claims["nih_score_kind"] != "hbn_release_nih7_age_adjusted"
            or claims["visit_verified"] is not True or claims["research_use_authorized"] is not True
            or date.fromisoformat(claims["assessment_date"]) > date.today()
            or claims["expires_at"] <= int(time.time())):
        parser.error("The issuer needs verified visit association, authorization and an unexpired report.")
    pdf = render_pdf({"report_type": "verified_behavior_source", "session_id": "Private source report",
                      "NIH7_Flanker": record["NIH7_Flanker"], "NIH7_Card": record["NIH7_Card"]},
                     claims["assessment_date"], claims["issuer"])
    signed = sign_pdf(pdf, claims, key)
    descriptor = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "wb") as stream:
        stream.write(signed)


if __name__ == "__main__":
    main()
