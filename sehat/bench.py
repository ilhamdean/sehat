"""Benchmarks: an all-core CPU load test and a quick fio disk test.

Both take an `on_sample`/`on_result` callback and a `cancelled()` check so the TUI can
show progress and stop them. Load processes run in their own process group and are
always killed in `finally`, so nothing keeps running after a cancel or crash.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import time
from pathlib import Path
from typing import Callable

from .collect import sensors, watts
from .util import ENV, has

Never = lambda: False  # noqa: E731


# ------------------------------------------------------------------ CPU


def _start_load(threads: int) -> subprocess.Popen:
    """All-core load. openssl's AES-GCM loop is a steady, realistic heater."""
    if has("openssl"):
        cmd = ["openssl", "speed", "-multi", str(threads), "-seconds", "3600", "-evp", "aes-256-gcm"]
    else:  # fallback: one busy Python process per thread (same process group, killed together)
        cmd = ["python3", "-c",
               f"import os\nfor _ in range({threads - 1}):\n    if os.fork() == 0: break\nwhile True: pass"]
    return subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            start_new_session=True, env=ENV)


def _kill(p: subprocess.Popen | None) -> None:
    if p is None or p.poll() is not None:
        return
    try:
        os.killpg(p.pid, signal.SIGTERM)
        p.wait(timeout=3)
    except (ProcessLookupError, subprocess.TimeoutExpired):
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def cpu_stress(seconds: int = 30, on_sample: Callable[[dict], None] | None = None,
               cancelled: Callable[[], bool] = Never, cooldown: int = 10) -> dict:
    """Load every thread for `seconds`, sampling once per second; then watch the cooldown."""
    threads = os.cpu_count() or 4
    start = sensors()
    samples: list[dict] = []
    proc = None
    try:
        proc = _start_load(threads)
        prev = start
        t0 = time.monotonic()
        while time.monotonic() - t0 < seconds and not cancelled():
            time.sleep(1)
            cur = sensors()
            s = {"t": round(cur["t"] - t0, 1), "temp_c": cur["temp_c"], "mhz": cur["mhz"],
                 "w": watts(prev, cur), "fan": cur["fan_cpu"]}
            samples.append(s)
            prev = cur
            if on_sample:
                on_sample(s)
    finally:
        _kill(proc)
    end = sensors()
    cool = []
    t1 = time.monotonic()
    while time.monotonic() - t1 < cooldown and not cancelled():
        time.sleep(1)
        cool.append(sensors()["temp_c"])
    return summarize_stress(samples, start, end, cool, cancelled())


