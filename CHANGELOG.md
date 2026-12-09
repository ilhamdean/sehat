# Changelog

Format mengikuti [Keep a Changelog](https://keepachangelog.com/id-ID/1.1.0/), versi mengikuti [Semantic Versioning](https://semver.org/lang/id/).

## [0.1.0] - 2026-12-09

Rilis pertama.

### Ditambahkan
- Tampilan interaktif dengan 7 tab: Ringkasan, CPU & Suhu, Disk & SSD, Baterai & Daya, Bersih-bersih, Log, Riwayat.
- Perintah `report`, `json`, `stress`, `disk`, dan `snapshot`.
- Temuan dan saran otomatis untuk disk, SSD, baterai, CPU, daya, GPU, RAM, log, update, dan Docker.
- Tes beban CPU dan tes kecepatan disk (fio), dengan hasil yang dibandingkan dengan tes sebelumnya.
- Bersih-bersih untuk data yang bisa dibuat ulang (cache build, cache paket, folder `target/` Rust, image Docker).
- Riwayat JSONL untuk tren baterai, umur SSD, dan hasil tes.
- Dukungan suhu CPU Intel (`coretemp`) dan AMD (`k10temp`, `zenpower`), serta kipas dari driver asus, thinkpad, dell_smm, hp, dan applesmc.

[0.1.0]: https://github.com/ilhamdean/sehat/releases/tag/v0.1.0
