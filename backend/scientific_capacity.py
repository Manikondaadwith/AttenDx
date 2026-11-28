"""Linux host headroom for private scientific workers."""
import os
from pathlib import Path


def available_mib():
    try:
        with Path("/proc/meminfo").open() as info:
            for line in info:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) // 1024
    except (OSError, ValueError):
        pass
    return None


def start_blocker():
    # Safety reserve for launching an unprofiled raw pipeline, not a measured
    # hardware requirement. Use host-level resource isolation in deployments.
    required = int(os.getenv("ATTENDX_SCIENCE_START_FREE_MIB", "2048"))
    available = available_mib()
    if available is not None and available < required:
        return f"Raw preprocessing is paused for system safety: {available} MiB available, {required} MiB required by this worker’s start policy."


def low_memory():
    available = available_mib()
    reserve = int(os.getenv("ATTENDX_SCIENCE_STOP_FREE_MIB", "320"))
    return available is not None and available < reserve



def process_peak_mib(pid):
    try:
        with Path(f"/proc/{pid}/status").open() as status:
            for line in status:
                if line.startswith("VmHWM:"):
                    return int(line.split()[1]) / 1024
    except (OSError, ValueError):
        pass
    return None
