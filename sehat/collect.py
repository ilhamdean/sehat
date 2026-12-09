"""Read-only data collection from sysfs, /proc and a few CLIs.

Everything here is safe to call at any time: no writes, no sudo.
Fast collectors (sysfs/proc, < 1 s total) feed the overview; slow ones
(journal, docker, package updates) run in background workers.
Parsers are separate functions so they can be unit-tested.
"""

from __future__ import annotations

import glob
import json
import os
import re
import shutil
import time
from datetime import datetime
from pathlib import Path

from .util import has, hwmon, hwmon_any, hwmon_with, parse_docker_size, read, read_int, run

# ---------------------------------------------------------------- parsers


def parse_kv(text: str, sep: str = "=") -> dict[str, str]:
    out: dict[str, str] = {}
    for line in text.splitlines():
        if sep in line:
            k, v = line.split(sep, 1)
            out[k.strip()] = v.strip()
    return out


def parse_s76_profile(text: str) -> str | None:
    m = re.search(r"Power Profile:\s*(\w+)", text)
    return m.group(1) if m else None


def parse_asusd_ron(text: str) -> dict[str, str]:
    """Flat `key: Value,` pairs from /etc/asusd/asusd.ron (top level only)."""
    out: dict[str, str] = {}
    for m in re.finditer(r"^\s{4}(\w+):\s*([\w\"]+),\s*$", text, re.M):
        out[m.group(1)] = m.group(2).strip('"')
    return out


def parse_meminfo(text: str) -> dict[str, int]:
    out: dict[str, int] = {}
    for line in text.splitlines():
        m = re.match(r"(\w+):\s+(\d+)", line)
        if m:
            out[m.group(1)] = int(m.group(2)) * 1024
    return out


def parse_psi(text: str | None) -> float | None:
    if not text:
        return None
    m = re.search(r"some avg10=[\d.]+ avg60=[\d.]+ avg300=([\d.]+)", text)
    return float(m.group(1)) if m else None


def parse_smartctl_json(text: str) -> dict | None:
    """Summary of `smartctl -j -a /dev/nvmeX` (NVMe health log)."""
    try:
        d = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return None
    log = d.get("nvme_smart_health_information_log")
    if not log:
        return None
    duw = log.get("data_units_written")
    return {
        "model": d.get("model_name"),
        "critical_warning": log.get("critical_warning"),
        "temperature_c": log.get("temperature"),
        "available_spare": log.get("available_spare"),
        "available_spare_threshold": log.get("available_spare_threshold"),
        "percentage_used": log.get("percentage_used"),
        "data_units_written": duw,
        "tb_written": round(duw * 512_000 / 1e12, 2) if duw is not None else None,
        "power_on_hours": log.get("power_on_hours"),
        "unsafe_shutdowns": log.get("unsafe_shutdowns"),
        "media_errors": log.get("media_errors"),
        "error_log_entries": log.get("num_err_log_entries"),
        "warning_temp_minutes": log.get("warning_temp_time"),
        "critical_temp_minutes": log.get("critical_comp_time"),
    }


def parse_timer_schedule(calendar: str | None) -> str:
    if not calendar:
        return "?"
    m = re.search(r"OnCalendar=([^;]+?)\s*;", calendar)
    spec = m.group(1).strip() if m else calendar
    if spec in ("*-*-* 00:00:00", "daily"):
        return "harian"
    if re.fullmatch(r"Mon \*-\*-\* 00:00:00|weekly", spec):
        return "mingguan"
    return spec


_ISO_DAY = re.compile(r"^(\d{4}-\d{2}-\d{2})T")


def parse_wifi_watchdog(text: str) -> dict:
    per_day: dict[str, int] = {}
    failed = 0
    for line in text.splitlines():
        m = _ISO_DAY.match(line)
        if not m:
            continue
        if "running recovery" in line:
            per_day[m.group(1)] = per_day.get(m.group(1), 0) + 1
        elif "FAIL" in line:
            failed += 1
    return {"per_day": per_day, "total": sum(per_day.values()), "failed": failed}