def summarize_stress(samples: list[dict], start: dict, end: dict, cool: list, was_cancelled: bool) -> dict:
    def avg(xs):
        xs = [x for x in xs if x is not None]
        return round(sum(xs) / len(xs), 1) if xs else None

    late = samples[len(samples) // 2:] or samples
    temps = [s["temp_c"] for s in samples if s["temp_c"] is not None]
    reach90 = next((s["t"] for s in samples if (s["temp_c"] or 0) >= 90), None)
    thr = None
    if start.get("pkg_throttle") is not None and end.get("pkg_throttle") is not None:
        thr = end["pkg_throttle"] - start["pkg_throttle"]
    return {
        "seconds": round(samples[-1]["t"]) if samples else 0,
        "cancelled": was_cancelled,
        "start_temp_c": start.get("temp_c"),
        "max_temp_c": max(temps) if temps else None,
        "avg_mhz": avg(s["mhz"] for s in samples),
        "avg_mhz_late": avg(s["mhz"] for s in late),
        "avg_w": avg(s["w"] for s in samples),
        "max_w": max((s["w"] for s in samples if s["w"] is not None), default=None),
        "max_fan": max((s["fan"] for s in samples if s["fan"] is not None), default=None),
        "seconds_to_90c": reach90,
        "throttle_events": thr,
        "temp_after_cooldown": cool[-1] if cool else None,
        "samples": samples,
    }


def stress_verdict(r: dict) -> str:
    mx, w, mhz = r.get("max_temp_c"), r.get("avg_w"), r.get("avg_mhz_late")
    if mx is None:
        return "Tidak ada data suhu."
    parts = [f"Maks {mx:.0f}°C, rata-rata {w:.0f} W, {mhz:.0f} MHz di paruh kedua."
             if w is not None and mhz is not None else f"Maks {mx:.0f}°C."]
    if r.get("seconds_to_90c") is not None:
        parts.append(f"Tembus 90°C dalam {r['seconds_to_90c']:.0f} detik.")
    if r.get("throttle_events"):
        parts.append(f"CPU mengerem diri {r['throttle_events']:,} kali.".replace(",", "."))
    if mx >= 90 and (w or 0) < 60:
        parts.append("Kesimpulan: pendinginan lemah (debu/pasta termal). CPU tidak bisa jalan di kecepatan penuh.")
    elif mx >= 90:
        parts.append("Kesimpulan: panas tinggi tapi dayanya juga tinggi; masih wajar untuk laptop gaming.")
    else:
        parts.append("Kesimpulan: pendinginan sehat.")
    return " ".join(parts)


# ------------------------------------------------------------------ disk

# (label, rw, block size, iodepth, jobs, write-limited)
DISK_TESTS = [
    ("Baca berurutan 1M Q8", "read", "1M", 8, 1, False),
    ("Baca acak 4K Q32T4", "randread", "4k", 32, 4, False),
    ("Baca acak 4K Q1", "randread", "4k", 1, 1, False),
    ("Tulis berurutan 1M Q8", "write", "1M", 8, 1, True),
    ("Tulis acak 4K Q32T4", "randwrite", "4k", 32, 4, True),
    ("Tulis acak 4K Q1", "randwrite", "4k", 1, 1, True),
]
DISK_SHORT = {
    "Baca berurutan 1M Q8": "SEQ baca", "Baca acak 4K Q32T4": "4K-Q32 baca", "Baca acak 4K Q1": "4K-Q1 baca",
    "Tulis berurutan 1M Q8": "SEQ tulis", "Tulis acak 4K Q32T4": "4K-Q32 tulis", "Tulis acak 4K Q1": "4K-Q1 tulis",
}
DISK_FILE_SIZE = "1G"
DISK_RUNTIME = 5
APPROX_WRITE_GB = 3.5  # 1 GB layout + capped write tests; shown to the user before running


def disk_test_path() -> Path:
    return Path.home() / ".cache" / "sehat" / "fio-test.bin"


def parse_fio(text: str) -> dict | None:
    try:
        job = json.loads(text[text.index("{"):])["jobs"][0]
    except (ValueError, KeyError, IndexError, json.JSONDecodeError):
        return None
    for k in ("read", "write"):
        d = job.get(k) or {}
        if d.get("io_bytes", 0) > 0:
            lat = (d.get("clat_ns") or d.get("lat_ns") or {}).get("mean")
            return {"mb_s": round(d["bw"] / 1024, 1), "iops": round(d["iops"]),
                    "lat_us": round(lat / 1000, 1) if lat else None}
    return None


def disk_bench(on_result: Callable[[str, dict | None], None] | None = None,
               cancelled: Callable[[], bool] = Never) -> dict:
    if not has("fio"):
        raise RuntimeError("fio belum terpasang: sudo apt install fio")
    path = disk_test_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(path.parent).free < 8 * 2**30:
        raise RuntimeError("Ruang kosong kurang dari 8 GiB; tes disk dibatalkan.")
    results: dict[str, dict | None] = {}
    proc = None
    try:
        for label, rw, bs, qd, jobs, limited in DISK_TESTS:
            if cancelled():
                break
            cmd = ["fio", "--name=sehat", f"--filename={path}", f"--size={DISK_FILE_SIZE}", "--direct=1",
                   "--ioengine=libaio", f"--rw={rw}", f"--bs={bs}", f"--iodepth={qd}", f"--numjobs={jobs}",
                   "--group_reporting", f"--runtime={DISK_RUNTIME}", "--output-format=json"]
            if limited:  # cap bytes written so the test stays light on a QLC SSD
                cmd.append(f"--io_size={256 // jobs if jobs > 1 else 1024}M")
            else:
                cmd += ["--time_based", "--ramp_time=1"]
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                                    start_new_session=True, env=ENV)
            while proc.poll() is None:
                if cancelled():
                    _kill(proc)
                    break
                time.sleep(0.2)
            out = proc.stdout.read() if proc.stdout else ""
            r = parse_fio(out) if proc.returncode == 0 else None
            results[label] = r
            if on_result:
                on_result(label, r)
            time.sleep(2)  # let the SSD settle between tests
    finally:
        _kill(proc)
        path.unlink(missing_ok=True)
    return {"tests": results, "cancelled": cancelled()}
