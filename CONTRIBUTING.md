# Berkontribusi

Terima kasih sudah mau membantu. Issue dan pull request dalam bahasa Indonesia atau Inggris sama-sama diterima (issues and pull requests in English are welcome too).

## Menyiapkan lingkungan

```bash
git clone https://github.com/ilhamdean/sehat.git
cd sehat
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/python -m pytest -q
```

Test tidak menyentuh hardware dan tidak butuh sudo, jadi aman dijalankan di laptop mana pun.

## Aturan kode

- Pengumpul data di `sehat/collect.py` hanya membaca. Parser output perintah dibuat sebagai fungsi murni `parse_*` dan diberi test dengan contoh output asli.
- Semua aturan temuan ada di `sehat/insights.py`, bukan di tampilan. Setiap ambang batas butuh alasan di komentar.
- Bersih-bersih hanya boleh menghapus data yang bisa dibuat ulang. Data pengguna (volume Docker, model, game) cukup ditampilkan.
- Aksi yang mengubah sistem harus lewat dialog konfirmasi. Aksi root dijalankan lewat `sudo` di terminal asli.
- Teks untuk pengguna ditulis dalam bahasa Indonesia; kode dan komentar dalam bahasa Inggris.

Detail arsitektur ada di [AGENTS.md](AGENTS.md).

## Dukungan hardware baru

Paling membantu kalau kamu menyertakan isi file yang relevan, misalnya:

```bash
for d in /sys/class/hwmon/hwmon*; do echo "$d: $(cat $d/name)"; ls $d | grep -E 'temp|fan'; done
```
