# workers/schedule_worker.py
from __future__ import annotations

import json
import os
import sys
import traceback
from pathlib import Path
from datetime import datetime, timezone
from typing import Any, Dict

ROOT = Path(__file__).resolve().parents[1]  # .../ortoolsMicroservice
sys.path.insert(0, str(ROOT))

from schemas.schedule import ScheduleRequest
from services.schedule import generate_schedule_service

JOBS_DIR = Path(os.getenv("SCHEDULE_JOBS_DIR", "./_schedule_jobs")).resolve()


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _atomic_write_json(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _pydantic_validate(cls, payload: Dict[str, Any]):
    # Compat Pydantic v1/v2
    if hasattr(cls, "model_validate"):
        return cls.model_validate(payload)
    return cls.parse_obj(payload)


def _to_jsonable(obj: Any) -> Any:
    # Convierte BaseModels/list/dict a tipos serializables en JSON
    if hasattr(obj, "model_dump"):
        return obj.model_dump()
    if hasattr(obj, "dict"):
        return obj.dict()
    if isinstance(obj, dict):
        return {k: _to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_to_jsonable(x) for x in obj]
    return obj


def main(job_id: str) -> int:
    job_dir = JOBS_DIR / job_id
    request_path = job_dir / "request.json"
    status_path = job_dir / "status.json"
    result_path = job_dir / "result.json"

    if not request_path.exists():
        _atomic_write_json(status_path, {"status": "error", "message": "request.json no existe", "failed_at": _utc_now_iso()})
        return 2

    try:
        raw = json.loads(request_path.read_text(encoding="utf-8"))
        payload = raw.get("payload", {})
        req = _pydantic_validate(ScheduleRequest, payload)

        _atomic_write_json(status_path, {"status": "processing", "started_at": _utc_now_iso()})

        # === Trabajo pesado OR-Tools ===
        result = generate_schedule_service(req)

        # OJO: result puede traer ScheduleEntry (BaseModel). Lo convertimos.
        result_jsonable = _to_jsonable(result)

        _atomic_write_json(result_path, result_jsonable)
        _atomic_write_json(status_path, {"status": "done", "finished_at": _utc_now_iso()})
        return 0

    except Exception as e:
        tb = traceback.format_exc(limit=50)
        _atomic_write_json(
            status_path,
            {"status": "error", "message": str(e), "traceback": tb, "failed_at": _utc_now_iso()},
        )
        return 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: schedule_worker.py <job_id>")
        sys.exit(2)
    sys.exit(main(sys.argv[1]))
