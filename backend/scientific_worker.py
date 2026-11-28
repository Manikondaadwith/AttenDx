"""Bridge the durable report queue to the isolated scientific environment."""
import json
import logging
import os
from pathlib import Path
import signal
import shutil
from uuid import uuid4
import subprocess
from tempfile import TemporaryDirectory
import time

from model3_intake import UPLOAD_ROOT, scientific_python
from scientific_capacity import available_mib, low_memory, process_peak_mib, start_blocker

log = logging.getLogger("uvicorn.error.attendx.science")
PHASES = {"validating", "processing_behavior", "preprocessing_eeg", "preprocessing_mri",
          "feature_validation", "fusion", "report_generation"}


class ScientificFailure(Exception):
    """Participant-safe failure for a job that can be retried."""


class ScientificInterrupted(Exception):
    """The worker stopped or lost its lease."""


def run_scientific(snapshot, heartbeat, stopped):
    if blocker := start_blocker():
        log.warning("Analysis %s: %s", snapshot["session_id"], blocker)
        raise ScientificFailure(blocker)
    timeout = float(os.getenv("ATTENDX_SCIENCE_TIMEOUT_SECONDS", "7200"))
    threads = os.getenv("ATTENDX_SCIENCE_THREADS", "1")
    env_keys = ("PATH", "HOME", "USERPROFILE", "TMPDIR", "LANG", "LC_ALL", "LD_LIBRARY_PATH",
                "CUDA_VISIBLE_DEVICES", "CUDA_HOME", "XDG_CACHE_HOME", "MNE_DONTWRITE_HOME", "ATTENDX_MRI_DEVICE")
    env = {key: os.environ[key] for key in env_keys if key in os.environ}
    env.update(OMP_NUM_THREADS=threads, OPENBLAS_NUM_THREADS=threads, MKL_NUM_THREADS=threads,
               PYTHONNOUSERSITE="1")
    root = Path(os.getenv("ATTENDX_UPLOAD_DIR", UPLOAD_ROOT)).resolve()
    with TemporaryDirectory(prefix="attendx-amfn-") as tmp:
        work = Path(tmp)
        (work / "inputs.json").write_text(json.dumps(snapshot, allow_nan=False))
        session_id = snapshot["session_id"]
        log.info("%s started Model 3 with EEG V8 and DeepMRIPrep 0.3.0", session_id)
        try:
            process = subprocess.Popen(
                [scientific_python(), "-m", "amfn.pipeline", str(work), str(root), str(os.getpid())],
                cwd=Path(__file__).resolve().parent, env=env, start_new_session=True,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        except OSError as exc:
            log.warning("%s could not start scientific worker (%s)", session_id, type(exc).__name__)
            raise ScientificFailure("The scientific Python environment could not start.") from exc
        phase = "validating"
        offset = 0

        def read_stages():
            nonlocal phase, offset
            events = work / "stages.jsonl"
            if not events.exists():
                return
            with events.open("rb") as stream:
                stream.seek(offset)
                while line := stream.readline():
                    if not line.endswith(b"\n"):
                        break
                    row = json.loads(line)
                    if row["phase"] in PHASES:
                        phase = row["phase"]
                        log.info("%s stage=%s timestamp=%s durations=%s evidence=%s",
                                 session_id, phase, row["timestamp"], row["timings"], row["evidence"])
                    offset = stream.tell()

        deadline = time.monotonic() + timeout
        last_heartbeat, last_phase = 0, None
        pressure_since = None
        minimum_available = available_mib()
        peak_rss = None
        try:
            while True:
                read_stages()
                now = time.monotonic()
                if stopped.is_set():
                    raise ScientificInterrupted()
                if phase != last_phase or now - last_heartbeat >= 10:
                    if not heartbeat(phase):
                        raise ScientificInterrupted()
                    last_heartbeat, last_phase = now, phase
                if (peak := process_peak_mib(process.pid)) is not None:
                    peak_rss = max(peak, peak_rss or 0)
                if process.poll() is not None:
                    read_stages()
                    break
                if (available := available_mib()) is not None:
                    minimum_available = min(minimum_available if minimum_available is not None else available, available)
                if low_memory():
                    pressure_since = now if pressure_since is None else pressure_since
                    if now - pressure_since >= 2:
                        log.warning("Analysis %s stopped at %s with %s MiB available",
                                    session_id, phase, minimum_available)
                        raise ScientificFailure("Preprocessing stopped to protect system memory. Saved inputs can be retried on a worker with more RAM.")
                else:
                    pressure_since = None
                if time.monotonic() >= deadline:
                    raise ScientificFailure("Scientific processing exceeded the configured time limit. Ask the operator to review the runtime.")
                stopped.wait(1)
            if process.returncode:
                if (work / "error.json").is_file():
                    error = json.loads((work / "error.json").read_text())
                    log.warning("%s failed at %s: %s", session_id, phase, error["technical"])
                    raise ScientificFailure(error["message"])
                log.warning("%s scientific worker exited with code %s at %s", session_id, process.returncode, phase)
                raise ScientificFailure("The scientific worker stopped unexpectedly. Ask the operator to check memory and runtime logs.")
            result = json.loads((work / "result.json").read_text())
            if result["session_id"] != session_id or result["inference_status"] != "completed":
                raise ScientificFailure("The scientific worker returned an invalid result.")
            log.info("Analysis %s ended; minimum host headroom %s MiB, worker high-water RSS %s MiB",
                     session_id, minimum_available, peak_rss)
            if (work/"visuals").is_dir():
                folder = "report-" + uuid4().hex
                source = (root/snapshot["assets"]["mri"]["storage_path"]).resolve()
                if source.is_relative_to(root) and source.is_file():
                    try:
                        shutil.copytree(work/"visuals",source.parent/folder)
                        result["_visuals"] = {"asset_id":snapshot["assets"]["mri"]["asset_id"], "folder":folder}
                    except OSError:
                        shutil.rmtree(source.parent/folder,ignore_errors=True)
                        log.warning("Visual artifacts could not be retained for analysis %s", session_id)
            return {**result, "worker_resources": {"min_host_available_mib": minimum_available, "peak_worker_rss_mib": peak_rss}}
        finally:
            if process.poll() is None:
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                    process.wait(timeout=3)
                except ProcessLookupError:
                    process.wait()
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait()
