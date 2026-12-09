"""Textual TUI. Data comes from a Probe (collect.Probe, or a fake in tests).

Threads: slow collectors, benchmarks and commands run in thread workers and touch the UI
only through call_from_thread. Sudo commands run with the app suspended so the password
prompt gets the real terminal.
"""

from __future__ import annotations

import shlex
import subprocess
from collections import deque
from datetime import datetime

from rich.console import Group
from rich.table import Table
from rich.text import Text
from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Grid, Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import (Button, DataTable, Footer, Header, Label, Sparkline, Static, TabbedContent,
                             TabPane)
from textual.worker import get_current_worker

from . import bench, clean, history
from .collect import efi_device, parse_smartctl_json, watts
from .insights import (EFI_FSCK_CMD, EPP_FIX_CMD, LEVEL_ICON, LEVEL_LABEL, LEVEL_STYLE, Finding, analyze,
                       worst)
from .report import finding_text
from .util import duration, has, human, num, run, tilde, val

TRIM_DAILY_CMD = (
    "sudo mkdir -p /etc/systemd/system/fstrim.timer.d && "
    "printf '[Timer]\\nOnCalendar=\\nOnCalendar=daily\\n' | "
    "sudo tee /etc/systemd/system/fstrim.timer.d/daily.conf >/dev/null && "
    "sudo systemctl daemon-reload && sudo systemctl restart fstrim.timer && "
    "systemctl list-timers fstrim.timer --no-pager"
)
PROFILE_ASUS = {"balanced": "Balanced", "performance": "Performance", "battery": "Quiet"}
CARD_AREAS = {
    "card-disk": ("Disk", ["Disk"]), "card-ssd": ("SSD", ["SSD"]), "card-bat": ("Baterai", ["Baterai"]),
    "card-cpu": ("CPU", ["CPU"]), "card-ram": ("RAM", ["RAM"]), "card-power": ("Daya", ["Daya"]),
    "card-gpu": ("GPU", ["GPU"]), "card-log": ("Log & WiFi", ["Log", "WiFi", "Update", "Docker"]),
}
LIVE_POINTS = 120


class ConfirmScreen(ModalScreen[bool]):
    BINDINGS = [Binding("escape", "cancel", "Batal"), Binding("y", "ok", "Ya")]

    def __init__(self, title: str, body: str, command: str | None = None, ok_label: str = "Jalankan"):
        super().__init__()
        self._title, self._body, self._command, self._ok = title, body, command, ok_label

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Label(Text(self._title, style="bold"), id="dlg-title")
            yield Static(self._body, id="dlg-body")
            if self._command:
                yield Static(Text("$ " + self._command, style="bold magenta"), id="dlg-cmd")
            with Horizontal(id="dlg-buttons"):
                yield Button(self._ok, variant="warning", id="dlg-ok")
                yield Button("Batal", variant="primary", id="dlg-cancel")

    @on(Button.Pressed, "#dlg-ok")
    def action_ok(self) -> None:
        self.dismiss(True)

    @on(Button.Pressed, "#dlg-cancel")
    def action_cancel(self) -> None:
        self.dismiss(False)


