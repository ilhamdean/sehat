import os
import subprocess
from datetime import date

import pytest

from sehat import bench, clean, history


# ------------------------------------------------------------------ bench


def test_cpu_stress_kills_load_and_summarizes(monkeypatch):
    procs = []

    def fake_start(threads):
        p = subprocess.Popen(["sleep", "60"], start_new_session=True)
        procs.append(p)
        return p

    state = {"t": 0.0, "e": 0, "thr": 100}

    def fake_sensors():
        state["t"] += 1
        state["e"] += 48_000_000
        state["thr"] += 500
        temp = min(95, 60 + 15 * state["t"])
        return {"t": state["t"], "temp_c": temp, "mhz": 3400.0, "fan_cpu": 3500, "fan_gpu": 3500,
                "energy_uj": state["e"], "energy_max": 262143328850, "pkg_throttle": state["thr"],
                "core_throttle": 0}

    monkeypatch.setattr(bench, "_start_load", fake_start)
    monkeypatch.setattr(bench, "sensors", fake_sensors)
    monkeypatch.setattr(bench.time, "sleep", lambda s: None)
    clock = {"t": 0.0}

    def fake_monotonic():
        clock["t"] += 0.5
        return clock["t"]

    monkeypatch.setattr(bench.time, "monotonic", fake_monotonic)
    r = bench.cpu_stress(seconds=5, cooldown=2)
    assert procs and procs[0].poll() is not None, "load process must be killed"
    assert r["max_temp_c"] == 95
    assert r["avg_w"] == 48.0
    assert r["throttle_events"] > 0
    assert "pendinginan lemah" in bench.stress_verdict(r)


def test_cpu_stress_cancel_still_kills(monkeypatch):
    procs = []
    monkeypatch.setattr(bench, "_start_load",
                        lambda n: procs.append(subprocess.Popen(["sleep", "60"], start_new_session=True)) or procs[-1])
    r = bench.cpu_stress(seconds=30, cancelled=lambda: True, cooldown=0)
    assert r["cancelled"] and procs[0].poll() is not None


def test_stress_verdict_healthy():
    assert "pendinginan sehat" in bench.stress_verdict({"max_temp_c": 82, "avg_w": 45, "avg_mhz_late": 4000})


# ------------------------------------------------------------------ clean


def test_cargo_targets_found_and_node_modules_skipped(tmp_path):
    (tmp_path / "proj/api/target").mkdir(parents=True)
    (tmp_path / "proj/api/Cargo.toml").write_text("[package]")
    (tmp_path / "proj/web/node_modules/x/target").mkdir(parents=True)
    (tmp_path / "proj/web/node_modules/x/Cargo.toml").write_text("")
    (tmp_path / "loose/target").mkdir(parents=True)  # no Cargo.toml -> ignored
    found = clean._cargo_targets(tmp_path)
    assert found == [tmp_path / "proj/api/target"]


def test_delete_paths_refuses_when_in_use(tmp_path):
    proj = tmp_path / "proj"
    (proj / "target").mkdir(parents=True)
    old = os.getcwd()
    os.chdir(proj)
    try:
        item = clean.Item("k", "x", 1, "build", paths=[str(proj / "target")], delete_paths=True)
        assert clean.delete_paths(item).startswith("Dibatalkan")
        assert (proj / "target").exists()
    finally:
        os.chdir(old)
    assert clean.delete_paths(item) == "Selesai."
    assert not (proj / "target").exists()


def test_delete_paths_refuses_unsafe():
    item = clean.Item("k", "x", 1, "build", paths=["relative/path"], delete_paths=True)
    assert "tidak aman" in clean.delete_paths(item)


def test_scan_docker_only_regenerables_are_actionable():
    d = {"present": True, "build_cache": {"reclaimable": 2e10}, "images": {"reclaimable": 3e9},
         "containers": {"reclaimable": 1e8, "count": 10, "active": 1}, "volumes": {"reclaimable": 7e9}}
    items = {i.key: i for i in clean.scan_docker(d)}
    assert items["docker-build"].actionable and items["docker-images"].actionable
    assert not items["docker-containers"].actionable and not items["docker-volumes"].actionable


# ------------------------------------------------------------------ history


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("SEHAT_HOME", str(tmp_path))
    return tmp_path


def test_history_roundtrip(home):
    history.append("smart", {"percentage_used": 23}, ts="2026-12-08T10:00:00+08:00")
    history.append("smart", {"percentage_used": 24}, ts="2026-12-20T10:00:00+08:00")
    history.append("stress", {"max_temp_c": 95}, source="baseline")
    assert [e["data"]["percentage_used"] for e in history.load("smart")] == [23, 24]
    assert history.latest("stress")["source"] == "baseline"
    (home / "history.jsonl").open("a").write("{broken\n")
    assert len(history.load()) == 3  # bad lines are skipped


def test_compact_snapshot_rate():
    from fixtures import LOGS, SNAP
    c = history.compact_snapshot(SNAP, {**LOGS, "wifi": {"per_day": {str(date.today()): 2}}})
    assert c["write_gb_per_day"] == 720.0
    assert c["wifi_recoveries_7d"] == 2
    assert c["battery_health_pct"] == 55.7


def test_compact_snapshot_prefers_median_temperature():
    from fixtures import snap
    assert history.compact_snapshot(snap(**{"cpu.temp_idle_c": 52.0}))["cpu_temp_c"] == 52.0
    assert history.compact_snapshot(snap())["cpu_temp_c"] == 56.0


def test_dev_roots_from_env(monkeypatch, tmp_path):
    monkeypatch.setenv("SEHAT_DEV_ROOTS", f"{tmp_path}/a:{tmp_path}/b")
    assert clean.dev_roots() == [tmp_path / "a", tmp_path / "b"]
    monkeypatch.delenv("SEHAT_DEV_ROOTS")
    assert clean.HOME / "Dev" in clean.dev_roots()


def test_scan_builds_dedupes_overlapping_roots(tmp_path, monkeypatch):
    t = tmp_path / "ws/proj/target"
    t.mkdir(parents=True)
    (tmp_path / "ws/proj/Cargo.toml").write_text("")
    monkeypatch.setattr(clean, "du_bytes", lambda p: 300 * 2**20)
    items = clean.scan_builds([tmp_path, tmp_path / "ws"])
    assert len(items) == 1
