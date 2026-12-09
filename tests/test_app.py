"""Headless TUI tests with Textual's Pilot, using a fake probe (no real hardware, no sudo)."""

import asyncio

import pytest
from fixtures import FakeProbe

from sehat import app as app_mod
from sehat import clean
from sehat.app import ConfirmScreen, SehatApp
from textual.widgets import DataTable, TabbedContent


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("SEHAT_HOME", str(tmp_path))
    fake_items = [
        clean.Item("go", "Cache build Go", 7 * 2**30, "cache", ["true"], "regenerable", paths=["/tmp/x"]),
        clean.Item("docker-volumes", "Volume Docker tak terpakai", 7 * 2**30, "info", None, "jangan massal"),
    ]
    monkeypatch.setattr(clean, "scan_all", lambda docker=None: fake_items)
    return tmp_path


def run(coro):
    return asyncio.run(coro)


def test_overview_cards_and_findings():
    async def go():
        app = SehatApp(FakeProbe(), live_interval=0.2)
        async with app.run_test(size=(160, 50)) as pilot:
            await app.workers.wait_for_complete()
            await pilot.pause()
            titles = [f.title for f in app.findings]
            assert "Kesehatan baterai 56%" in titles
            assert "/boot/efi tercatat kotor saat boot ini" in titles  # needs the slow logs worker
            assert app.query_one("#card-bat").has_class("lvl-warn")
            assert app.query_one("#card-disk").has_class("lvl-ok")
    run(go())


def test_tab_keys_and_live_sparkline():
    async def go():
        app = SehatApp(FakeProbe(), live_interval=0.1, autoload=False)
        async with app.run_test(size=(160, 50)) as pilot:
            await pilot.press("2")
            assert app.query_one("#tabs", TabbedContent).active == "cpu"
            await pilot.pause(0.4)
            assert len(app.live["w"]) >= 1 and app.live["w"][-1] > 0
            await pilot.press("7")
            assert app.query_one("#tabs", TabbedContent).active == "history"
    run(go())


def test_clean_tab_scan_and_confirm_cancel():
    async def go():
        app = SehatApp(FakeProbe(), live_interval=1, autoload=False)
        async with app.run_test(size=(160, 50)) as pilot:
            await pilot.press("5")
            await app.workers.wait_for_complete()
            await pilot.pause()
            table = app.query_one("#clean-table", DataTable)
            assert table.row_count == 2
            assert app.focused is table
            await pilot.press("down")
            assert table.cursor_row == 1
            await pilot.click("#clean-run")  # an info-only row never opens the dialog
            await pilot.pause()
            assert not isinstance(app.screen, ConfirmScreen)
            table.focus()  # the click moved focus to the button
            await pilot.press("up")
            assert table.cursor_row == 0
            await pilot.click("#clean-run")
            await pilot.pause()
            assert isinstance(app.screen, ConfirmScreen)
            await pilot.press("escape")
            await pilot.pause()
            assert not isinstance(app.screen, ConfirmScreen)
    run(go())


def test_snapshot_binding_writes_history(home):
    async def go():
        app = SehatApp(FakeProbe(), live_interval=1, autoload=False)
        async with app.run_test(size=(160, 50)) as pilot:
            await pilot.press("s")
            await pilot.pause()
            assert app.query_one("#history-table", DataTable).row_count == 1
    run(go())
    assert (home / "history.jsonl").read_text().count('"snapshot"') == 1


def test_summarize_entry_kinds():
    assert "aus 23%" in app_mod.summarize_entry({"kind": "smart", "data": {"percentage_used": 23}})
    s = app_mod.summarize_entry({"kind": "disk", "data": {"tests": {
        "Tulis berurutan 1M Q8": {"mb_s": 1497.0, "iops": 1, "lat_us": 1}}}})
    assert "1497" in s
