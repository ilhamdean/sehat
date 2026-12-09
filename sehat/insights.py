"""Rules that turn raw readings into findings with plain-language advice (Indonesian).

`analyze()` is pure: it only reads the dicts it is given, so every rule is unit-testable.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .history import age_hours, recent_wifi
from .util import human

LEVELS = ("crit", "warn", "info", "ok")
LEVEL_RANK = {lv: i for i, lv in enumerate(LEVELS)}
LEVEL_LABEL = {"crit": "KRITIS", "warn": "PERHATIAN", "info": "INFO", "ok": "OK"}
LEVEL_STYLE = {"crit": "bold red", "warn": "yellow", "info": "cyan", "ok": "green"}
LEVEL_ICON = {"crit": "✖", "warn": "▲", "info": "●", "ok": "✔"}

EPP_FIX_CMD = (
    "sudo systemctl stop asusd && sudo sed -i "
    "-e 's/profile_quiet_epp: Performance/profile_quiet_epp: BalancePower/' "
    "-e 's/profile_balanced_epp: Performance/profile_balanced_epp: BalancePerformance/' "
    "/etc/asusd/asusd.ron && sudo systemctl start asusd"
)
EFI_FSCK_CMD = "sudo umount /boot/efi && sudo fsck.vfat -a {dev}; sudo mount /boot/efi"
COMPILERS = {"rustc", "cc1", "cc1plus", "ld", "go", "node", "python3", "cargo", "clang"}


@dataclass
class Finding:
    level: str
    area: str
    title: str
    detail: str = ""
    advice: str = ""
    command: str | None = None
    tags: list[str] = field(default_factory=list)


def worst(findings: list[Finding], area: str | None = None) -> str:
    levels = [f.level for f in findings if area is None or f.area == area]
    return min(levels, key=LEVEL_RANK.__getitem__) if levels else "ok"


def analyze(snap: dict, logs: dict | None = None, docker: dict | None = None,
            updates: dict | None = None, smart_history: list[dict] | None = None,
            stress_last: dict | None = None, battery_history: list[dict] | None = None) -> list[Finding]:
    f: list[Finding] = []
    _disk(f, snap)
    _ssd(f, snap, smart_history or [])
    _battery(f, snap, battery_history or [])
    _cpu(f, snap, stress_last)
    _power(f, snap)
    _memory(f, snap)
    if logs:
        _logs(f, snap, logs)
    if updates:
        _updates(f, updates)
    if docker and docker.get("present") and not docker.get("error"):
        _docker(f, docker)
    f.sort(key=lambda x: LEVEL_RANK[x.level])
    return f


# ------------------------------------------------------------------ rules


def _disk(f: list[Finding], snap: dict) -> None:
    d = snap.get("disk") or {}
    root = d.get("root") or {}
    pct, free = root.get("pct"), root.get("free")
    if pct is None:
        return
    qlc = " SSD QLC jadi sangat lambat menulis kalau ruang kosongnya sedikit." if d.get("model") else ""
    if pct >= 90:
        f.append(Finding("crit", "Disk", f"Disk hampir penuh ({pct:.0f}%)", f"Sisa {human(free)}.{qlc}",
                         "Buka tab Bersih-bersih, lalu jalankan TRIM setelah menghapus banyak data."))
    elif pct >= 80:
        f.append(Finding("warn", "Disk", f"Disk mulai penuh ({pct:.0f}%)", f"Sisa {human(free)}.{qlc}",
                         "Jaga ruang kosong minimal 20–25%. Lihat tab Bersih-bersih."))
    else:
        f.append(Finding("ok", "Disk", f"Ruang disk lega ({pct:.0f}% terpakai)", f"Sisa {human(free)}."))
    trim = d.get("trim") or {}
    if trim and not trim.get("enabled"):
        f.append(Finding("warn", "Disk", "TRIM terjadwal mati",
                         "Tanpa TRIM, SSD tidak tahu blok mana yang sudah kosong dan menulis jadi lambat.",
                         "Aktifkan timer TRIM.", "sudo systemctl enable --now fstrim.timer"))
    elif trim.get("schedule") == "mingguan":
        f.append(Finding("info", "Disk", "TRIM masih mingguan",
                         "Setelah menghapus data besar, SSD baru tahu ruangnya kosong seminggu kemudian.",
                         "Jadikan harian lewat tombol di tab Disk & SSD."))


def _write_rate_gb_day(snap: dict) -> float | None:
    up = (snap.get("system") or {}).get("uptime_s") or 0
    w = (snap.get("disk") or {}).get("written_since_boot")
    if not w or up < 7200:  # under 2 h the rate is mostly boot noise
        return None
    return w / 1e9 / (up / 86400)


def _ssd(f: list[Finding], snap: dict, smart_history: list[dict]) -> None:
    if not smart_history:
        if (snap.get("disk") or {}).get("smart_device"):
            f.append(Finding("info", "SSD", "Data SMART belum ada",
                             "Kesehatan SSD (aus, error, cadangan blok) butuh sudo untuk dibaca.",
                             "Tab Disk & SSD → Refresh SMART."))
        return
    last = smart_history[-1]
    s = last.get("data") or {}
    when = last.get("ts", "")[:10]
    pu, tb = s.get("percentage_used"), s.get("tb_written")
    if s.get("media_errors"):
        f.append(Finding("crit", "SSD", f"SSD punya {s['media_errors']} media error",
                         "Ada blok yang gagal dibaca/ditulis. Data berisiko.",
                         "Backup data penting sekarang dan siapkan SSD pengganti."))
    if s.get("critical_warning") not in (None, 0):
        f.append(Finding("crit", "SSD", "SSD melaporkan critical warning",
                         f"Nilai critical_warning = {s['critical_warning']}.", "Backup dan ganti SSD."))
    spare, thr = s.get("available_spare"), s.get("available_spare_threshold") or 10
    if spare is not None and spare <= thr + 10:
        f.append(Finding("crit" if spare <= thr else "warn", "SSD", f"Cadangan blok SSD tinggal {spare}%",
                         f"Batas aman pabrik {thr}%.", "Siapkan SSD pengganti."))
    if pu is not None:
        lvl = "crit" if pu >= 90 else "warn" if pu >= 70 else "ok"
        f.append(Finding(lvl, "SSD", f"SSD sudah aus {pu}%",
                         f"Total ditulis {tb} TB (cek SMART {when}).",
                         "Ganti SSD sebelum 100%." if lvl != "ok" else ""))
        rate = _write_rate_gb_day(snap)
        if pu > 0 and tb and rate:
            remaining_tb = (100 - pu) * tb / pu
            days = remaining_tb * 1000 / rate
            months = days / 30.4
            lvl = "warn" if months < 18 else "info"
            f.append(Finding(lvl, "SSD", f"Perkiraan umur SSD: ~{months:.0f} bulan lagi",
                             f"Laju tulis boot ini {rate:.0f} GB/hari; sisa ~{remaining_tb:.0f} TB sebelum 100%. "
                             "Perkiraan kasar: laju tulis berubah-ubah per hari.",
                             "Kurangi tulisan besar (build paralel, cache compile) atau siapkan SSD TLC yang lebih besar."
                             if lvl == "warn" else ""))
    age = age_hours(last)
    if age is not None and age > 24 * 30:
        f.append(Finding("info", "SSD", "Data SMART sudah lebih dari 30 hari",
                         f"Terakhir dicek {when}.", "Refresh SMART di tab Disk & SSD."))
    if len(smart_history) >= 2:
        prev = smart_history[-2].get("data") or {}
        a, b = prev.get("unsafe_shutdowns"), s.get("unsafe_shutdowns")
        if a is not None and b is not None and b > a:
            f.append(Finding("info", "SSD", f"Mati tidak normal bertambah {b - a} kali",
                             f"Total {b} sejak SSD dipakai (sebelumnya {a} pada {smart_history[-2]['ts'][:10]}).",
                             "Matikan lewat shutdown biasa; hindari tahan tombol power atau baterai habis."))


def _battery(f: list[Finding], snap: dict, battery_history: list[dict]) -> None:
    b = snap.get("battery") or {}
    if not b.get("present"):
        return
    h = b.get("health_pct")
    if h is not None:
        if h < 60:
            f.append(Finding("warn", "Baterai", f"Kesehatan baterai {h:.0f}%",
                             "Waktu pakai tanpa charger tinggal sekitar separuh dari baru.",
                             f"Ganti baterai ({b.get('model') or 'model asli'}) kalau sering lepas charger. "
                             "Cek fisik: touchpad/bodi bawah terangkat = baterai menggembung, ganti segera."))
        elif h < 80:
            f.append(Finding("info", "Baterai", f"Kesehatan baterai {h:.0f}%", "Mulai menurun, masih wajar."))
        else:
            f.append(Finding("ok", "Baterai", f"Kesehatan baterai {h:.0f}%"))
        old = next((e for e in battery_history if (e.get("data") or {}).get("battery_health_pct")), None)
        if old and h is not None:
            oh = old["data"]["battery_health_pct"]
            if oh - h >= 2:
                f.append(Finding("info", "Baterai", f"Baterai turun {oh - h:.1f} poin sejak {old['ts'][:10]}",
                                 f"Dari {oh:.1f}% ke {h:.1f}%."))
    lim = b.get("charge_limit")
    on_ac = (snap.get("power") or {}).get("on_ac")
    if lim is not None and lim > 80 and on_ac:
        f.append(Finding("info", "Baterai", f"Batas charge {lim}%",
                         "Laptop sedang dicolok. Baterai yang terus di atas 80% lebih cepat aus.",
                         "Set ke 60% di tab Baterai & Daya kalau laptop lebih sering dicolok."))


def _cpu(f: list[Finding], snap: dict, stress_last: dict | None) -> None:
    c = snap.get("cpu") or {}
    load1 = ((snap.get("system") or {}).get("load") or [0])[0]
    # median over several seconds (set by the TUI live monitor or `sehat report`);
    # a single reading catches short bursts (app start-up alone can hit ~89°C here)
    t = c.get("temp_idle_c")
    if t is not None and load1 < 1.0:
        if t >= 70:
            f.append(Finding("warn", "CPU", f"CPU panas saat santai ({t:.0f}°C)",
                             f"Beban rata-rata cuma {load1:.1f}.",
                             "Cek profil daya & mode grafis; kalau tetap panas, kemungkinan debu/pasta termal."))
        else:
            f.append(Finding("ok", "CPU", f"Suhu CPU saat santai {t:.0f}°C"))
    if stress_last:
        s = stress_last.get("data") or {}
        when = stress_last.get("ts", "")[:10]
        mx, w, mhz = s.get("max_temp_c"), s.get("avg_w"), s.get("avg_mhz_late")
        if mx is not None and w is not None:
            if mx >= 90 and w < 60:
                f.append(Finding("warn", "CPU", f"Pendinginan lemah: {mx:.0f}°C di {w:.0f} W",
                                 f"Tes beban {when}: CPU tertahan di ~{mhz:.0f} MHz karena panas "
                                 f"(spesifikasi all-core lebih tinggi).",
                                 "Servis: bersihkan kipas/heatsink dan ganti pasta termal. "
                                 "Sementara: cooling pad atau ganjal belakang laptop."))
            else:
                f.append(Finding("ok", "CPU", f"Tes beban terakhir: {mx:.0f}°C di {w:.0f} W ({when})"))
    else:
        f.append(Finding("info", "CPU", "Belum ada tes beban CPU",
                         "Tes ini mengukur apakah CPU kepanasan dan melambat (throttling).",
                         "Tab CPU & Suhu → Tes beban 30 detik."))


def _power(f: list[Finding], snap: dict) -> None:
    p = snap.get("power") or {}
    prof = (p.get("profile") or "").lower()
    if prof == "performance":
        f.append(Finding("info", "Daya", "Profil daya Performance",
                         "CPU tidak pernah hemat: panas dan kipas bising walau santai.",
                         "Balanced untuk harian, Performance hanya saat build berat."))
    a = p.get("asusd") or {}
    if a.get("epp_balanced") == "Performance":
        f.append(Finding("warn", "Daya", "asusd memaksa EPP 'performance' di profil Balanced",
                         "Profil Balanced jadi tidak benar-benar hemat.",
                         "Ubah pemetaan EPP di /etc/asusd/asusd.ron.", EPP_FIX_CMD))
    if a.get("on_ac") == "Performance" and prof != "performance":
        f.append(Finding("info", "Daya", "asusd akan kembali ke Performance saat charger dicolok",
                         "Pengaturan 'platform_profile_on_ac' masih Performance.",
                         "Set profil lewat tab Baterai & Daya (mengatur asusd juga).",
                         "asusctl profile set -a Balanced"))
    g = p.get("graphics")
    if g == "nvidia":
        f.append(Finding("info", "GPU", "Mode grafis NVIDIA: RTX menyala terus (~10 W)",
                         "Panas GPU ikut menumpuk ke CPU dan baterai lebih boros.",
                         "Pindah ke Hybrid (tab Baterai & Daya), lalu reboot."))
    gpu = snap.get("gpu") or {}
    if g == "hybrid" and gpu.get("runtime_status") == "active":
        apps = ", ".join(gpu.get("compute_apps") or []) or "aplikasi lain"
        pw = gpu.get("power_w")
        f.append(Finding("info", "GPU", f"GPU NVIDIA tetap bangun karena dipakai: {apps}",
                         f"Daya GPU ~{pw:.0f} W." if pw else "",
                         "Wajar kalau aplikasi itu memang butuh GPU. Hentikan saat tidak dipakai supaya GPU tidur."))


def _memory(f: list[Finding], snap: dict) -> None:
    m = snap.get("memory") or {}
    tot, av = m.get("total"), m.get("available")
    if not tot or av is None:
        return
    st, sf = m.get("swap_total") or 0, m.get("swap_free") or 0
    swap_used_pct = (st - sf) / st * 100 if st else 0
    psi = m.get("psi_mem_avg300") or 0
    if av / tot < 0.1 or psi > 5 or swap_used_pct > 50:
        f.append(Finding("warn", "RAM", "RAM sedang tertekan",
                         f"Tersedia {human(av)} dari {human(tot)}, swap terpakai {swap_used_pct:.0f}%, "
                         f"tekanan memori {psi:.1f}%.",
                         "Tutup aplikasi berat atau kurangi agent/build paralel. Upgrade ke 32 GB kalau sering."))
    else:
        f.append(Finding("ok", "RAM", f"RAM lega ({human(av)} tersedia)"))


def _logs(f: list[Finding], snap: dict, logs: dict) -> None:
    k = logs.get("kernel") or {}
    wifi7 = recent_wifi(logs)
    w = logs.get("wifi") or {}
    if w.get("failed"):
        f.append(Finding("warn", "WiFi", f"Watchdog WiFi gagal memulihkan {w['failed']} kali",
                         "Kartu WiFi sempat mati total.",
                         "Shutdown penuh (bukan reboot). Kalau sering: tes kernel lama atau ganti kartu (Intel AX210)."))
    if wifi7:
        f.append(Finding("warn" if wifi7 >= 10 else "info", "WiFi", f"WiFi crash {wifi7}× dalam 7 hari",
                         "Firmware MT7921 hang; watchdog memulihkan otomatis (~1–2 menit putus).",
                         "Kalau makin sering: boot kernel lama sehari untuk tes, atau ganti kartu WiFi."))
    if k.get("oom"):
        f.append(Finding("warn", "RAM", f"Kehabisan RAM (OOM) {k['oom']}× dalam {logs.get('days', 7)} hari",
                         "Kernel terpaksa mematikan proses.", "Kurangi beban paralel atau tambah RAM."))
    segv = k.get("segfault_by_proc") or {}
    comp = {p: n for p, n in segv.items() if p in COMPILERS}
    if comp:
        lst = ", ".join(f"{p} ×{n}" for p, n in comp.items())
        f.append(Finding("info", "Log", f"Compiler sempat crash: {lst}",
                         "Sekali-sekali bisa karena disk penuh atau bug.",
                         "Kalau sering crash acak padahal disk lega, tes RAM dengan memtest86+."))
    failed = logs.get("failed_units") or []
    if failed:
        f.append(Finding("warn", "Log", f"{len(failed)} service gagal", ", ".join(failed[:5]),
                         "Cek dengan: systemctl --failed (dan --user)."))
    unclean = logs.get("unclean_shutdowns") or []
    if unclean:
        f.append(Finding("warn", "Log", f"{len(unclean)}× mati tidak normal tercatat di log",
                         "Terakhir: " + unclean[-1], "Gunakan shutdown biasa; cek apakah laptop sempat hang."))
    if logs.get("efi_dirty_this_boot"):
        dev = logs.get("efi_device")
        f.append(Finding("info", "Log", "/boot/efi tercatat kotor saat boot ini",
                         "Bekas mati tidak normal. Kalau sudah di-fsck setelah boot ini, abaikan.",
                         "Perbaiki dengan fsck (sudo).", EFI_FSCK_CMD.format(dev=dev) if dev else None))


def _updates(f: list[Finding], u: dict) -> None:
    n = (u.get("apt") or 0) + (u.get("flatpak") or 0)
    if n:
        f.append(Finding("info", "Update", f"{n} update tersedia",
                         f"apt {u.get('apt') or 0}, flatpak {u.get('flatpak') or 0}.",
                         "Pasang lewat COSMIC Store atau: sudo apt upgrade && flatpak update"))
    elif "apt" in u:
        f.append(Finding("ok", "Update", "Sistem sudah terbaru"))


def _docker(f: list[Finding], d: dict) -> None:
    bc = (d.get("build_cache") or {}).get("reclaimable") or 0
    im = (d.get("images") or {}).get("reclaimable") or 0
    ct = (d.get("containers") or {}).get("reclaimable") or 0
    vol = (d.get("volumes") or {}).get("reclaimable") or 0
    if bc + im + ct > 10e9:
        f.append(Finding("info", "Docker", f"Docker bisa dihemat {human(bc + im + ct)}",
                         f"Build cache {human(bc)}, image {human(im)}, container mati {human(ct)}.",
                         "Tab Bersih-bersih."))
    if vol > 5e9:
        f.append(Finding("info", "Docker", f"Volume Docker tak terpakai {human(vol)}",
                         "Bisa berisi database proyek lama: jangan hapus massal.",
                         "Cek satu-satu: docker volume ls -f dangling=true"))
