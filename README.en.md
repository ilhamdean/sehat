<p align="center">
  <img src="docs/banner.png" alt="sehat: check your Linux laptop's health and performance from the terminal" width="100%">
</p>

<p align="center">
  <a href="https://github.com/ilhamdean/sehat/actions/workflows/ci.yml"><img src="https://github.com/ilhamdean/sehat/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/platform-Linux-FCC624?logo=linux&logoColor=black" alt="Linux">
  <img src="https://img.shields.io/badge/TUI-Textual-5A4FCF" alt="Textual">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-3ddc84" alt="MIT"></a>
</p>

<p align="center"><a href="README.md">Bahasa Indonesia</a> · <b>English</b></p>

---

Laptop feeling slow, hot, or short on battery? Type `sehat` ("healthy" in Indonesian). One screen shows the state of your disk, SSD, battery, CPU, RAM, power settings, and system logs. Every problem comes with a plain-language explanation, advice, and the command that fixes it.

> [!NOTE]
> The interface and all messages are in Indonesian. This page explains what each part does.

<p align="center">
  <img src="docs/demo.gif" alt="Demo: moving from Overview to CPU, Disk, Battery & Power, Cleanup, Logs and History" width="100%">
</p>

## Features

<table>
<tr>
<td width="50%" valign="top">

### 🩺 One-screen overview
8 colour-coded status cards and a list of findings, most serious first. Each finding names the cause, the advice, and the fix command.

</td>
<td width="50%" valign="top">

### 🌡️ Live CPU & thermals
Temperature, clock speed, package power and fan graphs, updated every second. A 30 or 60 second stress test shows whether cooling is holding the CPU back.

</td>
</tr>
<tr>
<td valign="top">

### 💾 Disk & SSD
Disk space, TRIM schedule, SSD wear, a remaining-life estimate from your daily write rate, and a CrystalDiskMark-style speed test.

</td>
<td valign="top">

### 🔋 Battery & power
Battery health and its trend. Switch power profile, graphics mode and charge limit with one click.

</td>
</tr>
<tr>
<td valign="top">

### 🧹 Safe cleanup
Build caches, package caches, Rust `target/` folders and unused Docker images. Only data that can be rebuilt is deleted; everything else is listed, never removed.

</td>
<td valign="top">

### 📈 History
Test results and snapshots live in one JSONL file, so every new test is compared with the previous one.

</td>
</tr>
</table>

## Quick start

```bash
sudo apt install pipx smartmontools fio      # smartmontools and fio are optional
pipx install git+https://github.com/ilhamdean/sehat.git
sehat
```

Needs Python 3.11+ and Linux with systemd. The `apt` line is for Debian/Ubuntu/Pop!_OS; use your distro's package manager elsewhere.

## Contents

