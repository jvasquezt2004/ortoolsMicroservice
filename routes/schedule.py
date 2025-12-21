# routes/schedule.py
from __future__ import annotations

import json
import os
import sys
import uuid
import subprocess
from pathlib import Path
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException
from schemas.schedule import ScheduleRequest

router = APIRouter()

# Carpeta persistente para jobs (cámbiala si lo prefieres)
JOBS_DIR = Path(os.getenv("SCHEDULE_JOBS_DIR", "./_schedule_jobs")).resolve()


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _atomic_write_json(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _pydantic_dump(model: Any) -> Dict[str, Any]:
    # Compat Pydantic v1/v2
    if hasattr(model, "model_dump"):
        return model.model_dump()
    return model.dict()


def _job_paths(job_id: str) -> Dict[str, Path]:
    job_dir = JOBS_DIR / job_id
    return {
        "dir": job_dir,
        "request": job_dir / "request.json",
        "status": job_dir / "status.json",
        "result": job_dir / "result.json",
        "log": job_dir / "run.log",
        "pid": job_dir / "pid.txt",
    }


@router.post("/generate/start")
def start_schedule_generation(request: ScheduleRequest):
    job_id = str(uuid.uuid4())
    p = _job_paths(job_id)

    # 1) Persist request
    _atomic_write_json(p["request"], {"job_id": job_id, "payload": _pydantic_dump(request)})

    # 2) Initial status
    _atomic_write_json(p["status"], {"status": "queued", "created_at": _utc_now_iso()})

    # 3) Spawn detached worker process
    # Ejecuta: python workers/schedule_worker.py <job_id>
    worker_script = (Path(__file__).resolve().parent.parent / "workers" / "schedule_worker.py").resolve()
    if not worker_script.exists():
        raise HTTPException(status_code=500, detail=f"No existe worker: {worker_script}")

    p["dir"].mkdir(parents=True, exist_ok=True)
    log_f = open(p["log"], "ab", buffering=0)

    try:
        proc = subprocess.Popen(
            [sys.executable, "-u", str(worker_script), job_id],
            cwd=str(Path(__file__).resolve().parent.parent),
            stdout=log_f,
            stderr=log_f,
            start_new_session=True,
        )

    except Exception as e:
        _atomic_write_json(p["status"], {"status": "error", "message": str(e), "failed_at": _utc_now_iso()})
        raise HTTPException(status_code=500, detail=f"No se pudo iniciar worker: {e}")

    # Guardar PID (opcional, útil para cancelación)
    p["pid"].write_text(str(proc.pid), encoding="utf-8")

    return {
        "job_id": job_id,
        "message": "Cálculo iniciado en proceso separado",
    }


@router.get("/generate/status/{job_id}")
def check_schedule_status(job_id: str, include_result: bool = False, include_log_tail: int = 0):
    p = _job_paths(job_id)
    if not p["dir"].exists():
        return {"status": "not_found", "message": "El trabajo no existe o expiró."}

    if not p["status"].exists():
        return {"status": "unknown", "message": "No hay status.json (posible corrupción o borrado)."}

    status_data = json.loads(p["status"].read_text(encoding="utf-8"))

    resp: Dict[str, Any] = {"job_id": job_id, **status_data}

    if include_result and status_data.get("status") == "done" and p["result"].exists():
        resp["data"] = json.loads(p["result"].read_text(encoding="utf-8"))

    if include_log_tail and p["log"].exists():
        # Devuelve últimas N líneas del log (para UI/debug)
        try:
            lines = p["log"].read_text(encoding="utf-8", errors="replace").splitlines()
            resp["log_tail"] = lines[-int(include_log_tail):]
        except Exception:
            resp["log_tail"] = ["(no se pudo leer el log)"]

    return resp