def parse_kernel_log(text: str) -> dict:
    counts = {"oom": 0, "segfault": 0, "wifi_chip_reset": 0, "nvme_error": 0,
              "fs_error": 0, "fat_dirty": 0}
    segv: dict[str, int] = {}
    for line in text.splitlines():
        low = line.lower()
        if "out of memory" in low or "oom-kill" in low:
            counts["oom"] += 1
        if " segfault at " in line:
            counts["segfault"] += 1
            # prefer the binary name ("... in rustc[...]"): thread names may contain spaces
            m = re.search(r" in ([^\[\s]+)\[", line) or re.search(r"kernel: (\S+?)\[\d+\]: segfault", line)
            if m:
                segv[m.group(1)] = segv.get(m.group(1), 0) + 1
        if "chip reset failed" in line:
            counts["wifi_chip_reset"] += 1
        if re.search(r"nvme\S* .*(timeout|i/o error|reset controller)", low):
            counts["nvme_error"] += 1
        if "ext4-fs error" in low or re.search(r"\bi/o error\b", low):
            counts["fs_error"] += 1
        if "not properly unmounted" in low:
            counts["fat_dirty"] += 1
    return {**counts, "segfault_by_proc": segv}


_DT = r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})"


def parse_list_boots(text: str) -> list[dict]:
    boots = []
    for line in text.splitlines():
        m = re.match(r"\s*(-?\d+)\s+\w{32}\s+\w{3} " + _DT + r".*?\w{3} " + _DT, line)
        if m:
            boots.append({"idx": int(m.group(1)), "first": m.group(2), "last": m.group(3)})
    return boots


# ------------------------------------------------------------- collectors


CPU_TEMP_DRIVERS = ("coretemp", "k10temp", "zenpower")  # Intel, AMD, AMD (out-of-tree driver)
FAN_DRIVERS = ("asus", "thinkpad", "dell_smm", "hp", "applesmc")


def _cpu_hwmon() -> Path | None:
    return hwmon_any(CPU_TEMP_DRIVERS)


def _fan_hwmon() -> Path | None:
    return hwmon_any(FAN_DRIVERS) or hwmon_with("fan1_input")


def sensors() -> dict:
    """Cheap live readings, sampled every second by the monitor and stress test."""
    ct = _cpu_hwmon()
    asus = _fan_hwmon()
    freqs = [read_int(p) for p in glob.glob("/sys/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_cur_freq")]
    freqs = [f for f in freqs if f]
    core_thr = [read_int(p) or 0 for p in glob.glob("/sys/devices/system/cpu/cpu[0-9]*/thermal_throttle/core_throttle_count")]
    return {
        "t": time.monotonic(),
        "temp_c": (read_int(ct / "temp1_input") or 0) / 1000 if ct else None,
        "mhz": sum(freqs) / len(freqs) / 1000 if freqs else None,
        "fan_cpu": read_int(asus / "fan1_input") if asus else None,
        "fan_gpu": read_int(asus / "fan2_input") if asus else None,
        "energy_uj": read_int("/sys/class/powercap/intel-rapl:0/energy_uj"),
        "energy_max": read_int("/sys/class/powercap/intel-rapl:0/max_energy_range_uj"),
        "pkg_throttle": read_int("/sys/devices/system/cpu/cpu0/thermal_throttle/package_throttle_count"),
        "core_throttle": sum(core_thr) if core_thr else None,
    }


