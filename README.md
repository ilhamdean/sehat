<p align="center">
  <img src="docs/banner.png" alt="sehat: cek kesehatan dan performa laptop Linux langsung dari terminal" width="100%">
</p>

<p align="center">
  <a href="https://github.com/ilhamdean/sehat/actions/workflows/ci.yml"><img src="https://github.com/ilhamdean/sehat/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/platform-Linux-FCC624?logo=linux&logoColor=black" alt="Linux">
  <img src="https://img.shields.io/badge/TUI-Textual-5A4FCF" alt="Textual">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-3ddc84" alt="MIT"></a>
</p>

<p align="center"><b>Bahasa Indonesia</b> · <a href="README.en.md">English</a></p>

---

Laptop terasa lambat, panas, atau baterainya cepat habis? Ketik `sehat`. Dalam satu layar kamu langsung lihat kondisi disk, SSD, baterai, CPU, RAM, daya, dan log sistem. Setiap masalah dijelaskan dengan bahasa biasa, lengkap dengan saran dan perintah untuk memperbaikinya.

<p align="center">
  <img src="docs/demo.gif" alt="Demo: berpindah dari Ringkasan ke CPU & Suhu, Disk, Baterai & Daya, Bersih-bersih, Log, dan Riwayat" width="100%">
</p>

## Fitur

<table>
<tr>
<td width="50%" valign="top">

### 🩺 Ringkasan satu layar
8 kartu status berwarna dan daftar temuan yang diurutkan dari yang paling serius. Setiap temuan menyebutkan penyebab, saran, dan perintah perbaikannya.

</td>
<td width="50%" valign="top">

### 🌡️ CPU & suhu, langsung
Grafik suhu, kecepatan, daya, dan kipas yang diperbarui tiap detik. Tes beban 30 atau 60 detik menunjukkan apakah pendinginan menahan performa CPU.

</td>
</tr>
<tr>
<td valign="top">

### 💾 Disk & SSD
Ruang disk, jadwal TRIM, persen aus SSD, perkiraan umur SSD dari laju tulis harian, dan tes kecepatan ala CrystalDiskMark.

</td>
<td valign="top">

### 🔋 Baterai & daya
Kesehatan baterai dan trennya. Ganti profil daya, mode grafis, dan batas charge dengan satu klik.

</td>
</tr>
<tr>
<td valign="top">

### 🧹 Bersih-bersih yang aman
Cache build, cache paket, folder `target/` Rust, dan image Docker. Hanya data yang bisa dibuat ulang yang dihapus. Data penting cukup ditampilkan.

</td>
<td valign="top">

### 📈 Riwayat
Hasil tes dan snapshot tersimpan di satu file JSONL, jadi setiap tes baru langsung dibandingkan dengan tes sebelumnya.

</td>
</tr>
</table>

## Mulai cepat

```bash
sudo apt install pipx smartmontools fio      # smartmontools dan fio opsional
pipx install git+https://github.com/ilhamdean/sehat.git
sehat
```

Butuh Python 3.11 ke atas dan Linux dengan systemd. Perintah `apt` di atas untuk Debian/Ubuntu/Pop!_OS; di distro lain pakai paket manajernya masing-masing.

## Daftar isi

