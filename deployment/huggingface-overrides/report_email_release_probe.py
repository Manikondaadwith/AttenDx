"""Opt-in one-shot Gmail evidence from the real workers, using disposable SQLite only."""
import hashlib
import json
import os
import subprocess
import sys
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from gmail_probe import _arm_recipient, _owner_verified

ARM = "ATTENDX_REPORT_EMAIL_RELEASE_PROBE_ARM"
PROBE_ID = "attendx-report-email-release-v1"
ROOT = Path("/data")
KINDS = {"cognitive", "multimodal"}
OWNER = "SYNTHETICRELEASEOWNER"
TAG = "[SYNTHETIC RELEASE TEST]"
NOTICE = ("No real assessment or participant is involved. These documents contain "
          "synthetic test information only. No scientific inference was run. "
          "Any View Report link shows the normal URL format, but the disposable fixture "
          "does not exist in the production database.")


def allowed(config):
    address = _arm_recipient(config, time.time())
    if (not address or address != os.getenv("GMAIL_FROM_EMAIL", "").strip().lower()
            or os.getenv("ATTENDX_MAIL_TRANSPORT", "").strip().lower() != "gmail_api"
            or os.getenv("ATTENDX_ALLOW_GMAIL_REPORT_ATTACHMENTS", "").strip().lower() != "true"
            or os.getenv("ATTENDX_PUBLIC_APP_URL", "").strip().rstrip("/") != "https://atten-dx.vercel.app"
            or not ROOT.is_mount()):
        return None
    return address