def temp_median(samples: int = 5, interval: float = 0.4) -> float | None:
    """Median CPU temperature over a couple of seconds (filters short bursts)."""
    vals = []
    for i in range(samples):
        if i:
            time.sleep(interval)
        t = sensors()["temp_c"]
        if t is not None:
            vals.append(t)
    return sorted(vals)[len(vals) // 2] if vals else None


def watts(a: dict, b: dict) -> float | None:
    """Package power between two sensor samples (RAPL), handling wrap-around."""
    if a.get("energy_uj") is None or b.get("energy_uj") is None:
        return None
    dt = b["t"] - a["t"]
    if dt <= 0:
        return None
    de = b["energy_uj"] - a["energy_uj"]
    if de < 0:
        de += a.get("energy_max") or 0
    return de / dt / 1e6


def system() -> dict:
    dmi = Path("/sys/class/dmi/id")
    cpu_model = None
    cpuinfo = read("/proc/cpuinfo") or ""
    m = re.search(r"model name\s*:\s*(.+)", cpuinfo)
    if m:
        cpu_model = m.group(1).strip()
    os_name = None
    osr = read("/etc/os-release") or ""
    m = re.search(r'PRETTY_NAME="([^"]+)"', osr)
    if m:
        os_name = m.group(1)
    up = read("/proc/uptime")
    mem = parse_meminfo(read("/proc/meminfo") or "")
    return {
        "vendor": read(dmi / "sys_vendor"),
        "model": read(dmi / "product_name"),
        "bios": read(dmi / "bios_version"),
        "bios_date": read(dmi / "bios_date"),
        "cpu": cpu_model,
        "threads": os.cpu_count(),
        "ram_bytes": mem.get("MemTotal"),
        "kernel": os.uname().release,
        "os": os_name,
        "uptime_s": float(up.split()[0]) if up else None,
        "load": list(os.getloadavg()),
    }


def cpu() -> dict:
    ct = _cpu_hwmon()
    s = sensors()
    return {
        **{k: s[k] for k in ("temp_c", "mhz", "fan_cpu", "fan_gpu", "pkg_throttle", "core_throttle")},
        "temp_max_c": (read_int(ct / "temp1_max") or 0) / 1000 if ct else None,
        "governor": read("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor"),
        "epp": read("/sys/devices/system/cpu/cpu0/cpufreq/energy_performance_preference"),
        "max_mhz": (read_int("/sys/devices/system/cpu/cpu0/cpufreq/cpuinfo_max_freq") or 0) / 1000 or None,
    }


def _on_ac() -> bool | None:
    for d in Path("/sys/class/power_supply").glob("*"):
        if read(d / "type") == "Mains":
            v = read_int(d / "online")
            if v is not None:
                return v == 1
    return None


def _battery_dir() -> Path | None:
    for d in sorted(Path("/sys/class/power_supply").glob("*")):
        if read(d / "type") == "Battery" and read(d / "scope") != "Device":
            return d
    return None


def power() -> dict:
    out: dict = {"on_ac": _on_ac(), "platform_profile": read("/sys/firmware/acpi/platform_profile")}
    if has("system76-power"):
        _, t = run(["system76-power", "profile"], timeout=5)
        out["profile"] = parse_s76_profile(t)
        rc, t = run(["system76-power", "graphics"], timeout=5)
        out["graphics"] = t.strip().splitlines()[-1] if rc == 0 and t.strip() else None
    elif has("powerprofilesctl"):
        _, t = run(["powerprofilesctl", "get"], timeout=5)
        out["profile"] = t.strip() or None
    ron = read("/etc/asusd/asusd.ron")
    if ron:
        a = parse_asusd_ron(ron)
        out["asusd"] = {
            "on_ac": a.get("platform_profile_on_ac"),
            "on_battery": a.get("platform_profile_on_battery"),
            "epp_quiet": a.get("profile_quiet_epp"),
            "epp_balanced": a.get("profile_balanced_epp"),
            "epp_performance": a.get("profile_performance_epp"),
        }
    b = _battery_dir()
    out["charge_limit"] = read_int(b / "charge_control_end_threshold") if b else None
    return out


def gpu() -> dict:
    """dGPU state without waking it: query nvidia-smi only if already active."""
    for dev in Path("/sys/bus/pci/devices").glob("*"):
        if read(dev / "vendor") != "0x10de" or not (read(dev / "class") or "").startswith("0x03"):
            continue
        status = read(dev / "power" / "runtime_status")
        out: dict = {"present": True, "runtime_status": status, "pci": dev.name}
        if status == "active" and has("nvidia-smi"):
            rc, t = run(["nvidia-smi", "--query-gpu=name,temperature.gpu,power.draw,pstate,memory.used",
                         "--format=csv,noheader,nounits"], timeout=8)
            if rc == 0 and t.strip():
                parts = [p.strip() for p in t.strip().splitlines()[0].split(",")]
                if len(parts) >= 5:
                    out.update(name=parts[0], temp_c=_num(parts[1]), power_w=_num(parts[2]),
                               pstate=parts[3], mem_used_mib=_num(parts[4]))
            rc, t = run(["nvidia-smi", "--query-compute-apps=process_name", "--format=csv,noheader"], timeout=8)
            out["compute_apps"] = [Path(x.strip()).name for x in t.splitlines() if x.strip()] if rc == 0 else []
        return out
    return {"present": False}


def _num(s: str) -> float | None:
    try:
        return float(s)
    except ValueError:
        return None


def memory() -> dict:
    mi = parse_meminfo(read("/proc/meminfo") or "")
    return {
        "total": mi.get("MemTotal"),
        "available": mi.get("MemAvailable"),
        "swap_total": mi.get("SwapTotal"),
        "swap_free": mi.get("SwapFree"),
        "psi_mem_avg300": parse_psi(read("/proc/pressure/memory")),
        "psi_io_avg300": parse_psi(read("/proc/pressure/io")),
        "psi_cpu_avg300": parse_psi(read("/proc/pressure/cpu")),
    }


def battery() -> dict:
    b = _battery_dir()
    if not b:
        return {"present": False}
    full = read_int(b / "charge_full") or read_int(b / "energy_full")
    design = read_int(b / "charge_full_design") or read_int(b / "energy_full_design")
    pw = read_int(b / "power_now")
    if pw is None:
        cur, volt = read_int(b / "current_now"), read_int(b / "voltage_now")
        pw = cur * volt / 1e6 if cur is not None and volt is not None else None
    cycles = read_int(b / "cycle_count")
    return {
        "present": True,
        "name": b.name,
        "model": read(b / "model_name"),
        "health_pct": round(full / design * 100, 1) if full and design else None,
        "capacity_pct": read_int(b / "capacity"),
        "status": read(b / "status"),
        "cycles": cycles if cycles else None,
        "power_w": round(pw / 1e6, 1) if pw else None,
        "charge_limit": read_int(b / "charge_control_end_threshold"),
    }


def _root_block() -> tuple[str | None, str | None]:
    """(partition, whole-disk) block names for the root filesystem."""
    for line in (read("/proc/self/mounts") or "").splitlines():
        parts = line.split()
        if len(parts) > 1 and parts[1] == "/" and parts[0].startswith("/dev/"):
            part = os.path.basename(os.path.realpath(parts[0]))
            sysp = Path("/sys/class/block") / part
            if (sysp / "partition").exists():
                return part, sysp.resolve().parent.name
            return part, part
    return None, None


def disk() -> dict:
    du = shutil.disk_usage("/")
    part, blk = _root_block()
    out: dict = {
        "root": {"total": du.total, "used": du.used, "free": du.free,
                 "pct": round(du.used / du.total * 100, 1)},
        "partition": part, "block": blk,
    }
    if blk:
        bp = Path("/sys/block") / blk
        out["model"] = read(bp / "device" / "model")
        out["rotational"] = read_int(bp / "queue" / "rotational") == 1
        stat = (read(bp / "stat") or "").split()
        if len(stat) > 6:
            out["written_since_boot"] = int(stat[6]) * 512
            out["read_since_boot"] = int(stat[2]) * 512
        if blk.startswith("nvme"):
            out["smart_device"] = "/dev/" + re.sub(r"n\d+$", "", blk)
    nv = hwmon("nvme")
    out["temp_c"] = (read_int(nv / "temp1_input") or 0) / 1000 if nv else None
    out["trim"] = trim_status()
    return out


def trim_status() -> dict:
    rc, t = run(["systemctl", "show", "fstrim.timer", "-p", "UnitFileState", "-p", "ActiveState",
                 "-p", "LastTriggerUSec", "-p", "NextElapseUSecRealtime", "-p", "TimersCalendar"], timeout=5)
    kv = parse_kv(t) if rc == 0 else {}
    return {
        "enabled": kv.get("UnitFileState") == "enabled" and kv.get("ActiveState") == "active",
        "schedule": parse_timer_schedule(kv.get("TimersCalendar")),
        "last": kv.get("LastTriggerUSec") or None,
        "next": kv.get("NextElapseUSecRealtime") or None,
    }


# ----------------------------------------------------------- slow collectors


def efi_device() -> str | None:
    """Block device mounted at /boot/efi (e.g. /dev/nvme0n1p1), or None."""
    rc, t = run(["findmnt", "-no", "SOURCE", "/boot/efi"], timeout=5)
    t = t.strip()
    return t if rc == 0 and t.startswith("/dev/") else None


def logs(days: int = 7) -> dict:
    out: dict = {"days": days}
    _, t = run(["journalctl", "--list-boots", "--no-pager"], timeout=15)
    boots = parse_list_boots(t)
    out["journal_since"] = boots[0]["first"] if boots else None
    unclean = []
    for b in boots[-15:]:
        if b["idx"] == 0:
            continue
        _, last = run(["journalctl", "-b", str(b["idx"]), "-n", "1", "-o", "cat", "--no-pager"], timeout=10)
        if "Journal stopped" not in last:
            unclean.append(b["last"])
    out["boots"] = len(boots)
    out["unclean_shutdowns"] = unclean
    # `-k` implies `-b` (current boot only); match the kernel transport to span all boots.
    _, t = run(["journalctl", "_TRANSPORT=kernel", "--since", f"{days} days ago", "-o", "short-iso", "--no-pager"],
               timeout=60)
    out["kernel"] = parse_kernel_log(t)
    _, t = run(["journalctl", "-k", "-b", "0", "-o", "cat", "--no-pager"], timeout=30)
    out["efi_dirty_this_boot"] = "not properly unmounted" in t
    out["efi_device"] = efi_device()
    _, t = run(["journalctl", "-t", "mt7921-watchdog", "--since", "30 days ago", "-o", "short-iso", "--no-pager"],
               timeout=30)
    out["wifi"] = parse_wifi_watchdog(t)
    failed = []
    for extra in ([], ["--user"]):
        rc, t = run(["systemctl", *extra, "--failed", "--plain", "--no-legend", "--no-pager"], timeout=10)
        failed += [ln.split()[0] for ln in t.splitlines() if ln.strip()] if rc == 0 else []
    out["failed_units"] = failed
    _, t = run(["journalctl", "--disk-usage"], timeout=10)
    m = re.search(r"take up ([\d.]+[KMGT]?)", t)
    out["journal_size"] = m.group(1) if m else None
    return out


def updates(flatpak: bool = True) -> dict:
    out: dict = {}
    if has("apt"):
        _, t = run(["apt", "list", "--upgradable"], timeout=30, merge=False)
        out["apt"] = sum(1 for ln in t.splitlines() if "[upgradable" in ln)
    if flatpak and has("flatpak"):
        rc, t = run(["flatpak", "remote-ls", "--updates", "--columns=application"], timeout=60, merge=False)
        out["flatpak"] = len([ln for ln in t.splitlines() if ln.strip()]) if rc == 0 else None
    return out


def docker() -> dict:
    if not has("docker"):
        return {"present": False}
    rc, t = run(["docker", "system", "df", "--format", "{{json .}}"], timeout=30, merge=False)
    if rc != 0:
        return {"present": True, "error": "docker tidak bisa diakses"}
    out: dict = {"present": True}
    for line in t.splitlines():
        try:
            d = json.loads(line)
        except json.JSONDecodeError:
            continue
        key = {"Images": "images", "Containers": "containers", "Local Volumes": "volumes",
               "Build Cache": "build_cache"}.get(d.get("Type"))
        if key:
            out[key] = {"count": int(d.get("TotalCount") or 0), "active": int(d.get("Active") or 0),
                        "size": parse_docker_size(d.get("Size")),
                        "reclaimable": parse_docker_size(d.get("Reclaimable"))}
    rc, t = run(["docker", "ps", "-q"], timeout=15, merge=False)
    out["running"] = len(t.split()) if rc == 0 else None
    return out


# ------------------------------------------------------------- snapshot


def snapshot_fast() -> dict:
    return {
        "ts": datetime.now().astimezone().isoformat(timespec="seconds"),
        "system": system(),
        "cpu": cpu(),
        "power": power(),
        "gpu": gpu(),
        "memory": memory(),
        "battery": battery(),
        "disk": disk(),
    }


class Probe:
    """Indirection so the TUI and tests can swap in fake data."""

    snapshot_fast = staticmethod(snapshot_fast)
    temp_median = staticmethod(temp_median)
    sensors = staticmethod(sensors)
    logs = staticmethod(logs)
    updates = staticmethod(updates)
    docker = staticmethod(docker)
