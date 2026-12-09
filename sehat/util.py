"""Small helpers: running commands, reading sysfs, formatting."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

ENV = {**os.environ, "LC_ALL": "C", "LANG": "C"}


def run(cmd: list[str], timeout: float = 10, merge: bool = True) -> tuple[int, str]:
    """Run a command and return (returncode, output). Never raises.

    merge=True folds stderr into the output (fine for regex parsing);
    use merge=False when the output must be clean JSON.
    rc 127 = command missing, 124 = timeout.
    """
    try:
        p = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT if merge else subprocess.DEVNULL,
            text=True,
            timeout=timeout,
            env=ENV,
        )
        return p.returncode, p.stdout
    except FileNotFoundError:
        return 127, ""
    except subprocess.TimeoutExpired:
        return 124, ""
    except OSError:
        return 126, ""


def has(cmd: str) -> bool:
    return shutil.which(cmd) is not None


def read(path: str | Path) -> str | None:
    try:
        return Path(path).read_text().strip()
    except (OSError, UnicodeDecodeError):
        return None


def read_int(path: str | Path) -> int | None:
    v = read(path)
    try:
        return int(v) if v is not None else None
    except ValueError:
        return None


HWMON_ROOT = Path("/sys/class/hwmon")
GPU_HWMON = {"amdgpu", "nouveau", "radeon", "i915", "xe"}  # their fans/temps belong to the GPU, not the CPU


def hwmon(name: str) -> Path | None:
    """Return the hwmon directory whose `name` file equals `name`."""
    for d in sorted(HWMON_ROOT.glob("hwmon*")):
        if read(d / "name") == name:
            return d
    return None


def hwmon_any(names: tuple[str, ...]) -> Path | None:
    """First hwmon matching `names`, in the order given (priority, not sysfs order)."""
    for n in names:
        d = hwmon(n)
        if d:
            return d
    return None


def hwmon_with(file: str) -> Path | None:
    """First non-GPU hwmon that has `file` (e.g. fan1_input)."""
    for d in sorted(HWMON_ROOT.glob("hwmon*")):
        if read(d / "name") not in GPU_HWMON and (d / file).exists():
            return d
    return None


def num(v, spec: str = ".0f") -> str:
    """Format a reading for display; '?' when the machine does not report it."""
    return "?" if v is None else format(v, spec)


def val(v) -> str:
    return "?" if v is None else str(v)


def tilde(text: str) -> str:
    """Shorten the home directory to ~ for display."""
    return text.replace(str(Path.home()), "~")


def gib(n: float | None, digits: int = 1) -> str:
    if n is None:
        return "?"
    return f"{n / 2**30:.{digits}f} GiB"


def human(n: float | None) -> str:
    """Binary human size: 512 B, 3.4 MiB, 12.0 GiB, 1.2 TiB."""
    if n is None:
        return "?"
    n = float(n)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if abs(n) < 1024 or unit == "TiB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TiB"


_DOCKER_UNITS = {"B": 1, "kB": 1e3, "KB": 1e3, "MB": 1e6, "GB": 1e9, "TB": 1e12}


def parse_docker_size(s: str | None) -> float:
    """'7.135GB (81%)' -> 7.135e9; '566B' -> 566; '' -> 0."""
    if not s:
        return 0.0
    m = re.match(r"\s*([\d.]+)\s*([kKMGT]?B)", s)
    if not m:
        return 0.0
    return float(m.group(1)) * _DOCKER_UNITS.get(m.group(2), 1)


def du_bytes(path: str | Path, timeout: float = 120) -> int | None:
    """Disk usage of a path in bytes (same filesystem only)."""
    if not Path(path).exists():
        return None
    rc, out = run(["du", "-sxb", str(path)], timeout=timeout, merge=False)
    try:
        return int(out.split()[0])
    except (IndexError, ValueError):
        return None


def duration(seconds: float | None) -> str:
    if seconds is None:
        return "?"
    s = int(seconds)
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m, _ = divmod(s, 60)
    if d:
        return f"{d} hari {h} jam"
    if h:
        return f"{h} jam {m} mnt"
    return f"{m} mnt"
