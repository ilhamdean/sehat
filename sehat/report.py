"""Plain terminal report (`sehat report`) built with Rich. Shares rules with the TUI."""

from __future__ import annotations

from rich.console import Console, Group
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from . import history
from .insights import LEVEL_ICON, LEVEL_LABEL, LEVEL_STYLE, Finding, analyze
from .util import num, val, duration, human


def status_rows(snap: dict, smart: dict | None) -> list[tuple[str, str]]:
    s, c, p, g, m, b, d = (snap.get(k) or {} for k in ("system", "cpu", "power", "gpu", "memory", "battery", "disk"))
    root = d.get("root") or {}
    rows = [
        ("Laptop", f"{val(s.get('model'))} · BIOS {val(s.get('bios'))}"),
        ("Sistem", f"{val(s.get('os'))} · kernel {val(s.get('kernel'))} · nyala {duration(s.get('uptime_s'))}"),
        ("CPU", f"{num(c.get('temp_c'))}°C · {num(c.get('mhz'))} MHz · kipas {val(c.get('fan_cpu'))} rpm · "
                f"governor {val(c.get('governor'))} / EPP {val(c.get('epp'))}"),
        ("Daya", f"profil {val(p.get('profile'))} · grafis {val(p.get('graphics'))} · "
                 f"{'dicolok' if p.get('on_ac') else 'baterai'}"),
        ("GPU", f"{g.get('runtime_status', 'tidak ada')}"
                + (f" · {g.get('power_w'):.0f} W · dipakai {', '.join(g.get('compute_apps') or []) or '-'}"
                   if g.get("power_w") is not None else "")),
        ("RAM", f"{human(m.get('available'))} tersedia dari {human(m.get('total'))}"),
        ("Baterai", f"kesehatan {val(b.get('health_pct'))}% · terisi {val(b.get('capacity_pct'))}% · "
                    f"batas {val(b.get('charge_limit'))}% · {val(b.get('status'))}" if b.get("present") else "tidak ada"),
        ("Disk", f"{num(root.get('pct'))}% terpakai · sisa {human(root.get('free'))} · {val(d.get('model'))} "
                 f"{num(d.get('temp_c'))}°C · TRIM {val((d.get('trim') or {}).get('schedule'))}"),
    ]
    if smart:
        sd = smart.get("data") or {}
        rows.append(("SSD (SMART)", f"aus {sd.get('percentage_used')}% · {sd.get('tb_written')} TB ditulis · "
                                    f"media error {sd.get('media_errors')} · cek {smart['ts'][:10]}"))
    return rows


def finding_text(f: Finding) -> Table:
    """One finding as a 2-column grid so wrapped lines keep a hanging indent."""
    body = Text()
    body.append(f"[{f.area}] ", style="bold")
    body.append(f.title, style=LEVEL_STYLE[f.level])
    if f.detail:
        body.append(f"\n{f.detail}", style="dim")
    if f.advice:
        body.append(f"\n→ {f.advice}")
    if f.command:
        body.append(f"\n$ {f.command}", style="bold magenta")
    g = Table.grid(padding=(0, 1))
    g.add_column(width=1, no_wrap=True)
    g.add_column(ratio=1)
    g.add_row(Text(LEVEL_ICON[f.level], style=LEVEL_STYLE[f.level]), body)
    return g


def gather(probe, slow: bool = True) -> tuple[dict, dict | None, dict | None, dict | None, list[Finding]]:
    snap = probe.snapshot_fast()
    snap["cpu"]["temp_idle_c"] = probe.temp_median()
    logs = probe.logs() if slow else None
    docker = probe.docker() if slow else None
    upd = probe.updates(flatpak=False) if slow else None
    findings = analyze(snap, logs, docker, upd,
                       smart_history=history.load("smart"),
                       stress_last=history.latest("stress"),
                       battery_history=history.load("snapshot"))
    return snap, logs, docker, upd, findings


def print_report(probe, console: Console | None = None, slow: bool = True) -> list[Finding]:
    console = console or Console()
    with console.status("Mengumpulkan data…"):
        snap, logs, docker, upd, findings = gather(probe, slow)
    tbl = Table.grid(padding=(0, 2))
    tbl.add_column(style="bold cyan", no_wrap=True)
    tbl.add_column()
    for k, v in status_rows(snap, history.latest("smart")):
        tbl.add_row(k, v)
    console.print(Panel(tbl, title="[b]sehat[/b] · kondisi laptop", border_style="cyan"))
    shown = [f for f in findings if f.level != "ok"]
    ok = [f for f in findings if f.level == "ok"]
    body = Group(*[finding_text(f) for f in shown]) if shown else Text("Tidak ada masalah. ✔", style="green")
    console.print(Panel(body, title=f"Temuan & saran ({len(shown)})", border_style="yellow"))
    if ok:
        console.print(Text("✔ " + " · ".join(f.title for f in ok), style="green"))
    return findings
