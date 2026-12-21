# Menaikkan Meja Inspirasi ke internet (Render)

Semua pengaturan ada di `render.yaml` (di folder utama repo). Isinya dua layanan terpisah, masing-masing
dengan login, data, dan alamat sendiri:

| Layanan | Nama akun | Alamat (dibuat Render) |
|---|---|---|
| `meja-sanubari` | `sanubari` | `https://meja-sanubari.onrender.com` (atau mirip) |
| `meja-porzia` | `porzia` | `https://meja-porzia.onrender.com` (atau mirip) |

Setelah terpasang, setiap `git push` ke branch `main` otomatis memperbarui kedua layanan.
Saat pembaruan, aplikasi berhenti beberapa detik (layanan yang memakai disk tidak bisa tanpa jeda).

## Biaya (cek harga terbaru di render.com/pricing)

Paket `0.5c-512mb` sekitar US$7/bulan per layanan, ditambah disk 5 GB sekitar US$1,25/bulan.
Total dua brand sekitar US$17/bulan. Bayar dengan kartu kredit/debit internasional.

## Memasang pertama kali

1. Pastikan perubahan terbaru sudah di-push ke `main` di GitHub.
2. Buka render.com → **Sign in with GitHub**, izinkan Render membaca repo ini.
3. **New** → **Blueprint** → pilih repo ini → Render membaca `render.yaml`.
4. Render meminta isi `MEJA_PASSWORD` untuk tiap layanan. Isi kata sandi yang berbeda, minimal 10 karakter.
5. **Apply / Deploy Blueprint**. Pemasangan pertama sekitar 3–5 menit per layanan.
6. Buka alamat tiap layanan (tertera di dashboard), login, lalu isi lagi menu **Koneksi**
   (Facebook/Instagram dan kunci AI GetRun). Data di laptop tidak ikut naik.
   Strategi brand Porzia dari `data-porzia/brand.json` otomatis dipakai saat pertama jalan.

## Sehari-hari

- **Ganti kata sandi**: dashboard layanan → **Environment** → ubah `MEJA_PASSWORD` → simpan.
  Render memasang ulang otomatis; semua orang harus login lagi.
- **Lihat masalah**: dashboard layanan → **Logs** (isi yang sama juga tersimpan di `/app/data/log.txt`).
- **Rakit video gagal atau aplikasi mulai ulang sendiri saat merakit**: memori kurang. Di `render.yaml`
  ganti `plan: 0.5c-512mb` menjadi `1c-2g` untuk layanan itu, lalu push.
- **Cadangan data**: Render menyimpan salinan disk tiap 24 jam selama 7 hari.
- Jadwal posting memakai jam WIB (sudah diatur di Dockerfile).

## Pindah ke VPS nanti

Dockerfile yang sama bisa dipakai di server mana pun:

```sh
docker build -t meja meja-inspirasi
docker run -d --restart unless-stopped -p 127.0.0.1:8000:10000 -e PORT=10000 -v meja-sanubari:/app/data \
  -e MEJA_BRAND=sanubari -e MEJA_USER=sanubari -e MEJA_PASSWORD='…' meja
```

Pasang HTTPS di depannya (mis. Caddy atau nginx). Tanpa HTTPS, login hanya bisa dipakai dengan `MEJA_HTTP=1`,
dan itu tidak aman.