- [What it checks](#what-it-checks)
- [Installation](#installation)
- [Usage](#usage)
- [CPU stress test](#cpu-stress-test)
- [Disk speed test](#disk-speed-test)
- [Cleanup](#cleanup)
- [History](#history)
- [Finding rules](#finding-rules)
- [Compatibility](#compatibility)
- [Safety](#safety)
- [Development](#development)

## What it checks

| Area | What | Data source |
|---|---|---|
| Disk | Space used, TRIM schedule, data written since boot | `/sys/block`, `systemctl` (fstrim.timer) |
| SSD | Wear, TB written, spare blocks, media errors, unsafe shutdowns, life estimate | `smartctl` (needs sudo; the result is stored) |
| Battery | Health (current vs design capacity), charge limit, status | `/sys/class/power_supply` |
| CPU | Temperature, clock, package power, fans, throttle count | hwmon, RAPL, `thermal_throttle` |
| Power | Power profile, EPP, graphics mode, asusd settings | `system76-power` or `powerprofilesctl`, `/etc/asusd/asusd.ron` |
| GPU | Whether the NVIDIA GPU is asleep or awake, and which apps use it | `runtime_status`. `nvidia-smi` is only called when the GPU is already awake, so it never wakes it up. |
| RAM | Available RAM, swap, memory pressure (PSI) | `/proc/meminfo`, `/proc/pressure` |
| Logs | WiFi crashes, segfaults, OOM, NVMe or filesystem errors, failed services, unclean shutdowns | `journalctl` |
| Updates | Upgradable apt and Flatpak packages | `apt`, `flatpak` |
| Docker | Reclaimable images, containers, volumes and build cache | `docker system df` |

## Installation

With [pipx](https://pipx.pypa.io), so `sehat` gets its own Python environment:

```bash
pipx install git+https://github.com/ilhamdean/sehat.git
```

To hack on it, install an editable clone. Code changes apply without reinstalling:

```bash
git clone https://github.com/ilhamdean/sehat.git
cd sehat
pipx install --editable .
```

To update: `pipx reinstall sehat` (git install) or `git pull` (editable install).

Optional tools. Parts whose tool is missing are skipped without errors.

| Tool | Used for |
|---|---|
| `smartmontools` (`smartctl`) | SSD health data |
| `fio` | Disk speed test |
| `openssl` | Load for the CPU test. Falls back to a Python load when missing. |
| `docker` | Docker summary and cleanup |
| `asusctl` / `asusd` | Charge limit, per-AC/battery power profiles (ASUS laptops) |
| `system76-power` or `powerprofilesctl` | Power profile and graphics mode |
| `nvidia-smi` | NVIDIA GPU details |

## Usage

### Interactive TUI

```bash
sehat
```

| Key | Action |
|---|---|
| `1`–`7` | Switch tab |
| `r` | Reload data |
| `s` | Save a snapshot to history |
| `q` | Quit |
| `Ctrl+P` | Command palette |

| Tab (Indonesian name) | Contents |
|---|---|
| 1 Ringkasan (Overview) | 8 status cards (green ok, blue info, yellow attention, red serious), then the findings with advice and fix commands |
| 2 CPU & Suhu (CPU & Thermals) | Live temperature, clock, power and fan graphs. 30 and 60 second stress test buttons. |
| 3 Disk & SSD | Disk space, TRIM, SMART. Buttons for the disk speed test, SMART check, TRIM now, and daily TRIM. |
| 4 Baterai & Daya (Battery & Power) | Switch power profile, graphics mode and charge limit (the active choice is green). asusd EPP fix and `/boot/efi` fsck buttons. |
| 5 Bersih-bersih (Cleanup) | What can be removed and how big it is. Pick a row with the arrow keys, then clean it. |
| 6 Log (Logs) | WiFi crashes, segfaults, failed services, and boot history |
| 7 Riwayat (History) | Every stored snapshot, stress test, disk test and SMART result |

Slow data (logs, Docker, updates) loads in the background, so the screen is usable right away.

<details>
<summary><b>Screenshot of every tab</b></summary>

**Overview**

![Overview tab](docs/screenshots/ringkasan.png)

**CPU & Thermals**

![CPU tab](docs/screenshots/cpu.png)

**Disk & SSD**

![Disk tab](docs/screenshots/disk.png)

**Battery & Power**

![Battery & Power tab](docs/screenshots/daya.png)

**Cleanup**

![Cleanup tab](docs/screenshots/bersih.png)

**History**

![History tab](docs/screenshots/riwayat.png)

</details>

### CLI commands

```bash
sehat report            # text report: status + findings & advice
sehat json              # all raw data as JSON (snapshot, logs, docker, updates, smart_last)
sehat stress            # 30 second CPU stress test
sehat stress -s 60      # 60 second CPU stress test
sehat disk              # disk speed test (writes ~3.5 GB)
sehat snapshot          # save a summary of the current state to history
sehat --version
```

Pulling one number out of the JSON:

```bash
sehat json | jq '.snapshot.battery.health_pct'
```

## CPU stress test

Loads every CPU thread (`openssl speed -multi`) for 30 or 60 seconds while recording temperature, clock, power and fan speed every second, followed by a 10 second cool-down. The load runs in its own process group and is always killed at the end, including when you press Stop or `Ctrl+C`.

The result reports:

- the maximum temperature and how many seconds it took to pass 90°C;
- average power and average clock in the second half of the test (after the initial boost);
- the number of throttle events during the test;
- a one-sentence verdict. The TUI also compares it with the previous run.

How to read it: if the CPU passes 90°C while drawing less than 60 W, cooling is what holds performance back (dusty fans or dried thermal paste), not the CPU.

## Disk speed test

Six `fio` tests, similar to CrystalDiskMark: sequential 1M Q8, random 4K Q32T4 and random 4K Q1, each read and write. A 1 GB test file is created in `~/.cache/sehat/` and deleted at the end, also when the test is cancelled.

One run writes about 3.5 GB, so don't run it too often on a QLC SSD. It needs at least 8 GiB free. Results are less accurate while builds or downloads are running.

If sequential writes are much slower than random writes, the SLC cache is probably full or TRIM hasn't run for a while. Run TRIM from tab 3, wait a few minutes, and test again.

## Cleanup

Tab 5 scans caches and build output:

| Kind | Examples | Action |
|---|---|---|
| cache | Go build cache, npm, pnpm store, pip, conda, thumbnails, trash | Removed with each tool's own command (`go clean -cache`, `pnpm store prune`, and so on) |
| build | Rust `target/` folders ≥ 200 MB | Folder deleted. Refused while a process is running inside that project. |
| docker | Build cache, unused images | `docker builder prune -a -f`, `docker image prune -a -f` |
| sudo | System journal | `journalctl --vacuum-size=200M` in the real terminal |
| info only | Docker volumes, stopped containers, HuggingFace models, Playwright browsers, Flatpak, Steam, large files in Downloads | Listed only, never deleted by this tool |

`target/` folders are searched in `~/Dev`, `~/Project`, `~/Projects`, `~/projects`, `~/code`, `~/src`, `~/repos` and `~/workspace`. To use other folders, set `SEHAT_DEV_ROOTS` to a colon-separated list, e.g. `SEHAT_DEV_ROOTS=~/work:~/oss sehat`.

Every cleanup asks for confirmation first and shows the command it will run.

## History

Everything is stored in `~/.local/share/sehat/history.jsonl`, one JSON object per line. Set `SEHAT_HOME` to move it.

```json
{"ts": "2026-12-09T10:18:19+08:00", "kind": "snapshot", "data": {"battery_health_pct": 55.7, "disk_used_pct": 51.9, "...": "..."}}
```

| `kind` | Contents |
|---|---|
| `snapshot` | State summary: battery health, disk used, idle CPU temperature, power profile, daily write rate, WiFi crashes |
| `stress` | CPU stress test result |
| `disk` | Disk speed test result |
| `smart` | SMART check result |

History drives the comparisons with previous tests, the battery health trend, and the SSD life estimate. The TUI saves a snapshot automatically when the last one is older than 20 hours. Entries with a `source` field are manual measurements kept as baselines.

To save a snapshot every day even when you rarely open `sehat`, add a systemd user timer:

```ini
# ~/.config/systemd/user/sehat-snapshot.service
[Unit]
Description=sehat: daily snapshot

[Service]
Type=oneshot
ExecStart=%h/.local/bin/sehat snapshot
```

```ini
# ~/.config/systemd/user/sehat-snapshot.timer
[Unit]
Description=sehat: daily snapshot

[Timer]
OnCalendar=daily
Persistent=true

[Install]
WantedBy=timers.target
```

```bash
systemctl --user daemon-reload
systemctl --user enable --now sehat-snapshot.timer
```

## Finding rules

Findings are sorted by severity: red (serious), yellow (attention), blue (info), green (ok).

| Area | Yellow | Red |
|---|---|---|
| Disk | ≥ 80% used, or the TRIM timer is off | ≥ 90% used |
| SSD | Wear ≥ 70%, spare ≤ threshold + 10, or estimated life < 18 months | Wear ≥ 90%, media errors, a critical warning, or spare ≤ threshold |
| Battery | Health < 60% (info below 80%) | |
| CPU | Idle temperature ≥ 70°C (median over a few seconds, load < 1), or the last stress test reached ≥ 90°C below 60 W | |
| Power | asusd maps the Balanced profile to Performance EPP | |
| RAM | Available < 10%, memory PSI > 5, or swap > 50% used | |
| WiFi | ≥ 10 crashes in 7 days (info when fewer), or the WiFi watchdog failed to recover | |
| Logs | A failed service, OOM kills, or unclean shutdowns in the log | |

Also reported as info: weekly TRIM, SMART never checked or older than 30 days, more unsafe shutdowns since the last check, charge limit above 80% while always plugged in, Performance profile, NVIDIA graphics mode, a GPU kept awake by an app, compiler crashes, a dirty `/boot/efi`, more than 10 GB reclaimable in Docker, and more than 5 GB of unused Docker volumes.

The SSD life estimate uses the latest wear percentage, TB written, and the write rate since boot. The rate is only used after 2 hours of uptime, because the numbers right after boot are noisy.

## Compatibility

| Part | Status |
|---|---|
| Intel + NVIDIA, ASUS TUF Gaming F15, Pop!_OS 24.04 | ✅ Used daily and tested |
| AMD CPU temperature (`k10temp`, `zenpower`) | 🟡 Supported, not yet tested on real hardware |
| ThinkPad, Dell, HP, Mac fans (`thinkpad`, `dell_smm`, `hp`, `applesmc`) | 🟡 Supported, not yet tested on real hardware |
| CPU throttle count | Intel only (`thermal_throttle`) |
| CPU power | When RAPL is available (`/sys/class/powercap/intel-rapl:0`) |
| SMART | NVMe SSDs only |
| WiFi crashes per day | Needs a watchdog service logging to the journal with the tag `mt7921-watchdog`. Without it, the Logs tab still counts `chip reset failed` kernel messages (MediaTek mt7921 WiFi driver). |

Another laptop? [Open an issue](https://github.com/ilhamdean/sehat/issues/new/choose) with the output of `/sys/class/hwmon/*/name` so support can be added.

## Safety

- Data collection only reads. Nothing changes until you press a button.
- Stress tests, disk tests, graphics mode changes, cleanup, and every sudo action ask for confirmation first and show the command they will run.
- Power profile and charge limit switch immediately without confirmation, because another click undoes them.
- Root actions (SMART check, TRIM, EPP fix, fsck, journal vacuum) run through `sudo` in the real terminal. You type the password into `sudo` itself, never into this tool.
- Graphics mode changes take effect after a reboot.
- Cleanup only deletes data that can be rebuilt. See [Cleanup](#cleanup).

## Development

```bash
git clone https://github.com/ilhamdean/sehat.git
cd sehat
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/python -m pytest -q
```

Tests touch no hardware and need no sudo. The TUI is tested headless with Textual's Pilot and a fake probe (`tests/fixtures.py`).

| File | Contents |
|---|---|
| `sehat/collect.py` | Read-only data collectors and command-output parsers |
| `sehat/insights.py` | Every finding rule and piece of advice |
| `sehat/bench.py` | CPU stress test and disk test |
| `sehat/clean.py` | Cleanup scan and actions |
| `sehat/history.py` | JSONL history |
| `sehat/report.py` | Text report |
| `sehat/cli.py` | CLI commands |
| `sehat/app.py` | Interactive TUI (Textual) |

See [CONTRIBUTING.md](CONTRIBUTING.md) for contributing (Indonesian), [CHANGELOG.md](CHANGELOG.md) for changes, and [AGENTS.md](AGENTS.md) for notes aimed at AI coding agents.

## License

[MIT](LICENSE) © 2026 Ilham Dean Abdillah
