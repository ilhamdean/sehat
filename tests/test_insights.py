from datetime import date, timedelta

from fixtures import LOGS, SMART, snap

from sehat.insights import LEVEL_RANK, analyze


def titles(findings, level=None, area=None):
    return [f.title for f in findings if (level is None or f.level == level) and (area is None or f.area == area)]


def smart_entry(**over):
    return {"ts": "2026-12-08T16:00:00+08:00", "kind": "smart", "data": {**SMART, **over}}


def test_disk_levels():
    assert titles(analyze(snap(**{"disk.root.pct": 95})), "crit", "Disk")
    assert titles(analyze(snap(**{"disk.root.pct": 85})), "warn", "Disk")
    assert titles(analyze(snap()), "ok", "Disk")


def test_trim_rules():
    weekly = snap(**{"disk.trim": {"enabled": True, "schedule": "mingguan"}})
    assert "TRIM masih mingguan" in titles(analyze(weekly), "info")
    off = snap(**{"disk.trim": {"enabled": False, "schedule": "mingguan"}})
    f = [x for x in analyze(off) if x.title == "TRIM terjadwal mati"]
    assert f and f[0].level == "warn" and "fstrim.timer" in f[0].command


def test_smart_missing_is_info():
    assert "Data SMART belum ada" in titles(analyze(snap()), "info", "SSD")


def test_smart_media_errors_critical():
    f = analyze(snap(), smart_history=[smart_entry(media_errors=3)])
    assert any(x.level == "crit" and "media error" in x.title for x in f)


def test_ssd_life_projection_warns_when_short():
    # 300 GB written in 10 h of uptime = 720 GB/day; 23% used at 79.4 TB -> ~266 TB left -> ~12 months
    f = analyze(snap(), smart_history=[smart_entry()])
    proj = [x for x in f if x.title.startswith("Perkiraan umur SSD")]
    assert proj and proj[0].level == "warn"
    assert "~12 bulan" in proj[0].title


def test_ssd_projection_skipped_right_after_boot():
    f = analyze(snap(**{"system.uptime_s": 600}), smart_history=[smart_entry()])
    assert not [x for x in f if x.title.startswith("Perkiraan umur SSD")]


def test_unsafe_shutdowns_increase():
    hist = [smart_entry(unsafe_shutdowns=360), smart_entry(unsafe_shutdowns=363)]
    assert "Mati tidak normal bertambah 3 kali" in titles(analyze(snap(), smart_history=hist))


def test_battery_rules():
    f = analyze(snap())
    assert "Kesehatan baterai 56%" in titles(f, "warn", "Baterai")
    on_ac_high = snap(**{"battery.charge_limit": 90})
    assert "Batas charge 90%" in titles(analyze(on_ac_high), "info")
    off_ac = snap(**{"battery.charge_limit": 90, "power.on_ac": False})
    assert "Batas charge 90%" not in titles(analyze(off_ac))


def test_battery_trend():
    hist = [{"ts": "2026-06-01T10:00:00+08:00", "kind": "snapshot", "data": {"battery_health_pct": 62.0}}]
    assert any(t.startswith("Baterai turun 6.3 poin") for t in titles(analyze(snap(), battery_history=hist)))


def test_stress_weak_cooling():
    last = {"ts": "2026-12-09T09:30:00+08:00", "kind": "stress",
            "data": {"max_temp_c": 95, "avg_w": 47.5, "avg_mhz_late": 3400}}
    f = analyze(snap(), stress_last=last)
    assert any(x.level == "warn" and x.title.startswith("Pendinginan lemah") for x in f)
    assert "Belum ada tes beban CPU" in titles(analyze(snap()), "info")


def test_hot_idle_cpu_uses_median_only():
    assert any("CPU panas saat santai" in t for t in titles(analyze(snap(**{"cpu.temp_idle_c": 78})), "warn"))
    busy = snap(**{"cpu.temp_idle_c": 78, "system.load": [6.0, 5.0, 4.0]})
    assert not any("CPU panas saat santai" in t for t in titles(analyze(busy)))
    burst = snap(**{"cpu.temp_c": 89})  # one instantaneous reading, no median: no finding
    assert not any("CPU panas saat santai" in t for t in titles(analyze(burst)))


def test_power_rules():
    bad_epp = snap(**{"power.asusd": {"on_ac": "Balanced", "epp_balanced": "Performance"}})
    f = [x for x in analyze(bad_epp) if "EPP" in x.title]
    assert f and f[0].level == "warn" and "asusd.ron" in f[0].command
    perf = snap(**{"power.profile": "Performance"})
    assert "Profil daya Performance" in titles(analyze(perf), "info")
    nv = snap(**{"power.graphics": "nvidia"})
    assert any(t.startswith("Mode grafis NVIDIA") for t in titles(analyze(nv)))
    assert any("voxtype" in t for t in titles(analyze(snap()), "info", "GPU"))


def test_memory_pressure():
    low = snap(**{"memory.available": 10**9})
    assert "RAM sedang tertekan" in titles(analyze(low), "warn")
    assert any(t.startswith("RAM lega") for t in titles(analyze(snap()), "ok"))


def test_log_rules():
    today = date.today()
    logs = {**LOGS, "wifi": {"per_day": {str(today): 8, str(today - timedelta(days=2)): 4,
                                         str(today - timedelta(days=20)): 50}, "failed": 0},
            "failed_units": ["foo.service"]}
    f = analyze(snap(), logs=logs)
    assert "WiFi crash 12× dalam 7 hari" in titles(f, "warn")  # the 20-day-old day is excluded
    assert "1 service gagal" in titles(f, "warn")
    assert "Compiler sempat crash: rustc ×1" in titles(f, "info")
    assert "/boot/efi tercatat kotor saat boot ini" in titles(f, "info")


def test_antiword_alone_is_not_a_compiler_warning():
    logs = {**LOGS, "kernel": {**LOGS["kernel"], "segfault_by_proc": {"antiword": 5}}}
    assert not [t for t in titles(analyze(snap(), logs=logs)) if t.startswith("Compiler")]


def test_docker_rules():
    d = {"present": True, "build_cache": {"reclaimable": 22e9}, "images": {"reclaimable": 3e9},
         "containers": {"reclaimable": 2e8}, "volumes": {"reclaimable": 7e9}}
    f = titles(analyze(snap(), docker=d), "info", "Docker")
    assert any(t.startswith("Docker bisa dihemat") for t in f)
    assert any(t.startswith("Volume Docker tak terpakai") for t in f)


def test_sorted_by_severity():
    f = analyze(snap(**{"disk.root.pct": 95}), logs=LOGS)
    ranks = [LEVEL_RANK[x.level] for x in f]
    assert ranks == sorted(ranks)


def test_efi_fsck_command_uses_detected_partition():
    logs = {**LOGS, "efi_device": "/dev/sda1"}
    f = [x for x in analyze(snap(), logs=logs) if x.title.startswith("/boot/efi")]
    assert f and "fsck.vfat -a /dev/sda1" in f[0].command
    f = [x for x in analyze(snap(), logs={**LOGS, "efi_device": None}) if x.title.startswith("/boot/efi")]
    assert f and f[0].command is None
