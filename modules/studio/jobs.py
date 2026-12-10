"""Tiny background job runner for the studio (one worker: renders and downloads are CPU/disk heavy)."""

import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor

_POOL = ThreadPoolExecutor(max_workers=1, thread_name_prefix="studio-job")
JOBS: dict[str, dict] = {}


def submit(label: str, fn, *args, **kw) -> str:
    """fn(update, *args, **kw); update(pct, step, **extra) reports progress. Returns the job id."""
    jid = uuid.uuid4().hex[:10]
    job = {"id": jid, "label": label, "state": "queued", "pct": 0, "step": "queued", "result": None, "error": None,
           "started": time.time()}
    JOBS[jid] = job

    def update(pct=None, step=None, **extra):
        if pct is not None:
            job["pct"] = int(pct)
        if step:
            job["step"] = step
        job.update(extra)

    def run():
        job["state"] = "running"
        try:
            job["result"] = fn(update, *args, **kw)
            job["state"], job["pct"], job["step"] = "done", 100, "done"
        except Exception as e:                      # shown in the page
            job["state"], job["error"] = "error", f"{type(e).__name__}: {e}"
            job["trace"] = traceback.format_exc()[-1500:]
    _POOL.submit(run)
    for old in sorted(JOBS.values(), key=lambda j: j["started"])[:-60]:     # keep the last 60
        JOBS.pop(old["id"], None)
    return jid
