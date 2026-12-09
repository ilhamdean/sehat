"""Realistic fixture data (shape of collect.snapshot_fast on the ASUS TUF F15, Dec 2026)."""

import copy
import time

SNAP = {
    "ts": "2026-12-09T10:01:44+08:00",
    "system": {"vendor": "ASUSTeK COMPUTER INC.", "model": "ASUS TUF Gaming F15 FX506HC_FX506HC",
               "bios": "FX506HC.316", "bios_date": "06/17/2025",
               "cpu": "11th Gen Intel(R) Core(TM) i5-11400H @ 2.70GHz", "threads": 12, "ram_bytes": 16473300992,
               "kernel": "7.2.15-76070215-generic", "os": "Pop!_OS 24.04 LTS", "uptime_s": 36000.0,
               "load": [0.3, 0.3, 0.2]},
    "cpu": {"temp_c": 56.0, "mhz": 1993.5, "fan_cpu": 2300, "fan_gpu": 2400, "pkg_throttle": 268,
            "core_throttle": 602, "temp_max_c": 100.0, "governor": "powersave", "epp": "balance_performance",
            "max_mhz": 4500.0},
    "power": {"on_ac": True, "platform_profile": "balanced", "profile": "Balanced", "graphics": "hybrid",
              "asusd": {"on_ac": "Balanced", "on_battery": "Quiet", "epp_quiet": "BalancePower",
                        "epp_balanced": "BalancePerformance", "epp_performance": "Performance"},
              "charge_limit": 60},
    "gpu": {"present": True, "runtime_status": "active", "pci": "0000:01:00.0",
            "name": "NVIDIA GeForce RTX 3050 Laptop GPU", "temp_c": 53.0, "power_w": 8.1, "pstate": "P8",
            "mem_used_mib": 1051.0, "compute_apps": ["voxtype"]},
    "memory": {"total": 16473300992, "available": 11412869120, "swap_total": 12530995200,
               "swap_free": 12530995200, "psi_mem_avg300": 0.0, "psi_io_avg300": 0.63, "psi_cpu_avg300": 0.0},
    "battery": {"present": True, "name": "BAT1", "model": "A32-K55", "health_pct": 55.7, "capacity_pct": 100,
                "status": "Full", "cycles": None, "power_w": None, "charge_limit": 60},
    "disk": {"root": {"total": 493408342016, "used": 255867076608, "free": 212402270208, "pct": 51.9},
             "partition": "nvme0n1p3", "block": "nvme0n1", "model": "INTEL SSDPEKNU512GZ", "rotational": False,
             "written_since_boot": 300 * 10**9, "read_since_boot": 4313673728, "smart_device": "/dev/nvme0",
             "temp_c": 39.9,
             "trim": {"enabled": True, "schedule": "harian", "last": "Wed 2026-12-09 01:29:17 +08",
                      "next": "Thu 2026-12-10 00:08:00 +08"}},
}

LOGS = {"days": 7, "journal_since": "2026-12-07 00:46:00", "boots": 5, "unclean_shutdowns": [],
        "kernel": {"oom": 0, "segfault": 6, "wifi_chip_reset": 33, "nvme_error": 0, "fs_error": 0, "fat_dirty": 7,
                   "segfault_by_proc": {"rustc": 1, "antiword": 5}},
        "efi_dirty_this_boot": True, "wifi": {"per_day": {}, "total": 0, "failed": 0},
        "failed_units": [], "journal_size": "332.1M"}

DOCKER = {"present": True,
          "images": {"count": 41, "active": 35, "size": 6.7e9, "reclaimable": 3.4e8},
          "containers": {"count": 139, "active": 0, "size": 1.8e8, "reclaimable": 1.8e8},
          "volumes": {"count": 155, "active": 54, "size": 8.7e9, "reclaimable": 7.1e9},
          "build_cache": {"count": 4, "active": 0, "size": 566.0, "reclaimable": 566.0},
          "running": 0}

SMART = {"model": "INTEL SSDPEKNU512GZ", "critical_warning": 0, "temperature_c": 40, "available_spare": 100,
         "available_spare_threshold": 10, "percentage_used": 23, "data_units_written": 155085930,
         "tb_written": 79.4, "power_on_hours": None, "unsafe_shutdowns": 363, "media_errors": 0,
         "error_log_entries": 0}


def snap(**overrides):
    """Deep copy of SNAP with dotted-path overrides: snap(**{"disk.root.pct": 95})."""
    s = copy.deepcopy(SNAP)
    for path, value in overrides.items():
        node = s
        keys = path.split(".")
        for k in keys[:-1]:
            node = node[k]
        node[keys[-1]] = value
    return s


class FakeProbe:
    def __init__(self, s=None):
        self.s = s or copy.deepcopy(SNAP)
        self.energy = 0

    def snapshot_fast(self):
        return copy.deepcopy(self.s)

    def temp_median(self, samples=5, interval=0.4):
        return 55.0

    def sensors(self):
        self.energy += 15_000_000
        return {"t": time.monotonic(), "temp_c": 55.0, "mhz": 2000.0, "fan_cpu": 2300, "fan_gpu": 2400,
                "energy_uj": self.energy, "energy_max": 262143328850, "pkg_throttle": 268, "core_throttle": 602}

    def logs(self, days=7):
        return copy.deepcopy(LOGS)

    def docker(self):
        return copy.deepcopy(DOCKER)

    def updates(self, flatpak=True):
        return {"apt": 0, "flatpak": 0} if flatpak else {"apt": 0}
