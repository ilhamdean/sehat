# sehat — agent notes

Laptop health and performance checker for one machine (ASUS TUF F15, Pop!_OS 24.04). Python 3.12, Textual TUI + argparse CLI. All user-facing text is Indonesian; code and comments are English.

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
- Mutating actions (stress test, disk test, power changes, cleanup) always go through `ConfirmScreen` first.
- Disk test writes ~3.5 GB (QLC SSD): keep `--io_size` caps on write tests and unlink the test file in `finally`.
- Idle-temperature findings use a median (`cpu.temp_idle_c`), never one reading.
- History entries are append-only. Entries with `source` were measured by hand and are kept as baselines.
- Do not invent thresholds without a reason in a comment; laptop-specific facts (48 W thermal limit, asusd EPP override) come from measurements on this machine.

## Commands
- Tests: `.venv/bin/python -m pytest -q` (no hardware, no sudo; the app tests run Textual's Pilot headless).
- Installed globally with `pipx install --editable .`, so source edits apply right away.
- Headless TUI smoke run against the real machine: `app.run_test()` with `collect.Probe()`, then press `1`–`7`.
