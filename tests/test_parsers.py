import json

from sehat import bench, collect
from sehat.util import human, parse_docker_size

RON = """(
    charge_control_end_threshold: 60,
    platform_profile_linked_epp: true,
    platform_profile_on_battery: Quiet,
    platform_profile_on_ac: Performance,
    profile_quiet_epp: Performance,
    profile_balanced_epp: Performance,
    ac_profile_tunings: {
        Quiet: (
            enabled: false,
        ),
    },
)"""


def test_s76_profile():
    assert collect.parse_s76_profile("Power Profile: Balanced\nCPU: 17% - 100%, Turbo") == "Balanced"
    assert collect.parse_s76_profile("") is None


def test_asusd_ron_top_level_only():
    a = collect.parse_asusd_ron(RON)
    assert a["platform_profile_on_ac"] == "Performance"
    assert a["profile_balanced_epp"] == "Performance"
    assert a["charge_control_end_threshold"] == "60"
    assert "enabled" not in a  # nested keys are ignored


def test_smartctl_json():
    raw = json.dumps({"model_name": "INTEL SSDPEKNU512GZ", "nvme_smart_health_information_log": {
        "critical_warning": 0, "temperature": 40, "available_spare": 100, "available_spare_threshold": 10,
        "percentage_used": 23, "data_units_written": 155085930, "unsafe_shutdowns": 363, "media_errors": 0,
        "num_err_log_entries": 0, "power_on_hours": 9000}})
    s = collect.parse_smartctl_json(raw)
    assert s["percentage_used"] == 23
    assert s["tb_written"] == 79.40  # 155,085,930 units × 512,000 bytes
    assert s["unsafe_shutdowns"] == 363
    assert collect.parse_smartctl_json("not json") is None
    assert collect.parse_smartctl_json("{}") is None


def test_timer_schedule():
    assert collect.parse_timer_schedule("{ OnCalendar=*-*-* 00:00:00 ; next_elapse=Thu } ") == "harian"
    assert collect.parse_timer_schedule("{ OnCalendar=Mon *-*-* 00:00:00 ; next_elapse=Mon } ") == "mingguan"
    assert collect.parse_timer_schedule(None) == "?"


def test_wifi_watchdog():
    text = "\n".join([
        "2026-12-07T16:46:28+08:00 pop-os mt7921-watchdog[1]: chip reset failed seen, running recovery",
        "2026-12-07T17:00:50+08:00 pop-os mt7921-watchdog[2]: chip reset failed seen, running recovery",
        "2026-12-07T17:03:45+08:00 pop-os mt7921-watchdog[2]: OK: wlp45s0 is back",
        "2026-12-09T09:00:00+08:00 pop-os mt7921-watchdog[3]: chip reset failed seen, running recovery",
        "2026-12-09T09:02:00+08:00 pop-os mt7921-watchdog[3]: FAILED: still down",
    ])
    w = collect.parse_wifi_watchdog(text)
    assert w["per_day"] == {"2026-12-07": 2, "2026-12-09": 1}
    assert w["total"] == 3 and w["failed"] == 1


def test_kernel_log_counts_and_segfault_names():
    text = "\n".join([
        "2026-12-07T23:23:33+0800 pop-os kernel: opt 63j1l3q1k1u[359760]: segfault at 0 ip 0000561ccf6f4065 "
        "sp 00007673dd579f30 error 4 in rustc[12065,561ccf6f3000+78000] likely on CPU 11",
        "2026-12-08T22:51:23+0800 pop-os kernel: antiword[1679618]: segfault at 60ac9c570001 ip 0 sp 0 error 4 "
        "in antiword[1aad5,60ac9bd62000+20000] likely on",
        "2026-12-08T10:00:00+0800 pop-os kernel: mt7921e 0000:2d:00.0: chip reset failed",
        "2026-12-08T10:00:00+0800 pop-os kernel: Out of memory: Killed process 123 (rustc)",
        "2026-12-09T09:20:33+0800 pop-os kernel: FAT-fs (nvme0n1p1): Volume was not properly unmounted.",
    ])
    k = collect.parse_kernel_log(text)
    assert k["segfault"] == 2
    assert k["segfault_by_proc"] == {"rustc": 1, "antiword": 1}
    assert k["wifi_chip_reset"] == 1 and k["oom"] == 1 and k["fat_dirty"] == 1


