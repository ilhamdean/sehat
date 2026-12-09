# sehat — agent notes

Laptop health and performance checker for Linux, built and tested on an ASUS TUF F15 (Intel + NVIDIA, Pop!_OS 24.04). Python 3.11+, Textual TUI + argparse CLI. All user-facing text is Indonesian; code, comments and AGENTS.md are English. Public repo: README.md (Indonesian) and README.en.md must stay in sync.

## Layout
- `sehat/util.py`: `run()` never raises (127 missing, 124 timeout), size/duration formatting.
- `sehat/collect.py`: read-only collectors. Pure `parse_*` functions are unit-tested; `Probe` groups the collectors so tests inject `tests/fixtures.FakeProbe`.
- `sehat/insights.py`: `analyze()` turns a snapshot (+ logs, docker, history) into sorted `Finding`s. Every rule lives here, not in the UI.
- `sehat/bench.py`: CPU stress (openssl in its own process group, killed with `os.killpg`) and fio disk test.
- `sehat/clean.py`: cleanup scan. Only regenerable data is actionable.
- `sehat/history.py`: JSONL at `$SEHAT_HOME` or `~/.local/share/sehat/history.jsonl`; kinds `snapshot`, `stress`, `disk`, `smart`.
- `sehat/report.py`, `sehat/cli.py`, `sehat/app.py`: text report, CLI entry point, TUI.

## Rules
- Collectors only read. Never wake the NVIDIA GPU: query `nvidia-smi` only when `runtime_status` is already `active`.
- Cleanup actions touch regenerable data only (build caches, package caches, Rust `target/`, unused Docker images and build cache). Docker volumes, stopped containers, models, Flatpak and Steam stay `info` rows: list them, never delete them. Refuse to delete a path a running process has as cwd.
- Anything needing root goes through `App.suspend()` + `sudo` in the real terminal (`run_sudo`). Never store or pipe a password.
- Stress test, disk test, graphics mode, cleanup and every sudo action go through `ConfirmScreen` first. Power profile and charge limit apply directly, because one more click reverts them.
- Disk test writes ~3.5 GB (QLC SSD): keep `--io_size` caps on write tests and unlink the test file in `finally`.
- Idle-temperature findings use a median (`cpu.temp_idle_c`), never one reading.
- Hardware lookups must degrade to `None`, never raise: CPU temperature tries `CPU_TEMP_DRIVERS` in order, fans try `FAN_DRIVERS` then any non-GPU hwmon with `fan1_input`. A missing tool means a skipped section, not an error.
- No personal paths or project names in code, tests, screenshots or the demo GIF. Cleanup roots come from `clean.dev_roots()` (`$SEHAT_DEV_ROOTS`).
- History entries are append-only. Entries with `source` were measured by hand and are kept as baselines.
- Do not invent thresholds without a reason in a comment; laptop-specific facts (48 W thermal limit, asusd EPP override) come from measurements on this machine.

## Commands
- Tests: `.venv/bin/python -m pytest -q` (no hardware, no sudo; the app tests run Textual's Pilot headless).
- Installed globally with `pipx install --editable .`, so source edits apply right away.
- Headless TUI smoke run against the real machine: `app.run_test()` with `collect.Probe()`, then press `1`–`7`.
- README visuals live in `docs/` (banner, social preview, demo GIF, per-tab screenshots). Re-shoot them from real data with `export_screenshot()` frames, filtering `build` cleanup rows out.
