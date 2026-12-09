"""Append-only JSON Lines history so trends (battery, SSD wear, thermals) are visible.

Each line: {"ts": iso, "kind": "snapshot"|"stress"|"disk"|"smart", "data": {...}, "source"?: str}
Location: $SEHAT_HOME or ~/.local/share/sehat/history.jsonl
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path


def data_dir() -> Path:
    return Path(os.environ.get("SEHAT_HOME") or Path.home() / ".local" / "share" / "sehat")


def history_file() -> Path:
    return data_dir() / "history.jsonl"


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def append(kind: str, data: dict, source: str | None = None, ts: str | None = None) -> dict:
    entry = {"ts": ts or now_iso(), "kind": kind, "data": data}
    if source:
        entry["source"] = source
    f = history_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    with f.open("a") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def load(kind: str | None = None) -> list[dict]:
    f = history_file()
    if not f.exists():
        return []
    out = []
    for line in f.read_text().splitlines():
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        if kind is None or e.get("kind") == kind:
            out.append(e)
    out.sort(key=lambda e: e.get("ts", ""))
    return out


def latest(kind: str) -> dict | None:
    items = load(kind)
    return items[-1] if items else None


def age_hours(entry: dict | None) -> float | None:
    if not entry:
        return None
    try:
        ts = datetime.fromisoformat(entry["ts"])
    except (KeyError, ValueError):
        return None
    return (datetime.now().astimezone() - ts).total_seconds() / 3600


def compact_snapshot(snap: dict, logs: dict | None = None) -> dict:
    """Key metrics only, so the history file stays small and comparable."""
    s, c, p, b, d, m = (snap.get(k, {}) for k in ("system", "cpu", "power", "battery", "disk", "memory"))
    up = s.get("uptime_s") or 0
    written = d.get("written_since_boot")
    out = {
        "battery_health_pct": b.get("health_pct"),
        "charge_limit": b.get("charge_limit"),
        "disk_used_pct": (d.get("root") or {}).get("pct"),
        "disk_free": (d.get("root") or {}).get("free"),
        "cpu_temp_c": c.get("temp_idle_c", c.get("temp_c")),
        "load1": (s.get("load") or [None])[0],
        "profile": p.get("profile"),
        "graphics": p.get("graphics"),
        "ram_available": m.get("available"),
        "uptime_s": up,
        "written_since_boot": written,
        "write_gb_per_day": round(written / 1e9 / (up / 86400), 1) if written and up > 7200 else None,
    }
    if logs:
        out["wifi_recoveries_7d"] = recent_wifi(logs)
        out["segfaults_7d"] = (logs.get("kernel") or {}).get("segfault")
    return out


def recent_wifi(logs: dict, days: int = 7) -> int:
    per_day = (logs.get("wifi") or {}).get("per_day") or {}
    today = datetime.now().date()
    total = 0
    for day, n in per_day.items():
        try:
            if (today - datetime.fromisoformat(day).date()).days < days:
                total += n
        except ValueError:
            continue
    return total
