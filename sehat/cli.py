"""Entry point: `sehat` opens the TUI; subcommands give plain output for scripts."""

from __future__ import annotations

import argparse
import json
import sys

from . import __version__, history
from .collect import Probe

HELP = """\
sehat: cek kesehatan dan performa laptop.

  sehat              buka TUI (tab: Ringkasan, CPU & Suhu, Disk & SSD, Baterai & Daya,
                     Bersih-bersih, Log, Riwayat)
  sehat report       laporan teks + temuan & saran (tanpa TUI)
  sehat json         semua data mentah sebagai JSON
  sehat stress [-s]  tes beban CPU (default 30 detik), hasil disimpan ke riwayat
  sehat disk         tes kecepatan disk cepat (~3,5 GB ditulis), hasil disimpan
  sehat snapshot     simpan ringkasan kondisi sekarang ke riwayat (untuk timer)

Riwayat: ~/.local/share/sehat/history.jsonl (ubah lewat $SEHAT_HOME)
"""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="sehat", description=HELP, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=f"sehat {__version__}")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("report", help="laporan teks")
    sub.add_parser("json", help="data mentah JSON")
    st = sub.add_parser("stress", help="tes beban CPU")
    st.add_argument("-s", "--seconds", type=int, default=30)
    sub.add_parser("disk", help="tes kecepatan disk")
    sub.add_parser("snapshot", help="simpan snapshot ke riwayat")
    args = ap.parse_args(argv)
    probe = Probe()

    if args.cmd is None:
        from .app import SehatApp
        SehatApp(probe).run()
        return 0

    if args.cmd == "report":
        from .report import print_report
        print_report(probe)
        return 0

    if args.cmd == "json":
        data = {"snapshot": probe.snapshot_fast(), "logs": probe.logs(), "docker": probe.docker(),
                "updates": probe.updates(flatpak=False), "smart_last": history.latest("smart")}
        json.dump(data, sys.stdout, indent=2, ensure_ascii=False, default=str)
        print()
        return 0

    if args.cmd == "snapshot":
        snap = probe.snapshot_fast()
        snap["cpu"]["temp_idle_c"] = probe.temp_median()  # one reading catches the start-up burst
        e = history.append("snapshot", history.compact_snapshot(snap, probe.logs()))
        print(f"Tersimpan {e['ts']}")
        return 0

    if args.cmd == "stress":
        from .bench import cpu_stress, stress_verdict
        print(f"Tes beban CPU {args.seconds} detik (Ctrl+C untuk berhenti)…")
        print(f"{'detik':>5} {'suhu':>6} {'MHz':>6} {'watt':>6} {'kipas':>6}")

        def show(s):
            w = f"{s['w']:.1f}" if s["w"] is not None else "?"
            print(f"{s['t']:>5.0f} {s['temp_c']:>5.0f}C {s['mhz']:>6.0f} {w:>6} {s['fan'] or '?':>6}", flush=True)

        try:
            r = cpu_stress(args.seconds, on_sample=show)
        except KeyboardInterrupt:
            print("\nDibatalkan.")
            return 130
        r.pop("samples", None)
        history.append("stress", r)
        print("\n" + stress_verdict(r))
        return 0

    if args.cmd == "disk":
        from .bench import APPROX_WRITE_GB, disk_bench
        print(f"Tes kecepatan disk (menulis ~{APPROX_WRITE_GB} GB, ±1 menit)…")

        def show(label, r):
            if r:
                print(f"  {label:<24} {r['mb_s']:>8.0f} MB/s {r['iops']:>8} IOPS  {r['lat_us'] or 0:>7.0f} µs",
                      flush=True)
            else:
                print(f"  {label:<24} gagal", flush=True)

        try:
            r = disk_bench(on_result=show)
        except RuntimeError as e:
            print(e)
            return 1
        except KeyboardInterrupt:
            print("\nDibatalkan.")
            return 130
        history.append("disk", r)
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
