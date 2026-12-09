"""A machine with no sensors, no battery, no vendor tools (like a CI runner or a VM) must not crash anything."""

import asyncio
import copy
import io

import pytest
from fixtures import DOCKER, LOGS, SNAP, FakeProbe
from rich.console import Console

from sehat import clean, report
from sehat.app import SehatApp
from sehat.insights import analyze

KEEP = {"ts", "load"}  # always present on any Linux box


def nullify(x, key=None):
    if key in KEEP:
        return copy.deepcopy(x)
    if isinstance(x, dict):
        return {k: nullify(v, k) for k, v in x.items()}
    return None


NULL_SNAP = nullify(SNAP)
EMPTY_SNAP = {"ts": SNAP["ts"], "system": {"load": [0.1, 0.1, 0.1]}, "cpu": {}, "power": {}, "gpu": {},
              "memory": {}, "battery": {}, "disk": {}}
NULL_LOGS = nullify(LOGS)


class BareProbe(FakeProbe):
    def __init__(self, s, logs=None):
        super().__init__(s)
        self._logs = logs

    def sensors(self):
        return {"t": 0.0, "temp_c": None, "mhz": None, "fan_cpu": None, "fan_gpu": None, "energy_uj": None,
                "energy_max": None, "pkg_throttle": None, "core_throttle": None}

    def temp_median(self, samples=5, interval=0.4):
        return None

    def logs(self, days=7):
        return copy.deepcopy(self._logs) if self._logs is not None else {}

    def docker(self):
        return {"present": False}


CASES = [pytest.param(NULL_SNAP, NULL_LOGS, id="all-none"), pytest.param(EMPTY_SNAP, None, id="empty")]


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("SEHAT_HOME", str(tmp_path))
    monkeypatch.setattr(clean, "scan_all", lambda docker=None: [])


@pytest.mark.parametrize("snap,logs", CASES)
def test_analyze_and_report(snap, logs):
    analyze(snap, logs=logs, docker={"present": False}, updates={})
    analyze(snap, logs=logs, docker=nullify(DOCKER), updates={"apt": None})
    report.print_report(BareProbe(snap, logs), console=Console(file=io.StringIO(), width=100))


@pytest.mark.parametrize("snap,logs", CASES)
def test_every_tab_renders(snap, logs):
    async def go():
        app = SehatApp(BareProbe(snap, logs), live_interval=0.1)
        async with app.run_test(size=(140, 45)) as pilot:
            await app.workers.wait_for_complete()
            for key in "2345671":
                await pilot.press(key)
                await pilot.pause(0.25)
            await pilot.press("s")
            await pilot.pause()
            await app.workers.wait_for_complete()
    asyncio.run(go())