class SehatApp(App):
    TITLE = "sehat"
    SUB_TITLE = "kesehatan & performa laptop · 1–7 pindah tab"
    CSS = """
    #sysline { padding: 0 1; color: $text-muted; }
    #cards { grid-size: 4; grid-gutter: 0 1; height: auto; margin: 1 0 0 0; }
    .card { border: round $success; padding: 0 1; height: 6; }
    .card.lvl-info { border: round ansi_cyan; }
    .card.lvl-warn { border: round $warning; }
    .card.lvl-crit { border: round $error; }
    #findings { margin: 1 0; padding: 0 1; }
    .buttons { height: auto; margin: 1 0 0 0; }
    .buttons Button { margin-right: 1; }
    .buttons Label { padding: 1 1 0 0; width: 16; }
    .spark-label { color: $text-muted; padding: 0 1; }
    Sparkline { height: 3; margin: 0 1 1 1; }
    .panel { padding: 0 1; }
    DataTable { height: auto; max-height: 24; margin: 1 0; }
    #clean-table { max-height: 100%; height: 1fr; }
    ConfirmScreen { align: center middle; }
    #dialog { width: 90; height: auto; border: thick $warning; background: $surface; padding: 1 2; }
    #dlg-body, #dlg-cmd { margin: 1 0 0 0; }
    #dlg-buttons { height: auto; margin: 1 0 0 0; }
    #dlg-buttons Button { margin-right: 2; }
    """
    BINDINGS = [
        Binding("q", "quit", "Keluar"),
        Binding("r", "refresh", "Muat ulang"),
        Binding("s", "save_snapshot", "Simpan snapshot"),
        Binding("1", "show_tab('overview')", "Ringkasan", show=False),
        Binding("2", "show_tab('cpu')", "CPU", show=False),
        Binding("3", "show_tab('disk')", "Disk", show=False),
        Binding("4", "show_tab('power')", "Daya", show=False),
        Binding("5", "show_tab('clean')", "Bersih", show=False),
        Binding("6", "show_tab('logs')", "Log", show=False),
        Binding("7", "show_tab('history')", "Riwayat", show=False),
    ]

    def __init__(self, probe, live_interval: float = 1.0, autoload: bool = True):
        super().__init__()
        self.probe = probe
        self.live_interval = live_interval
        self.autoload = autoload
        self.snap: dict = {}
        self.logs: dict | None = None
        self.docker: dict | None = None
        self.updates: dict | None = None
        self.findings: list[Finding] = []
        self.clean_items: dict[str, clean.Item] = {}
        self._prev_sensor: dict | None = None
        self.live = {k: deque(maxlen=LIVE_POINTS) for k in ("temp", "mhz", "w", "fan")}
        self._cancel_bench = False
        self.busy: set[str] = set()

    # ------------------------------------------------------------ layout

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with TabbedContent(initial="overview", id="tabs"):
            with TabPane("1 Ringkasan", id="overview"):
                with VerticalScroll():
                    yield Static(id="sysline")
                    with Grid(id="cards"):
                        for cid in CARD_AREAS:
                            yield Static(id=cid, classes="card")
                    yield Static("Memuat log, Docker dan update…", id="findings")
            with TabPane("2 CPU & Suhu", id="cpu"):
                with VerticalScroll():
                    yield Static(id="cpu-now", classes="panel")
                    for key, label in (("temp", "Suhu CPU °C"), ("mhz", "Kecepatan rata-rata MHz"),
                                       ("w", "Daya paket CPU (watt)"), ("fan", "Kipas CPU rpm")):
                        yield Label(label, classes="spark-label", id=f"lbl-{key}")
                        yield Sparkline([], id=f"spark-{key}", summary_function=max)
                    with Horizontal(classes="buttons"):
                        yield Button("Tes beban 30 dtk", id="stress-30", variant="primary")
                        yield Button("Tes beban 60 dtk", id="stress-60")
                        yield Button("Stop", id="bench-stop", variant="error", disabled=True)
                    yield Static(id="stress-result", classes="panel")
            with TabPane("3 Disk & SSD", id="disk"):
                with VerticalScroll():
                    yield Static(id="disk-info", classes="panel")
                    with Horizontal(classes="buttons"):
                        yield Button("Tes kecepatan disk", id="disk-bench", variant="primary")
                        yield Button("Refresh SMART (sudo)", id="smart")
                        yield Button("TRIM sekarang (sudo)", id="trim-now")
                        yield Button("TRIM harian (sudo)", id="trim-daily")
                    yield DataTable(id="fio-table", zebra_stripes=True)
            with TabPane("4 Baterai & Daya", id="power"):
                with VerticalScroll():
                    yield Static(id="power-info", classes="panel")
                    with Horizontal(classes="buttons"):
                        yield Label("Profil daya")
                        yield Button("Balanced", id="prof-balanced", classes="choice")
                        yield Button("Performance", id="prof-performance", classes="choice")
                        yield Button("Hemat (Quiet)", id="prof-battery", classes="choice")
                    with Horizontal(classes="buttons"):
                        yield Label("Mode grafis")
                        yield Button("Hybrid", id="gfx-hybrid", classes="choice")
                        yield Button("NVIDIA", id="gfx-nvidia", classes="choice")
                        yield Button("Integrated", id="gfx-integrated", classes="choice")
                    with Horizontal(classes="buttons"):
                        yield Label("Batas charge")
                        yield Button("60%", id="chg-60", classes="choice")
                        yield Button("80%", id="chg-80", classes="choice")
                        yield Button("100%", id="chg-100", classes="choice")
                    with Horizontal(classes="buttons"):
                        yield Label("Perbaikan")
                        yield Button("EPP asusd (sudo)", id="fix-epp")
                        yield Button("fsck /boot/efi (sudo)", id="fix-efi")
            with TabPane("5 Bersih-bersih", id="clean"):
                yield Static("Tekan Scan untuk menghitung ukuran (bisa 10–60 detik).", id="clean-summary",
                             classes="panel")
                with Horizontal(classes="buttons"):
                    yield Button("Scan", id="clean-scan", variant="primary")
                    yield Button("Bersihkan baris terpilih", id="clean-run", variant="warning")
                yield DataTable(id="clean-table", cursor_type="row", zebra_stripes=True)
                yield Static(id="clean-note", classes="panel")
            with TabPane("6 Log", id="logs"):
                with VerticalScroll():
                    yield Static("Memuat…", id="logs-info", classes="panel")
            with TabPane("7 Riwayat", id="history"):
                yield DataTable(id="history-table", zebra_stripes=True)
        yield Footer()

    def on_mount(self) -> None:
        self.query_one("#fio-table", DataTable).add_columns("Tes", "MB/s", "IOPS", "Latensi µs", "Sebelumnya MB/s")
        self.query_one("#clean-table", DataTable).add_columns("Item", "Ukuran", "Jenis", "Aksi")
        self.query_one("#history-table", DataTable).add_columns("Waktu", "Jenis", "Ringkasan")
        self.refresh_fast()
        self.render_history()
        self.render_last_stress()
        self.set_interval(self.live_interval, self.tick_live)
        if self.autoload:
            self.load_slow()

    # ------------------------------------------------------------ data loading

    def refresh_fast(self) -> None:
        self.snap = self.probe.snapshot_fast()
        self.recompute()

    def recompute(self) -> None:
        temps = list(self.live["temp"])[-30:]
        if len(temps) >= 10:
            self.snap.setdefault("cpu", {})["temp_idle_c"] = sorted(temps)[len(temps) // 2]
        self.findings = analyze(self.snap, self.logs, self.docker, self.updates,
                                smart_history=history.load("smart"), stress_last=history.latest("stress"),
                                battery_history=history.load("snapshot"))
        self.render_overview()
        self.render_power()
        self.render_disk()
        if self.logs is not None:
            self.render_logs()

    @work(thread=True, exclusive=True, group="slow")
    def load_slow(self) -> None:
        logs = self.probe.logs()
        self.call_from_thread(self._set, "logs", logs)
        docker = self.probe.docker()
        self.call_from_thread(self._set, "docker", docker)
        upd = self.probe.updates(flatpak=False)
        self.call_from_thread(self._set, "updates", upd)
        upd = self.probe.updates(flatpak=True)
        self.call_from_thread(self._set, "updates", upd)
        self.call_from_thread(self.autosave_snapshot)

    def _set(self, attr: str, value) -> None:
        setattr(self, attr, value)
        self.recompute()

    def autosave_snapshot(self) -> None:
        age = history.age_hours(history.latest("snapshot"))
        if age is None or age > 20:
            history.append("snapshot", history.compact_snapshot(self.snap, self.logs))
            self.render_history()

    # ------------------------------------------------------------ live monitor

    def tick_live(self) -> None:
        cur = self.probe.sensors()
        w = watts(self._prev_sensor, cur) if self._prev_sensor else None
        self._prev_sensor = cur
        self._ticks = getattr(self, "_ticks", 0) + 1
        if self._ticks % 15 == 0 and not self.busy & {"stress", "disk"}:
            self.recompute()  # idle-temperature median and card values stay current
        for key, reading in (("temp", cur.get("temp_c")), ("mhz", cur.get("mhz")), ("w", w), ("fan", cur.get("fan_cpu"))):
            if reading is not None:
                self.live[key].append(float(reading))
        if self.query_one("#tabs", TabbedContent).active != "cpu":
            return
        for key, unit in (("temp", "°C"), ("mhz", " MHz"), ("w", " W"), ("fan", " rpm")):
            data = list(self.live[key])
            self.query_one(f"#spark-{key}", Sparkline).data = data
            if data:
                self.query_one(f"#lbl-{key}", Label).update(
                    f"{self._spark_title(key)}: sekarang {data[-1]:.0f}{unit} · maks {max(data):.0f}{unit} "
                    f"(2 menit terakhir)")
        c = self.snap.get("cpu") or {}
        t = Text()
        t.append(f"Throttle sejak boot: paket {cur.get('pkg_throttle')} · core {cur.get('core_throttle')}   ",
                 style="dim")
        t.append(f"governor {val(c.get('governor'))} · EPP {val(c.get('epp'))} · maks {num(c.get('max_mhz'))} MHz",
                 style="dim")
        self.query_one("#cpu-now", Static).update(t)

    @staticmethod
    def _spark_title(key: str) -> str:
        return {"temp": "Suhu CPU", "mhz": "Kecepatan", "w": "Daya CPU", "fan": "Kipas"}[key]

    # ------------------------------------------------------------ renderers

    def render_overview(self) -> None:
        s, c, p, g, m, b, d = (self.snap.get(k) or {} for k in
                               ("system", "cpu", "power", "gpu", "memory", "battery", "disk"))
        self.query_one("#sysline", Static).update(
            f"{s.get('model')} · {s.get('cpu')} · {human(s.get('ram_bytes'))} RAM · {s.get('os')} · "
            f"kernel {s.get('kernel')} · nyala {duration(s.get('uptime_s'))}")
        root = d.get("root") or {}
        smart = history.latest("smart")
        sd = (smart or {}).get("data") or {}
        logs = self.logs or {}
        wifi7 = history.recent_wifi(logs) if logs else None
        bodies = {
            "card-disk": f"{num(root.get('pct'))}% terpakai\nsisa {human(root.get('free'))}\n"
                         f"TRIM {val((d.get('trim') or {}).get('schedule'))}",
            "card-ssd": (f"aus {sd.get('percentage_used')}% · {sd.get('tb_written')} TB\n"
                         f"error {sd.get('media_errors')} · cek {smart['ts'][:10]}" if smart else
                         "SMART belum dicek\n(tab 3, butuh sudo)") + f"\n{num(d.get('temp_c'))}°C",
            "card-bat": f"kesehatan {val(b.get('health_pct'))}%\nterisi {val(b.get('capacity_pct'))}% · batas "
                        f"{val(b.get('charge_limit'))}%\n{val(b.get('status'))}" if b.get("present") else "tidak ada",
            "card-cpu": f"{num(c.get('temp_c'))}°C · {num(c.get('mhz'))} MHz\nkipas {val(c.get('fan_cpu'))} rpm\n"
                        f"beban {(s.get('load') or [0])[0]:.1f}",
            "card-ram": f"{human(m.get('available'))} bebas\ndari {human(m.get('total'))}\n"
                        f"swap {human((m.get('swap_total') or 0) - (m.get('swap_free') or 0))}",
            "card-power": f"profil {val(p.get('profile'))}\n{'dicolok' if p.get('on_ac') else 'pakai baterai'}\n"
                          f"EPP {val(c.get('epp'))}",
            "card-gpu": f"mode {val(p.get('graphics'))}\n{g.get('runtime_status') or '-'}"
                        + (f" · {g.get('power_w'):.0f} W" if g.get("power_w") is not None else ""),
            "card-log": ("memuat…" if not logs else
                         f"WiFi crash 7h: {wifi7}\nsegfault: {(logs.get('kernel') or {}).get('segfault')}\n"
                         f"service gagal: {len(logs.get('failed_units') or [])}"),
        }
        for cid, (title, areas) in CARD_AREAS.items():
            lv = min((worst(self.findings, a) for a in areas), key=["crit", "warn", "info", "ok"].index)
            w = self.query_one(f"#{cid}", Static)
            w.set_classes(f"card lvl-{lv}")
            w.update(Text.assemble((f"{LEVEL_ICON[lv]} {title}\n", f"bold {LEVEL_STYLE[lv]}"), bodies[cid]))
        shown = [f for f in self.findings if f.level != "ok"]
        parts = [Text(f"Temuan & saran ({len(shown)})", style="bold underline")]
        parts += [finding_text(f) for f in shown] or [Text("Tidak ada masalah. ✔", style="green")]
        ok = [f.title for f in self.findings if f.level == "ok"]
        if ok:
            parts.append(Text("\n✔ " + " · ".join(ok), style="green"))
        if self.logs is None:
            parts.append(Text("\n(log, Docker dan update masih dimuat…)", style="dim"))
        self.query_one("#findings", Static).update(Group(*parts))

    def render_power(self) -> None:
        p, b, c, g = (self.snap.get(k) or {} for k in ("power", "battery", "cpu", "gpu"))
        a = p.get("asusd") or {}
        tbl = Table.grid(padding=(0, 2))
        tbl.add_column(style="bold cyan")
        tbl.add_column()
        tbl.add_row("Baterai", f"kesehatan {b.get('health_pct')}% ({b.get('model')}) · terisi {b.get('capacity_pct')}% · "
                               f"{b.get('status')}" + (f" · daya {b['power_w']} W" if b.get("power_w") else "")
                    + f" · siklus {b.get('cycles') or 'tidak dilaporkan'}")
        tbl.add_row("Batas charge", f"{b.get('charge_limit')}%")
        tbl.add_row("Charger", "dicolok" if p.get("on_ac") else "tidak")
        tbl.add_row("Profil daya", f"{p.get('profile')} (platform {p.get('platform_profile')}) · governor "
                                   f"{c.get('governor')} · EPP {c.get('epp')}")
        if a:
            tbl.add_row("asusd", f"dicolok → {a.get('on_ac')}, baterai → {a.get('on_battery')} · EPP: quiet "
                                 f"{a.get('epp_quiet')}, balanced {a.get('epp_balanced')}, performance "
                                 f"{a.get('epp_performance')}")
        tbl.add_row("Mode grafis", f"{p.get('graphics')} · dGPU {g.get('runtime_status')}"
                                   + (f" · dipakai {', '.join(g.get('compute_apps') or [])}" if g.get("compute_apps") else ""))
        note = Text("\nProfil & batas charge langsung berlaku. Mode grafis butuh reboot. "
                    "Tombol hijau = pilihan aktif.", style="dim")
        active = {f"prof-{(p.get('profile') or '').lower()}", f"gfx-{p.get('graphics')}",
                  f"chg-{b.get('charge_limit')}"}
        for btn in self.query(".choice").results(Button):
            btn.variant = "success" if btn.id in active else "default"
        self.query_one("#power-info", Static).update(Group(tbl, note))

    def render_disk(self) -> None:
        d = self.snap.get("disk") or {}
        s = self.snap.get("system") or {}
        root = d.get("root") or {}
        trim = d.get("trim") or {}
        smart = history.latest("smart")
        tbl = Table.grid(padding=(0, 2))
        tbl.add_column(style="bold cyan")
        tbl.add_column()
        pct = root.get("pct") or 0
        bar = "█" * int(pct / 4) + "░" * (25 - int(pct / 4))
        tbl.add_row("Root /", f"{bar} {pct:.0f}% · terpakai {human(root.get('used'))} · sisa {human(root.get('free'))}")
        tbl.add_row("SSD", f"{val(d.get('model'))} ({val(d.get('block'))}) · {num(d.get('temp_c'))}°C")
        up = s.get("uptime_s") or 0
        w = d.get("written_since_boot") or 0
        rate = f" ≈ {w / 1e9 / (up / 86400):.0f} GB/hari" if up > 7200 else " (laju dihitung setelah 2 jam nyala)"
        tbl.add_row("Ditulis sejak boot", f"{human(w)} dalam {duration(up)}{rate}")
        tbl.add_row("TRIM", f"{'aktif' if trim.get('enabled') else 'MATI'} · {trim.get('schedule')} · terakhir "
                            f"{trim.get('last')} · berikutnya {trim.get('next')}")
        if smart:
            x = smart["data"]
            tbl.add_row("SMART", f"aus {x.get('percentage_used')}% · {x.get('tb_written')} TB ditulis · cadangan "
                                 f"{x.get('available_spare')}% · media error {x.get('media_errors')} · mati tak normal "
                                 f"{x.get('unsafe_shutdowns')} · cek {smart['ts'][:16].replace('T', ' ')}")
        else:
            tbl.add_row("SMART", "belum ada data (tekan Refresh SMART)")
        note = Text(f"\nTes kecepatan menulis ~{bench.APPROX_WRITE_GB} GB. SSD QLC: jangan terlalu sering.",
                    style="dim")
        self.query_one("#disk-info", Static).update(Group(tbl, note))
        last = history.latest("disk")
        table = self.query_one("#fio-table", DataTable)
        if last and table.row_count == 0:
            self._fill_fio(last["data"].get("tests") or {}, self._prev_disk(skip_latest=True), f"({last['ts'][:10]})")

    def _prev_disk(self, skip_latest: bool = False) -> dict:
        items = history.load("disk")
        if skip_latest:
            items = items[:-1]
        return (items[-1]["data"].get("tests") or {}) if items else {}

    def _fill_fio(self, tests: dict, prev: dict, suffix: str = "") -> None:
        table = self.query_one("#fio-table", DataTable)
        table.clear()
        for label, *_ in bench.DISK_TESTS:
            if label not in tests:
                continue
            r = tests[label]
            pr = prev.get(label) or {}
            if r:
                table.add_row(f"{label} {suffix}".strip(), f"{r['mb_s']:.0f}", f"{r['iops']:,}".replace(",", "."),
                              f"{r['lat_us'] or 0:.0f}", f"{pr['mb_s']:.0f}" if pr else "-")
            else:
                table.add_row(label, "gagal", "-", "-", "-")

    def render_logs(self) -> None:
        lg = self.logs or {}
        k = lg.get("kernel") or {}
        w = lg.get("wifi") or {}
        tbl = Table.grid(padding=(0, 2))
        tbl.add_column(style="bold cyan")
        tbl.add_column()
        tbl.add_row("Log tersedia sejak", f"{lg.get('journal_since')} ({lg.get('boots')} boot, ukuran {lg.get('journal_size')})")
        per_day = w.get("per_day") or {}
        tbl.add_row("WiFi crash (30 hari)", ", ".join(f"{d}: {n}×" for d, n in sorted(per_day.items())) or "tidak ada")
        tbl.add_row("WiFi gagal pulih", str(w.get("failed", 0)))
        tbl.add_row(f"Kernel {lg.get('days')} hari",
                    f"OOM {k.get('oom')} · segfault {k.get('segfault')} · NVMe error {k.get('nvme_error')} · "
                    f"I/O/FS error {k.get('fs_error')} · baris 'chip reset failed' {k.get('wifi_chip_reset')}")
        segv = k.get("segfault_by_proc") or {}
        if segv:
            tbl.add_row("Segfault per program", ", ".join(f"{p} ×{n}" for p, n in segv.items()))
        tbl.add_row("Service gagal", ", ".join(lg.get("failed_units") or []) or "tidak ada")
        tbl.add_row("Mati tidak normal", ", ".join(lg.get("unclean_shutdowns") or []) or "tidak ada di log")
        tbl.add_row("/boot/efi kotor (boot ini)", "ya" if lg.get("efi_dirty_this_boot") else "tidak")
        u = self.updates or {}
        tbl.add_row("Update", f"apt {u.get('apt', '?')} · flatpak {u.get('flatpak', '…')}")
        self.query_one("#logs-info", Static).update(tbl)

    def render_history(self) -> None:
        table = self.query_one("#history-table", DataTable)
        table.clear()
        for e in reversed(history.load()):
            table.add_row(e["ts"][:16].replace("T", " "), e["kind"] + (" *" if e.get("source") else ""),
                          summarize_entry(e))

    def render_last_stress(self) -> None:
        last = history.latest("stress")
        if last:
            self.query_one("#stress-result", Static).update(
                Text(f"Tes terakhir ({last['ts'][:16].replace('T', ' ')}): " + bench.stress_verdict(last["data"])))

    # ------------------------------------------------------------ actions

    def action_show_tab(self, tab: str) -> None:
        self.query_one("#tabs", TabbedContent).active = tab

    def action_refresh(self) -> None:
        self.refresh_fast()
        self.load_slow()
        self.notify("Memuat ulang data…")

    def action_save_snapshot(self) -> None:
        history.append("snapshot", history.compact_snapshot(self.snap, self.logs))
        self.render_history()
        self.notify("Snapshot disimpan ke riwayat.")

    def action_quit(self) -> None:
        self._cancel_bench = True
        self.exit()

    def on_unmount(self) -> None:
        self._cancel_bench = True

    def confirm(self, title: str, body: str, command: str | None, then) -> None:
        self.push_screen(ConfirmScreen(title, body, command), lambda ok: then() if ok else None)

    # -- CPU stress

    @on(Button.Pressed, "#stress-30")
    def _stress30(self) -> None:
        self.start_stress(30)

    @on(Button.Pressed, "#stress-60")
    def _stress60(self) -> None:
        self.start_stress(60)

    def start_stress(self, seconds: int) -> None:
        if self.busy & {"stress", "disk"}:
            self.notify("Tes lain sedang berjalan.", severity="warning")
            return
        self.confirm("Tes beban CPU", f"Semua core dibebani penuh selama {seconds} detik, lalu 10 detik pendinginan. "
                     "Suhu akan naik sampai ~95°C; itu batas aman CPU. Tutup aplikasi berat dulu supaya hasilnya bersih.",
                     None, lambda: self._run_stress(seconds))

    def _run_stress(self, seconds: int) -> None:
        self._cancel_bench = False
        self._set_busy("stress", True)
        self.stress_worker(seconds)

    @work(thread=True, exclusive=True, group="bench")
    def stress_worker(self, seconds: int) -> None:
        worker = get_current_worker()

        def sample(s):
            self.call_from_thread(self.query_one("#stress-result", Static).update,
                                  Text(f"Berjalan… detik {s['t']:.0f}/{seconds} · {num(s['temp_c'])}°C · "
                                       f"{num(s['mhz'])} MHz · {num(s['w'])} W · kipas {val(s['fan'])} rpm"))

        try:
            r = bench.cpu_stress(seconds, on_sample=sample,
                                 cancelled=lambda: self._cancel_bench or worker.is_cancelled)
        finally:
            self.call_from_thread(self._set_busy, "stress", False)
        r.pop("samples", None)
        if not r.get("cancelled"):
            history.append("stress", r)
        self.call_from_thread(self._stress_done, r)

    def _stress_done(self, r: dict) -> None:
        prev = history.load("stress")
        prev = prev[-2]["data"] if len(prev) >= 2 and not r.get("cancelled") else None
        t = Text(("Dibatalkan. " if r.get("cancelled") else "Selesai. ") + bench.stress_verdict(r))
        if prev:
            t.append(f"\nSebelumnya: maks {prev.get('max_temp_c')}°C, {prev.get('avg_w')} W, "
                     f"{prev.get('avg_mhz_late')} MHz.", style="dim")
        self.query_one("#stress-result", Static).update(t)
        self.recompute()
        self.render_history()

    @on(Button.Pressed, "#bench-stop")
    def _stop(self) -> None:
        self._cancel_bench = True
        self.notify("Menghentikan tes…")

    def _flag(self, name: str, on_: bool) -> None:
        (self.busy.add if on_ else self.busy.discard)(name)

    def _set_busy(self, name: str, on_: bool) -> None:
        (self.busy.add if on_ else self.busy.discard)(name)
        running = bool(self.busy & {"stress", "disk"})
        self.query_one("#bench-stop", Button).disabled = not running
        for bid in ("#stress-30", "#stress-60", "#disk-bench"):
            self.query_one(bid, Button).disabled = running

    # -- disk bench

    @on(Button.Pressed, "#disk-bench")
    def _disk(self) -> None:
        if not has("fio"):
            self.notify("fio belum terpasang: sudo apt install fio", severity="error")
            return
        self.confirm("Tes kecepatan disk", f"6 tes baca/tulis (±1 menit), menulis ~{bench.APPROX_WRITE_GB} GB ke "
                     "~/.cache/sehat lalu dihapus. Hasil kurang akurat kalau ada build/unduhan berjalan.",
                     None, self._run_disk)

    def _run_disk(self) -> None:
        self._cancel_bench = False
        self._set_busy("disk", True)
        self.query_one("#fio-table", DataTable).clear()
        self.disk_worker()

    @work(thread=True, exclusive=True, group="bench")
    def disk_worker(self) -> None:
        worker = get_current_worker()
        prev = self._prev_disk()
        done: dict = {}

        def result(label, r):
            done[label] = r
            self.call_from_thread(self._fill_fio, dict(done), prev)

        try:
            r = bench.disk_bench(on_result=result, cancelled=lambda: self._cancel_bench or worker.is_cancelled)
            if not r.get("cancelled"):
                history.append("disk", r)
            self.call_from_thread(self.notify, "Tes disk selesai." if not r.get("cancelled") else "Tes disk dibatalkan.")
        except RuntimeError as e:
            self.call_from_thread(self.notify, str(e), severity="error")
        finally:
            self.call_from_thread(self._set_busy, "disk", False)
            self.call_from_thread(self.render_history)

    # -- sudo helpers

    def run_sudo(self, title: str, shell_cmd: str) -> int:
        """Suspend the TUI, run a shell command (which calls sudo itself), wait for Enter."""
        try:
            with self.suspend():
                print(f"\n\033[1m== {title} ==\033[0m\n$ {shell_cmd}\n", flush=True)
                rc = subprocess.call(["bash", "-c", shell_cmd])
                input(f"\nSelesai (kode {rc}). Tekan Enter untuk kembali ke sehat… ")
        except Exception as e:  # SuspendNotSupported and friends
            self.notify(f"Tidak bisa menjalankan di sini ({e}). Jalankan manual: {shell_cmd}", severity="error",
                        timeout=15)
            return -1
        self.refresh_fast()
        return rc

    @on(Button.Pressed, "#smart")
    def _smart(self) -> None:
        dev = (self.snap.get("disk") or {}).get("smart_device")
        if not dev:
            self.notify("Cek SMART baru mendukung SSD NVMe.", severity="warning")
            return
        if not has("smartctl"):
            self.notify("smartctl belum terpasang: sudo apt install smartmontools", severity="error")
            return
        out = ""
        try:
            with self.suspend():
                print(f"\n\033[1m== Baca SMART {dev} ==\033[0m (butuh password sudo)\n", flush=True)
                p = subprocess.run(["sudo", "smartctl", "-j", "-a", dev], stdout=subprocess.PIPE, text=True)
                out = p.stdout
        except Exception as e:
            self.notify(f"Gagal: {e}", severity="error")
            return
        data = parse_smartctl_json(out)
        if not data:
            self.notify("Data SMART tidak terbaca (password salah atau bukan NVMe?).", severity="error")
            return
        history.append("smart", data)
        self.notify(f"SMART tersimpan: aus {data['percentage_used']}%, {data['tb_written']} TB ditulis.")
        self.recompute()
        self.render_history()

    @on(Button.Pressed, "#trim-now")
    def _trim_now(self) -> None:
        self.confirm("TRIM sekarang", "Memberi tahu SSD blok mana yang kosong. Aman; berguna setelah menghapus "
                     "data besar.", "sudo fstrim -v /", lambda: self.run_sudo("TRIM", "sudo fstrim -v /"))

    @on(Button.Pressed, "#trim-daily")
    def _trim_daily(self) -> None:
        self.confirm("Jadwal TRIM harian", "Membuat override systemd supaya fstrim jalan tiap hari (bukan mingguan). "
                     "Batalkan dengan menghapus /etc/systemd/system/fstrim.timer.d/daily.conf.",
                     TRIM_DAILY_CMD, lambda: self.run_sudo("TRIM harian", TRIM_DAILY_CMD))

    @on(Button.Pressed, "#fix-epp")
    def _fix_epp(self) -> None:
        self.confirm("Perbaiki pemetaan EPP asusd", "Profil Balanced → EPP balance_performance, Quiet → "
                     "balance_power. Performance tidak berubah.", EPP_FIX_CMD,
                     lambda: self.run_sudo("EPP asusd", EPP_FIX_CMD + " && grep _epp /etc/asusd/asusd.ron"))

    @on(Button.Pressed, "#fix-efi")
    def _fix_efi(self) -> None:
        dev = (self.logs or {}).get("efi_device") or efi_device()
        if not dev:
            self.notify("Partisi /boot/efi tidak ditemukan.", severity="warning")
            return
        cmd = EFI_FSCK_CMD.format(dev=dev) + " && findmnt /boot/efi"
        self.confirm("fsck /boot/efi", "Unmount partisi EFI, periksa & bersihkan tanda kotor, mount lagi. "
                     "Pesan 'dirty bit is set… removed' itu normal.", cmd, lambda: self.run_sudo("fsck EFI", cmd))

    # -- power settings (no sudo)

    @on(Button.Pressed, "#prof-balanced, #prof-performance, #prof-battery")
    def _profile(self, event: Button.Pressed) -> None:
        prof = event.button.id.split("-", 1)[1]
        cmds = [["system76-power", "profile", prof]]
        if has("asusctl"):
            cmds.append(["asusctl", "profile", "set", "-a", PROFILE_ASUS[prof]])
        self.run_cmds(f"Profil daya → {prof}", cmds)

    @on(Button.Pressed, "#chg-60, #chg-80, #chg-100")
    def _charge(self, event: Button.Pressed) -> None:
        n = event.button.id.split("-")[1]
        if not has("asusctl"):
            self.notify("asusctl tidak ada; batas charge tidak bisa diatur dari sini.", severity="error")
            return
        self.run_cmds(f"Batas charge → {n}%", [["asusctl", "battery", "limit", n]])

    @on(Button.Pressed, "#gfx-hybrid, #gfx-nvidia, #gfx-integrated")
    def _graphics(self, event: Button.Pressed) -> None:
        mode = event.button.id.split("-")[1]
        notes = {"hybrid": "GPU NVIDIA tidur saat tidak dipakai; aplikasi tetap bisa memakainya lewat offload.",
                 "nvidia": "GPU NVIDIA menyala terus: lebih panas dan boros.",
                 "integrated": "GPU NVIDIA mati total: port yang terhubung ke NVIDIA (sering HDMI) tidak jalan, "
                               "voxtype/CUDA tidak bisa memakai GPU."}
        self.confirm(f"Mode grafis → {mode}", notes[mode] + " Berlaku setelah reboot.",
                     f"system76-power graphics {mode}",
                     lambda: self.run_cmds(f"Mode grafis → {mode} (reboot untuk menerapkan)",
                                           [["system76-power", "graphics", mode]], timeout=120))

    @work(thread=True, group="cmd")
    def run_cmds(self, title: str, cmds: list[list[str]], timeout: float = 30) -> None:
        for cmd in cmds:
            rc, out = run(cmd, timeout=timeout)
            if rc != 0:
                self.call_from_thread(self.notify, f"{title}: gagal ({shlex.join(cmd)}): {out.strip()[:200]}",
                                      severity="error", timeout=10)
                break
        else:
            self.call_from_thread(self.notify, f"{title}: berhasil.")
        self.call_from_thread(self.refresh_fast)

    # -- cleanup

    def on_tabbed_content_tab_activated(self, event: TabbedContent.TabActivated) -> None:
        if event.pane.id == "clean":
            if not self.clean_items and "scan" not in self.busy:
                self.scan_worker()
            self.query_one("#clean-table", DataTable).focus()  # arrow keys pick rows right away
        elif event.pane.id == "history":
            self.query_one("#history-table", DataTable).focus()
        if event.pane.id == "cpu":
            self.tick_live()

    @on(Button.Pressed, "#clean-scan")
    def _scan(self) -> None:
        self.scan_worker()

    @work(thread=True, exclusive=True, group="scan")
    def scan_worker(self) -> None:
        self.call_from_thread(self._flag, "scan", True)
        self.call_from_thread(self.query_one("#clean-summary", Static).update, "Menghitung ukuran… (10–60 detik)")
        docker = self.docker if self.docker is not None else self.probe.docker()
        items = clean.scan_all(docker)
        self.call_from_thread(self._fill_clean, items)
        self.call_from_thread(self._flag, "scan", False)

    def _fill_clean(self, items: list[clean.Item]) -> None:
        table = self.query_one("#clean-table", DataTable)
        table.clear()
        self.clean_items = {}
        kinds = {"cache": "cache", "build": "hasil build", "docker": "docker", "info": "info saja", "sudo": "sudo"}
        total = 0
        for it in items:
            if it.size is not None and it.size < 2**20:
                continue  # hide trivial rows (e.g. a 566 B build cache)
            self.clean_items[it.key] = it
            if it.actionable:
                total += it.size or 0
            act = tilde(("sudo " if it.sudo else "") + (shlex.join(it.command) if it.command else
                                                        "hapus folder" if it.delete_paths else "-"))
            table.add_row(it.label, human(it.size), kinds.get(it.kind, it.kind), act, key=it.key)
        self.query_one("#clean-summary", Static).update(
            Text.assemble(("Bisa dibersihkan dengan aman: ", "bold"), (human(total), "bold green"),
                          ("   ·  pilih baris lalu 'Bersihkan baris terpilih'. Baris 'info saja' tidak dihapus "
                           "oleh tool ini.", "dim")))
        self._show_clean_note()

    @on(DataTable.RowHighlighted, "#clean-table")
    def _show_clean_note(self, event: DataTable.RowHighlighted | None = None) -> None:
        it = self._selected_item()
        note = self.query_one("#clean-note", Static)
        if not it:
            note.update("")
            return
        txt = Text.assemble((it.label, "bold"), f" · {human(it.size)}\n", (it.note or "", "dim"))
        if it.paths:
            txt.append("\n" + tilde("\n".join(it.paths[:3])), style="dim")
        note.update(txt)

    def _selected_item(self) -> clean.Item | None:
        table = self.query_one("#clean-table", DataTable)
        if table.row_count == 0:
            return None
        try:
            key = table.coordinate_to_cell_key(table.cursor_coordinate).row_key.value
        except Exception:
            return None
        return self.clean_items.get(key)

    @on(Button.Pressed, "#clean-run")
    def _clean_run(self) -> None:
        it = self._selected_item()
        if not it:
            self.notify("Pilih baris dulu.", severity="warning")
            return
        if not it.actionable:
            self.notify("Baris ini hanya informasi; hapus manual kalau perlu.", severity="warning")
            return
        if it.sudo:
            cmd = "sudo " + shlex.join(it.command)
            self.confirm(it.label, it.note, cmd, lambda: (self.run_sudo(it.label, cmd), self.scan_worker()))
            return
        what = shlex.join(it.command) if it.command else "hapus: " + ", ".join(it.paths)
        self.confirm(f"Bersihkan: {it.label} ({human(it.size)})", it.note, what, lambda: self.clean_worker(it))

    @work(thread=True, group="cmd")
    def clean_worker(self, it: clean.Item) -> None:
        if it.delete_paths:
            msg = clean.delete_paths(it)
        else:
            rc, out = run(it.command, timeout=600)
            msg = "Selesai." if rc == 0 else f"Gagal (kode {rc}): {out.strip()[-200:]}"
        self.call_from_thread(self.notify, f"{it.label}: {msg}", severity="information" if msg == "Selesai." else "warning")
        self.call_from_thread(self.refresh_fast)
        self.scan_worker()


def summarize_entry(e: dict) -> str:
    d = e.get("data") or {}
    k = e.get("kind")
    if k == "snapshot":
        rate = f" · tulis {d['write_gb_per_day']:.0f} GB/hari" if d.get("write_gb_per_day") else ""
        temp = f" · CPU {d['cpu_temp_c']:.0f}°C" if d.get("cpu_temp_c") is not None else ""
        return (f"baterai {d.get('battery_health_pct')}% · disk {d.get('disk_used_pct')}%{temp}"
                f" · {d.get('profile')}/{d.get('graphics')}{rate}")
    if k == "stress":
        return (f"maks {d.get('max_temp_c')}°C · {d.get('avg_w')} W · {d.get('avg_mhz_late')} MHz · "
                f"90°C dalam {d.get('seconds_to_90c')} dtk" + (f"  ({d['note']})" if d.get("note") else ""))
    if k == "disk":
        t = d.get("tests") or {}
        order = [lbl for lbl, *_ in bench.DISK_TESTS]
        parts = [f"{bench.DISK_SHORT.get(lbl, lbl)} {t[lbl]['mb_s']:.0f}" for lbl in order if t.get(lbl)]
        return " · ".join(parts) + " MB/s" + (f"  ({d['note']})" if d.get("note") else "")
    if k == "smart":
        return (f"aus {d.get('percentage_used')}% · {d.get('tb_written')} TB · media error {d.get('media_errors')} · "
                f"mati tak normal {d.get('unsafe_shutdowns')}")
    return str(d)[:80]