def _durable_claim(kind, evidence):
    if kind not in KINDS:
        raise ValueError("Unexpected probe fixture kind.")
    path = ROOT / f".{PROBE_ID}-{kind}.json"
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as out:
        json.dump(evidence, out)
        out.flush()
        os.fsync(out.fileno())
    directory = os.open(ROOT, os.O_DIRECTORY | os.O_RDONLY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def _seed(conn, kind, address):
    """Extra fictional owner only in the subprocess's private temporary database."""
    from cognitive_mail import enqueue_cognitive_mail
    from mail_delivery import record_pdf_email_authorization
    from report_jobs import FOCUS_VERSION

    participant = "PT-SYNTHETICRELEASE"
    session = "SYNTHETIC-RELEASE-TEST-" + kind
    attempt = f"synthetic-release-test-{kind}-attempt"
    report_id = f"synthetic-release-test-{kind}-report"
    job_id = f"synthetic-release-test-{kind}-job"
    now = int(time.time())
    stamp = datetime.fromtimestamp(now, timezone.utc).isoformat()
    events = [
        dict(task_name="saat", condition=condition, trial_index=i, is_scored=True, trial_valid=True,
             stimulus_position="upper" if i <= targets else "lower")
        for condition, targets in (("sustained_attention", 28), ("inhibitory_control", 12))
        for i in range(1, 41)
    ] + [dict(task_name=task, trial_index=i, is_scored=True, trial_valid=True)
         for task, count in (("flanker", 20), ("card_sort", 16)) for i in range(1, count + 1)]
    consent = dict(consent_version="attendx-focus-self-v2", cognitive_age=18,
                   age_group="adult", adult_acknowledged=True, auto_report_email=True)
    with conn:
        conn.execute("INSERT INTO users(email,name,participant_id,password_hash,created_at,user_id,email_verified) VALUES (?,?,?,?,?,?,1)",
                     (address, TAG, participant, "DISABLED-ISOLATED-FIXTURE", now, OWNER))
        conn.execute("INSERT INTO participants(participant_id,owner_user_id,created_at) VALUES (?,?,?)",
                     (participant, OWNER, now))
        record_pdf_email_authorization(conn, consent, owner=OWNER, session_id=session, requested=True, first_party=True)
        conn.execute("""INSERT INTO assessment_sessions(session_id,participant_id,owner_user_id,
            session_date,status,created_at,updated_at,consent_status,consent_data_json,analysis_type)
            VALUES(?,?,?,?,'completed',?,?,'acknowledged',?,?)""",
            (session, participant, OWNER, stamp, now, now, json.dumps(consent), kind))
        conn.execute("""INSERT INTO behavioral_sessions(session_id,participant_id,task_version,status,started_at,
            completed_at,payload_json,created_at,updated_at,owner_user_id,assessment_session_id)
            VALUES(?,?,?,'completed',?,?,?,?,?,?,?)""",
            (attempt, participant, FOCUS_VERSION, stamp, stamp, json.dumps({"events": events}), now, now, OWNER, session))
        if kind == "cognitive":
            if not enqueue_cognitive_mail(conn, session, attempt, OWNER, json.dumps(consent)):
                raise RuntimeError("Synthetic standalone delivery could not be queued.")
            job_id = conn.execute("SELECT job_id FROM report_jobs").fetchone()[0]
        else:
            source = "browser-proxy-" + attempt
            reference = {"kind":"browser_attempt","source_id":source,"attempt_id":attempt,
                         "owner_user_id":OWNER,"session_id":session,"origin_id":session,
                         "participant_id":participant,"origin_participant_id":participant}
            snapshot = {"session_id":session,"participant_id":participant,"behavior_source_id":source,
                        "cognitive_pdf_reference":reference,
                        "assets":{k:{"sha256":hashlib.sha256(k.encode()).hexdigest()} for k in ("eeg","mri")}}
            result = {"report_type":"amfn_model3","participant_name":TAG,"session_id":session,
                      "limitations":[NOTICE],"simulated":True}
            conn.execute("""INSERT INTO multimodal_intake(session_id,subject,age,sex_male,use,email_delivery)
                            VALUES(?,'self',18,0,'new','pdf_attachment')""", (session,))
            conn.execute("""INSERT INTO analysis_runs(run_id,owner_user_id,participant_id,session_id,status,started_at)
                            VALUES(?,?,?,?,'completed',?)""", (job_id, OWNER, participant, session, stamp))
            conn.execute("""INSERT INTO classification_reports(report_id,run_id,owner_user_id,participant_id,
                            session_id,model_version,created_at,report_json) VALUES (?,?,?,?,?,?,?,?)""",
                         (report_id, job_id, OWNER, participant, session, "synthetic-fixture-no-model", stamp, json.dumps(result)))
            conn.execute("""INSERT INTO report_jobs(job_id,session_id,owner_user_id,fingerprint,inputs_json,created_at,
                            kind,phase,status,report_id,email_delivery) VALUES (?,?,?,?,? ,?,'multimodal','completed','completed',?,'pdf_attachment')""",
                         (job_id, session, OWNER, "synthetic-completion", json.dumps(snapshot), stamp, report_id))
    return job_id, session, attempt, report_id


def _process_fixture(kind, address, sender):
    """Run one real delivery branch, verifying exact renderer bytes before send."""
    from auth import db
    from cognitive_mail import deliver_cognitive_next
    from mail_delivery import COGNITIVE_FILENAME, MULTIMODAL_FILENAME
    from pdf_delivery import associated_cognitive_document, saved_cognitive_pdf, saved_report_pdf
    from report_jobs import deliver_next, render_pdf

    with closing(db()) as conn:
        job, session, attempt, report = _seed(conn, kind, address)
        expected = ({COGNITIVE_FILENAME: saved_cognitive_pdf(conn, session, OWNER, attempt_id=attempt)}
                    if kind == "cognitive" else
                    {MULTIMODAL_FILENAME: saved_report_pdf(conn, report, OWNER, render_pdf),
                     COGNITIVE_FILENAME: associated_cognitive_document(conn, report, OWNER, prepare=True)[1]})
        if not all(isinstance(pdf, bytes) and pdf.startswith(b"%PDF-") for pdf in expected.values()):
            raise RuntimeError("Synthetic canonical documents are missing.")
    evidence = {}

    def prepare(message):
        parts = list(message.iter_attachments())
        if len(parts) != len(expected) or any(p.get_content_type() != "application/pdf" for p in parts):
            raise RuntimeError("Wrong PDF MIME structure.")
        if {p.get_filename(): p.get_payload(decode=True) for p in parts} != expected or str(message["To"]) != address:
            raise RuntimeError("Synthetic mail does not match the authorized fixture.")
        html = message.get_body(("html",))
        plain = message.get_body(("plain",))
        if not html or not plain or html.get_content().count('href=') != (kind == "multimodal"):
            raise RuntimeError("Unexpected synthetic report link structure.")
        # Preserve the real MIME attachments and worker-selected link. Make the
        # test nature explicit even when Gmail only displays the plain part.
        message.replace_header("Subject", f"{TAG} AttenDx {kind} email")
        plain.set_content(f"{TAG}\n{NOTICE}\n\n" + plain.get_content())
        body = html.get_content()
        html.set_content(f"<p><strong>{TAG}</strong> {NOTICE}</p>" + body, subtype="html")
        evidence.update(message_id=str(message["Message-ID"]),
                        attachment_sha256={name: hashlib.sha256(pdf).hexdigest() for name, pdf in expected.items()})
        sender(message, evidence)

    worker = deliver_cognitive_next if kind == "cognitive" else deliver_next
    if not worker(sender=prepare):
        raise RuntimeError("Synthetic queue was not processed.")
    with closing(db()) as conn:
        status = conn.execute("SELECT email_status,email_delivery,email_attempts FROM report_jobs WHERE job_id=?", (job,)).fetchone()
    return {"kind":kind,"status":status[0],"mode":status[1],"attempts":status[2],**evidence}


def _child(kind):
    # Child gets an exclusively created SQLite path and no Turso/gateway
    # credentials. Never import app (which starts real workers).
    from auth import DB_PATH
    from gmail_transport import send_gmail

    config = sys.stdin.read(513)
    if len(config) > 512 or kind not in KINDS or not allowed(config):
        return
    root = Path(os.environ["ATTENDX_REPORT_PROBE_TEMP"]).resolve()
    if root.parent != Path("/tmp") or not root.name.startswith("attendx-mail-proof-") or DB_PATH != root / "fixture.sqlite":
        return
    address = allowed(config)

    def send_once(message, evidence):
        if allowed(config) != address:
            raise RuntimeError("Synthetic send authorization expired.")
        _durable_claim(kind, {"state":"claimed", "attempted_at":int(time.time()), **evidence})
        if allowed(config) != address:
            raise RuntimeError("Synthetic send authorization expired.")
        send_gmail(message)

    result = _process_fixture(kind, address, send_once)
    print("ATTENDX_REPORT_EMAIL_RELEASE_PROBE", json.dumps(result), flush=True)


def _run(config):
    try:
        address = allowed(config)
        if not address or not _owner_verified(address):
            return
        for kind in sorted(KINDS):
            if allowed(config) != address or (ROOT / f".{PROBE_ID}-{kind}.json").exists():
                continue
            # Do not pass unrelated deployment or signing secrets/Turso token.
            env = {k:os.environ[k] for k in ("PATH","HOME","LANG","TZ","LD_LIBRARY_PATH","GMAIL_CLIENT_ID",
                "GMAIL_CLIENT_SECRET","GMAIL_REFRESH_TOKEN","GMAIL_FROM_EMAIL","ATTENDX_MAIL_TRANSPORT",
                "ATTENDX_ALLOW_GMAIL_REPORT_ATTACHMENTS","ATTENDX_PUBLIC_APP_URL") if k in os.environ}
            with TemporaryDirectory(dir="/tmp", prefix="attendx-mail-proof-") as folder:
                env.update(ATTENDX_AUTH_DB_PATH=f"{folder}/fixture.sqlite", ATTENDX_REPORT_PROBE_TEMP=folder)
                result = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--child", kind],
                                        input=config, text=True, env=env, timeout=90, capture_output=True)
                prefix = "ATTENDX_REPORT_EMAIL_RELEASE_PROBE "
                for line in result.stdout.splitlines():
                    if line.startswith(prefix):
                        print(line, flush=True)
                if result.returncode:
                    print(prefix + json.dumps({"kind":kind,"status":"probe_runtime_error"}), flush=True)
    except Exception as exc:
        print("ATTENDX_REPORT_EMAIL_RELEASE_PROBE",
              json.dumps({"status":"probe_stopped","error_type":type(exc).__name__}), flush=True)


def start_armed_report_email_release_probe():
    config = os.getenv(ARM)
    if config:
        Thread(target=_run, args=(config,), name="attendx-report-email-release-probe", daemon=True).start()


if __name__ == "__main__" and len(sys.argv) == 3 and sys.argv[1] == "--child":
    _child(sys.argv[2])
