"""Thread-safe background job runner for live Retrieval & RAG evaluations."""

from __future__ import annotations

import json
import logging
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock, Thread
from typing import Any
from uuid import uuid4

from .rag_evaluation import evaluate_rag_pipeline
from .retrieval import evaluate_retrieval

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent
EVAL_DIR = PROJECT_ROOT / "backend" / "evaluation"
RETRIEVAL_CASES_PATH = EVAL_DIR / "retrieval_test_cases.json"
RAG_CASES_PATH = EVAL_DIR / "rag_test_cases.json"
RETRIEVAL_REPORT_PATH = EVAL_DIR / "retrieval_report.json"
RAG_REPORT_PATH = EVAL_DIR / "rag_evaluation_report.json"

_LOCK = Lock()
_JOBS: dict[str, dict[str, Any]] = {}
_ACTIVE_JOB_ID: str | None = None


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_job_status(job_id: str) -> dict[str, Any] | None:
    with _LOCK:
        job = _JOBS.get(job_id)
        return dict(job) if job is not None else None


def get_latest_job() -> dict[str, Any] | None:
    with _LOCK:
        if _ACTIVE_JOB_ID and _ACTIVE_JOB_ID in _JOBS:
            return dict(_JOBS[_ACTIVE_JOB_ID])
        if not _JOBS:
            return None
        latest_key = list(_JOBS.keys())[-1]
        return dict(_JOBS[latest_key])


def _run_evaluation_worker(job_id: str, top_k: int) -> None:
    global _ACTIVE_JOB_ID
    try:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            tmp_ret_report = tmp_path / "retrieval_report.json"
            tmp_rag_report = tmp_path / "rag_evaluation_report.json"

            # Step 1: Retrieval evaluation
            ret_cases = json.loads(RETRIEVAL_CASES_PATH.read_text(encoding="utf-8"))
            evaluate_retrieval(
                test_cases=ret_cases,
                report_path=tmp_ret_report,
                top_k=min(top_k, 5),
            )

            # Step 2: Live RAG evaluation
            rag_cases = json.loads(RAG_CASES_PATH.read_text(encoding="utf-8"))
            rag_report = evaluate_rag_pipeline(
                test_cases=rag_cases,
                report_path=tmp_rag_report,
                top_k=top_k,
            )

            # Atomically replace reports only when execution succeeded cleanly.
            EVAL_DIR.mkdir(parents=True, exist_ok=True)
            if tmp_ret_report.exists():
                shutil.copyfile(tmp_ret_report, RETRIEVAL_REPORT_PATH)
            if tmp_rag_report.exists():
                shutil.copyfile(tmp_rag_report, RAG_REPORT_PATH)

            with _LOCK:
                _JOBS[job_id]["status"] = "completed"
                _JOBS[job_id]["finished_at_utc"] = _utcnow_iso()
                _JOBS[job_id]["llm_failures"] = rag_report.get("llm_related_failures", 0)
                _JOBS[job_id]["retrieval_failures"] = rag_report.get("retrieval_related_failures", 0)
                _JOBS[job_id]["error"] = None
                _ACTIVE_JOB_ID = None
    except Exception as exc:
        logger.exception("Evaluation job %s failed: %s", job_id, exc)
        with _LOCK:
            _JOBS[job_id]["status"] = "failed"
            _JOBS[job_id]["finished_at_utc"] = _utcnow_iso()
            _JOBS[job_id]["error"] = "Evaluation failed. Previous reports were preserved."
            _ACTIVE_JOB_ID = None


def start_evaluation_job(top_k: int = 8) -> dict[str, Any]:
    """Start a background evaluation job unless one is already running."""
    global _ACTIVE_JOB_ID
    with _LOCK:
        if _ACTIVE_JOB_ID is not None:
            raise RuntimeError(f"Evaluation job '{_ACTIVE_JOB_ID}' is already running.")
        job_id = f"eval_{uuid4().hex[:10]}"
        job = {
            "job_id": job_id,
            "status": "running",
            "top_k": top_k,
            "started_at_utc": _utcnow_iso(),
            "finished_at_utc": None,
            "error": None,
        }
        _JOBS[job_id] = job
        _ACTIVE_JOB_ID = job_id

    worker = Thread(target=_run_evaluation_worker, args=(job_id, top_k), daemon=True)
    worker.start()
    return dict(job)
