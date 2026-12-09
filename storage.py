"""Local run history storage (one JSON file per research run)."""
from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

from config import settings


def save_run(result: dict) -> Path:
    settings.run_dir.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "-", result.get("question", "research").casefold()).strip("-")[:48] or "research"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    run_id = f"{stamp}-{slug}-{uuid.uuid4().hex[:6]}"
    path = settings.run_dir / f"{run_id}.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)
    return path


def list_runs(limit: int = 30) -> list[dict]:
    settings.run_dir.mkdir(parents=True, exist_ok=True)
    output = []
    for path in sorted(settings.run_dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:limit]:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            output.append({"path": str(path), "question": data.get("question", path.stem),
                           "generated_at": data.get("generated_at", ""),
                           "eligible_notes": data.get("audit", {}).get("eligible_notes", 0),
                           "audit_pass": data.get("validation", {}).get("passes_mechanical_audit", False)})
        except (OSError, json.JSONDecodeError):
            continue
    return output


def load_run(path: str) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))