- [Yang dicek](#yang-dicek)
- [Instalasi](#instalasi)
- [Pemakaian](#pemakaian)
- [Tes beban CPU](#tes-beban-cpu)
- [Tes kecepatan disk](#tes-kecepatan-disk)
- [Bersih-bersih](#bersih-bersih)
- [Riwayat](#riwayat)
- [Aturan temuan](#aturan-temuan)
- [Kompatibilitas](#kompatibilitas)
- [Keamanan](#keamanan)
- [Pengembangan](#pengembangan)

## Yang dicek

| Area | Isi | Sumber data |
|---|---|---|
| Disk | Ruang terpakai, jadwal TRIM, jumlah data ditulis sejak boot | `/sys/block`, `systemctl` (fstrim.timer) |
| SSD | Persen aus, TB ditulis, cadangan blok, media error, mati tidak normal, perkiraan umur | `smartctl` (butuh sudo, hasil disimpan) |
| Baterai | Kesehatan (kapasitas sekarang vs desain), batas charge, status | `/sys/class/power_supply` |
| CPU | Suhu, kecepatan, daya paket, kipas, jumlah throttle | hwmon, RAPL, `thermal_throttle` |
| Daya | Profil daya, EPP, mode grafis, setelan asusd | `system76-power` atau `powerprofilesctl`, `/etc/asusd/asusd.ron` |
| GPU | Apakah GPU NVIDIA tidur atau menyala, aplikasi yang memakainya | `runtime_status`. `nvidia-smi` hanya dipanggil kalau GPU sudah menyala, supaya tidak membangunkannya. |
| RAM | RAM tersedia, swap, tekanan memori (PSI) | `/proc/meminfo`, `/proc/pressure` |
| Log | Crash WiFi, segfault, OOM, error NVMe atau filesystem, service gagal, mati tidak normal | `journalctl` |
| Update | Paket apt dan Flatpak yang bisa diperbarui | `apt`, `flatpak` |
| Docker | Image, container, volume, dan build cache yang bisa dihemat | `docker system df` |

## Instalasi

Dengan [pipx](https://pipx.pypa.io), supaya `sehat` punya lingkungan Python sendiri:

```bash
pipx install git+https://github.com/ilhamdean/sehat.git
```

Kalau mau ikut mengubah kodenya, pasang dari clone dalam mode editable. Perubahan kode langsung berlaku tanpa pasang ulang:

```bash
git clone https://github.com/ilhamdean/sehat.git
cd sehat
pipx install --editable .
```

Untuk memperbarui: `pipx reinstall sehat` (instalasi dari git) atau `git pull` (instalasi editable).

Alat tambahan, semuanya opsional. Bagian yang alatnya tidak ada dilewati tanpa error.

| Alat | Untuk |
|---|---|
| `smartmontools` (`smartctl`) | Data kesehatan SSD |
| `fio` | Tes kecepatan disk |
| `openssl` | Beban untuk tes CPU. Kalau tidak ada, dipakai beban Python. |
| `docker` | Ringkasan dan pembersihan Docker |
| `asusctl` / `asusd` | Batas charge, profil daya per kondisi colok/baterai (laptop ASUS) |
| `system76-power` atau `powerprofilesctl` | Profil daya dan mode grafis |
| `nvidia-smi` | Detail GPU NVIDIA |

## Pemakaian

### Tampilan interaktif

```bash
sehat
```

| Tombol | Fungsi |
|---|---|
| `1`–`7` | Pindah tab |
| `r` | Muat ulang data |
| `s` | Simpan snapshot ke riwayat |
| `q` | Keluar |
| `Ctrl+P` | Palet perintah |

| Tab | Isi |
|---|---|
| 1 Ringkasan | 8 kartu status berwarna (hijau aman, biru info, kuning perlu perhatian, merah serius), lalu daftar temuan beserta saran dan perintah perbaikannya |
| 2 CPU & Suhu | Grafik suhu, kecepatan, daya, dan kipas yang diperbarui tiap detik. Tombol tes beban 30 atau 60 detik. |
| 3 Disk & SSD | Ruang disk, TRIM, SMART. Tombol tes kecepatan disk, cek SMART, TRIM sekarang, dan TRIM harian. |
| 4 Baterai & Daya | Ganti profil daya, mode grafis, dan batas charge (pilihan aktif berwarna hijau). Tombol perbaikan EPP asusd dan fsck `/boot/efi`. |
| 5 Bersih-bersih | Daftar yang bisa dihapus beserta ukurannya. Pilih baris dengan tombol panah, lalu bersihkan. |
| 6 Log | Crash WiFi, segfault, service gagal, dan riwayat boot |
| 7 Riwayat | Semua snapshot, tes beban, tes disk, dan hasil SMART yang tersimpan |

Data yang lambat diambil (log, Docker, update) dimuat di latar belakang, jadi tampilan langsung bisa dipakai.

<details>
<summary><b>Screenshot setiap tab</b></summary>

**Ringkasan**

![Tab Ringkasan](docs/screenshots/ringkasan.png)

**CPU & Suhu**

![Tab CPU & Suhu](docs/screenshots/cpu.png)

**Disk & SSD**

![Tab Disk & SSD](docs/screenshots/disk.png)

**Baterai & Daya**

![Tab Baterai & Daya](docs/screenshots/daya.png)

**Bersih-bersih**

![Tab Bersih-bersih](docs/screenshots/bersih.png)

**Riwayat**

![Tab Riwayat](docs/screenshots/riwayat.png)

</details>

### Perintah CLI

```bash
sehat report            # laporan teks: status + temuan & saran
sehat json              # semua data mentah sebagai JSON (snapshot, logs, docker, updates, smart_last)
sehat stress            # tes beban CPU 30 detik
sehat stress -s 60      # tes beban CPU 60 detik
sehat disk              # tes kecepatan disk (menulis ~3,5 GB)
sehat snapshot          # simpan ringkasan kondisi sekarang ke riwayat
sehat --version
```

Contoh mengambil satu angka dari JSON:

```bash
sehat json | jq '.snapshot.battery.health_pct'
```

## Tes beban CPU

Tes ini membebani semua thread CPU (`openssl speed -multi`) selama 30 atau 60 detik. Selama tes, suhu, kecepatan, daya, dan kipas dicatat setiap detik. Setelah itu ada jeda pendinginan 10 detik. Proses beban berjalan di process group sendiri dan selalu dimatikan di akhir, juga kalau tes dihentikan dengan tombol Stop atau `Ctrl+C`.

Hasilnya:

- suhu maksimum dan berapa detik sampai tembus 90°C;
- daya rata-rata dan kecepatan rata-rata di paruh kedua tes (setelah boost awal habis);
- jumlah throttle selama tes;
- kesimpulan dalam satu kalimat. Di tampilan interaktif, hasilnya juga dibandingkan dengan tes sebelumnya.

Cara membaca hasilnya: kalau CPU tembus 90°C padahal dayanya masih di bawah 60 W, pendinginan yang menahan performa (debu di kipas atau pasta termal kering), bukan CPU-nya.

## Tes kecepatan disk

Enam tes `fio`, mirip CrystalDiskMark: baca dan tulis berurutan 1M Q8, acak 4K Q32T4, dan acak 4K Q1. File tes 1 GB dibuat di `~/.cache/sehat/`, lalu dihapus di akhir, juga kalau tes dibatalkan.

Satu kali tes menulis sekitar 3,5 GB, jadi jangan dijalankan terlalu sering di SSD QLC. Tes butuh ruang kosong minimal 8 GiB. Hasilnya kurang akurat kalau ada build atau unduhan yang sedang berjalan.

Kalau tulis berurutan jauh lebih lambat dari tulis acak, kemungkinan besar cache SLC sedang penuh atau TRIM sudah lama tidak jalan. Jalankan TRIM dari tab 3, tunggu beberapa menit, lalu tes lagi.

## Bersih-bersih

Tab 5 memindai cache dan hasil build:

| Jenis | Contoh | Aksi |
|---|---|---|
| cache | Cache build Go, npm, pnpm store, pip, conda, thumbnail, tempat sampah | Dihapus dengan perintah resmi alatnya (`go clean -cache`, `pnpm store prune`, dan seterusnya) |
| hasil build | Folder `target/` Rust ≥ 200 MB | Folder dihapus. Ditolak kalau ada proses yang sedang berjalan di proyek itu. |
| docker | Build cache, image tak terpakai | `docker builder prune -a -f`, `docker image prune -a -f` |
| sudo | Log sistem (journal) | `journalctl --vacuum-size=200M` di terminal asli |
| info saja | Volume Docker, container berhenti, model HuggingFace, browser Playwright, Flatpak, Steam, file besar di Downloads | Hanya ditampilkan, tidak pernah dihapus oleh tool ini |

Folder `target/` dicari di `~/Dev`, `~/Project`, `~/Projects`, `~/projects`, `~/code`, `~/src`, `~/repos`, dan `~/workspace`. Untuk memakai folder lain, isi `SEHAT_DEV_ROOTS` dengan daftar folder yang dipisah titik dua, misalnya `SEHAT_DEV_ROOTS=~/kerja:~/oss sehat`.

Setiap pembersihan minta konfirmasi dulu dan menampilkan perintah yang akan dijalankan.

## Riwayat

Semua hasil disimpan di `~/.local/share/sehat/history.jsonl`, satu baris JSON per entri. Lokasinya bisa diganti lewat variabel `SEHAT_HOME`.

```json
{"ts": "2026-12-09T10:18:19+08:00", "kind": "snapshot", "data": {"battery_health_pct": 55.7, "disk_used_pct": 51.9, "...": "..."}}
```

| `kind` | Isi |
|---|---|
| `snapshot` | Ringkasan kondisi: kesehatan baterai, disk terpakai, suhu CPU saat santai, profil daya, laju tulis per hari, crash WiFi |
| `stress` | Hasil tes beban CPU |
| `disk` | Hasil tes kecepatan disk |
| `smart` | Hasil cek SMART |

Riwayat dipakai untuk membandingkan tes baru dengan tes sebelumnya, melihat tren kesehatan baterai, dan menghitung perkiraan umur SSD. Tampilan interaktif menyimpan snapshot otomatis kalau snapshot terakhir sudah lebih dari 20 jam. Entri dengan field `source` adalah hasil ukur manual yang dipakai sebagai patokan awal.

Supaya snapshot tersimpan setiap hari walaupun `sehat` jarang dibuka, pasang timer systemd user:

```ini
# ~/.config/systemd/user/sehat-snapshot.service
[Unit]
Description=sehat: simpan snapshot harian

[Service]
Type=oneshot
ExecStart=%h/.local/bin/sehat snapshot
```

```ini
# ~/.config/systemd/user/sehat-snapshot.timer
[Unit]
Description=sehat: snapshot harian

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

## Aturan temuan

Temuan diurutkan dari yang paling serius: merah (serius), kuning (perlu perhatian), biru (info), hijau (aman).

| Area | Kuning | Merah |
|---|---|---|
| Disk | Terpakai ≥ 80%, atau TRIM terjadwal mati | Terpakai ≥ 90% |
| SSD | Aus ≥ 70%, cadangan blok ≤ ambang + 10, atau perkiraan umur < 18 bulan | Aus ≥ 90%, ada media error, critical warning, atau cadangan blok ≤ ambang |
| Baterai | Kesehatan < 60% (info kalau < 80%) | |
| CPU | Suhu saat santai ≥ 70°C (nilai tengah beberapa detik, beban < 1), atau tes beban terakhir ≥ 90°C di bawah 60 W | |
| Daya | asusd memetakan profil Balanced ke EPP Performance | |
| RAM | RAM tersedia < 10%, PSI memori > 5, atau swap terpakai > 50% | |
| WiFi | Crash ≥ 10 kali dalam 7 hari (info kalau lebih sedikit), atau watchdog WiFi gagal memulihkan | |
| Log | Ada service gagal, OOM (kehabisan RAM), atau mati tidak normal tercatat di log | |

Info lain yang dilaporkan: TRIM masih mingguan, SMART belum dicek atau sudah lebih dari 30 hari, mati tidak normal bertambah, batas charge di atas 80% saat selalu dicolok, profil Performance, mode grafis NVIDIA, GPU menyala karena dipakai aplikasi, compiler crash, `/boot/efi` kotor, Docker bisa dihemat > 10 GB, dan volume Docker tak terpakai > 5 GB.

Perkiraan umur SSD dihitung dari persen aus terakhir, TB yang sudah ditulis, dan laju tulis sejak boot. Laju hanya dihitung kalau laptop sudah menyala lebih dari 2 jam, karena di awal boot angkanya belum stabil.

## Kompatibilitas

| Bagian | Status |
|---|---|
| Intel + NVIDIA, ASUS TUF Gaming F15, Pop!_OS 24.04 | ✅ Dipakai sehari-hari dan diuji |
| Suhu CPU AMD (`k10temp`, `zenpower`) | 🟡 Didukung, belum diuji di hardware asli |
| Kipas ThinkPad, Dell, HP, Mac (`thinkpad`, `dell_smm`, `hp`, `applesmc`) | 🟡 Didukung, belum diuji di hardware asli |
| Jumlah throttle CPU | Intel saja (`thermal_throttle`) |
| Daya CPU | Kalau RAPL tersedia (`/sys/class/powercap/intel-rapl:0`) |
| SMART | SSD NVMe saja |
| Crash WiFi per hari | Butuh service watchdog yang menulis ke journal dengan tag `mt7921-watchdog`. Tanpa itu, tab Log tetap menampilkan jumlah pesan `chip reset failed` dari log kernel (driver WiFi MediaTek mt7921). |

Laptop lain? Silakan [buka issue](https://github.com/ilhamdean/sehat/issues/new/choose) dengan isi `/sys/class/hwmon/*/name`, supaya dukungannya bisa ditambah.

## Keamanan

- Pengumpulan data hanya membaca. Tidak ada yang diubah sampai kamu menekan tombol.
- Tes beban, tes disk, ganti mode grafis, bersih-bersih, dan semua aksi sudo minta konfirmasi dulu dan menampilkan perintah yang akan dijalankan.
- Ganti profil daya dan batas charge langsung berlaku tanpa konfirmasi, karena tinggal klik pilihan lain untuk mengembalikannya.
- Aksi yang butuh root (cek SMART, TRIM, perbaikan EPP, fsck, vacuum journal) dijalankan di terminal asli lewat `sudo`. Password diketik langsung ke `sudo`, tidak pernah lewat tool ini.
- Ganti mode grafis baru berlaku setelah reboot.
- Bersih-bersih hanya menghapus data yang bisa dibuat ulang. Lihat [Bersih-bersih](#bersih-bersih).

## Pengembangan

```bash
git clone https://github.com/ilhamdean/sehat.git
cd sehat
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/python -m pytest -q
```

Test tidak menyentuh hardware dan tidak butuh sudo. Tampilan interaktif dites headless dengan Pilot bawaan Textual dan probe palsu (`tests/fixtures.py`).

| File | Isi |
|---|---|
| `sehat/collect.py` | Pengumpul data (hanya membaca) dan parser output perintah |
| `sehat/insights.py` | Semua aturan temuan dan saran |
| `sehat/bench.py` | Tes beban CPU dan tes disk |
| `sehat/clean.py` | Pemindaian dan pembersihan |
| `sehat/history.py` | Riwayat JSONL |
| `sehat/report.py` | Laporan teks |
| `sehat/cli.py` | Perintah CLI |
| `sehat/app.py` | Tampilan interaktif (Textual) |

Panduan kontribusi ada di [CONTRIBUTING.md](CONTRIBUTING.md), catatan perubahan di [CHANGELOG.md](CHANGELOG.md), dan aturan untuk agen AI di [AGENTS.md](AGENTS.md).

## Lisensi

[MIT](LICENSE) © 2026 Ilham Dean Abdillah