def test_list_boots():
    text = """IDX BOOT ID                          FIRST ENTRY                 LAST ENTRY
 -1 596bd0852e5049fba514c1aff597387a Tue 2026-12-08 16:08:52 +08 Wed 2026-12-09 09:12:49 +08
  0 f2b2c83272f84c7ead379a37b8a428a3 Wed 2026-12-09 09:20:32 +08 Wed 2026-12-09 09:27:00 +08"""
    b = collect.parse_list_boots(text)
    assert [x["idx"] for x in b] == [-1, 0]
    assert b[0]["first"] == "2026-12-08 16:08:52" and b[0]["last"] == "2026-12-09 09:12:49"


def test_meminfo_and_psi():
    m = collect.parse_meminfo("MemTotal:       16087208 kB\nMemAvailable:   11145380 kB\n")
    assert m["MemTotal"] == 16087208 * 1024
    assert collect.parse_psi("some avg10=5.65 avg60=1.87 avg300=0.89 total=1\nfull avg10=0 avg60=0 avg300=0 total=0") == 0.89
    assert collect.parse_psi(None) is None


def test_docker_size():
    assert parse_docker_size("7.135GB (81%)") == 7.135e9
    assert parse_docker_size("566B") == 566
    assert parse_docker_size("337.1MB (4%)") == 337.1e6
    assert parse_docker_size("") == 0


def test_watts_handles_rapl_wraparound():
    a = {"t": 0.0, "energy_uj": 262143328850 - 10_000_000, "energy_max": 262143328850}
    b = {"t": 1.0, "energy_uj": 40_000_000, "energy_max": 262143328850}
    assert round(collect.watts(a, b)) == 50
    assert collect.watts({"t": 0, "energy_uj": None}, b) is None


def test_fio_parse():
    raw = "note: some banner\n" + json.dumps({"jobs": [{
        "read": {"io_bytes": 0, "bw": 0, "iops": 0, "clat_ns": {"mean": 0}},
        "write": {"io_bytes": 10, "bw": 1532928, "iops": 1496.2, "clat_ns": {"mean": 5212000}}}]})
    r = bench.parse_fio(raw)
    assert r == {"mb_s": 1497.0, "iops": 1496, "lat_us": 5212.0}
    assert bench.parse_fio("garbage") is None


def test_human():
    assert human(512) == "512 B"
    assert human(3 * 2**30) == "3.0 GiB"
    assert human(None) == "?"


def _hw(root, idx, name, **files):
    d = root / f"hwmon{idx}"
    d.mkdir()
    (d / "name").write_text(name + "\n")
    for k, v in files.items():
        (d / k).write_text(f"{v}\n")


def test_sensors_amd_and_generic_fan(tmp_path, monkeypatch):
    from sehat import util
    monkeypatch.setattr(util, "HWMON_ROOT", tmp_path)
    _hw(tmp_path, 0, "amdgpu", fan1_input=1800, temp1_input=48000)  # GPU fan must be ignored
    _hw(tmp_path, 1, "k10temp", temp1_input=61250)
    _hw(tmp_path, 2, "thinkpad", fan1_input=3100)
    s = collect.sensors()
    assert s["temp_c"] == 61.25 and s["fan_cpu"] == 3100


def test_sensors_intel_preferred_and_gpu_fan_skipped(tmp_path, monkeypatch):
    from sehat import util
    monkeypatch.setattr(util, "HWMON_ROOT", tmp_path)
    _hw(tmp_path, 0, "nouveau", fan1_input=2000)
    _hw(tmp_path, 1, "acpitz", temp1_input=40000)
    _hw(tmp_path, 2, "coretemp", temp1_input=55000)
    s = collect.sensors()
    assert s["temp_c"] == 55.0 and s["fan_cpu"] is None


def test_tilde():
    from pathlib import Path
    from sehat.util import tilde
    assert tilde(f"{Path.home()}/miniconda3/bin/conda clean") == "~/miniconda3/bin/conda clean"
