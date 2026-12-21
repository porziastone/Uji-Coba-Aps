# Menaikkan Meja Inspirasi ke internet (gratis: Render + Supabase + cron-job.org)

Satu layanan Render untuk semua brand. Setiap brand login dengan akunnya sendiri dan hanya melihat datanya sendiri:

| Brand | Nama akun | Kata sandi diisi di |
|---|---|---|
| Sanubari | `sanubari` | `MEJA_PASSWORD_SANUBARI` |
| Porzia | `porzia` | `MEJA_PASSWORD_PORZIA` |

Pembagian tugas:

- **Render** (gratis) menjalankan aplikasinya. Disk Render gratis terhapus setiap mulai ulang, jadi data tidak disimpan di sana.
- **Supabase** (gratis) menyimpan semua data: database (posting, usulan, video, koneksi FB/IG, kunci AI) dan berkas
  (foto, suara, musik, video).
- **cron-job.org** (gratis) memanggil aplikasi tiap 5 menit. Tujuannya supaya Render tidak tertidur dan posting
  terjadwal tetap terkirim.

## 1. Supabase: tempat data

1. Buka supabase.com → **Start your project** → masuk dengan GitHub.
2. **New project**. Nama bebas (mis. `meja-inspirasi`). Buat **Database Password** yang kuat dan simpan.
   Region: **Southeast Asia (Singapore)**.
3. Setelah project jadi, catat tiga hal berikut:
   - **DATABASE_URL**: tombol **Connect** di atas → pilih **Session pooler** → salin URI
     (`postgresql://postgres.xxxx:[YOUR-PASSWORD]@aws-…pooler.supabase.com:5432/postgres`).
     Ganti `[YOUR-PASSWORD]` dengan Database Password tadi.
     Wajib **Session pooler (port 5432)**, bukan Direct connection dan bukan Transaction pooler (6543).
   - **SUPABASE_URL**: Project Settings → **Data API** → Project URL (`https://xxxx.supabase.co`).
   - **SUPABASE_SERVICE_KEY**: Project Settings → **API Keys** → kunci **service_role** (tab *Legacy API keys*)
     atau **secret key**. Kunci ini bisa membuka semua data, jadi jangan dibagikan atau di-commit ke GitHub.

Tabel dan tempat berkas (bucket `meja`) dibuat otomatis oleh aplikasi saat pertama jalan.

## 2. Render: menjalankan aplikasi

1. Buka render.com → masuk dengan GitHub → **New** → **Web Service** → pilih repo ini.
2. Isi:
   - **Root Directory**: `meja-inspirasi`
   - **Language**: Docker
   - **Branch**: `main`
   - **Region**: Singapore
   - **Instance Type**: **Free**
3. **Environment Variables**:

   | Nama | Isi |
   |---|---|
   | `MEJA_BRANDS` | `sanubari,porzia` |
   | `MEJA_PASSWORD_SANUBARI` | kata sandi akun sanubari (min. 10 karakter) |
   | `MEJA_PASSWORD_PORZIA` | kata sandi akun porzia (min. 10 karakter) |
   | `DATABASE_URL` | dari Supabase (langkah 1) |
   | `SUPABASE_URL` | dari Supabase |
   | `SUPABASE_SERVICE_KEY` | dari Supabase |
   | `MEJA_CRON` | kode rahasia acak (min. 20 karakter), dipakai di langkah 3 |

4. **Advanced** → **Health Check Path**: `/sehat`.
5. **Deploy Web Service**. Pemasangan pertama sekitar 5 menit. Kalau log menampilkan
   `Meja Inspirasi online untuk sanubari, porzia … (database: Postgres, berkas: Supabase Storage)`, berarti berhasil.
   Alamatnya tertera di atas, mis. `https://meja-inspirasi.onrender.com`.

## 3. cron-job.org: supaya tidak tertidur

1. Daftar gratis di cron-job.org → **Create cronjob**.
2. URL: `https://<alamat-render>/cron/<isi MEJA_CRON>`
3. Jadwal: **every 5 minutes** → simpan.

Tanpa langkah ini Render tertidur setelah 15 menit tanpa pengunjung, dan posting terjadwal tidak terkirim
sampai ada yang membuka aplikasinya.

## 4. Mulai memakai

Buka alamat Render, login sebagai `sanubari`, lalu isi menu **Koneksi** (Facebook/Instagram dan kunci AI GetRun)
dan **Strategi**. Ulangi untuk `porzia`. Data di laptop tidak ikut naik.

Setiap `git push` ke `main` otomatis memasang versi baru. Data aman di Supabase.

## Batas versi gratis (perlu diketahui)

- **Merakit video lambat**: Render gratis hanya 0,1 CPU, jadi video 60 detik butuh sekitar 10–15 menit.
  Biarkan halaman video terbuka sampai selesai. Jika server mulai ulang di tengah jalan (mis. ada push baru),
  tekan **Rakit video** lagi. Di laptop, merakit tetap 1–2 menit.
- **Penyimpanan berkas 1 GB**: satu video 60 detik sekitar 30 MB. Hapus video lama yang sudah diunduh/diposting.
  Batas satu berkas 50 MB.
- **Jam Render gratis 750 jam per bulan**: cukup untuk satu layanan menyala terus. Jangan membuat layanan gratis
  kedua di akun Render yang sama.
- **Pertama dibuka setelah tertidur**: halaman bisa butuh sekitar 1 menit untuk muncul (bila cron belum dipasang).
- **Ganti kata sandi**: ubah `MEJA_PASSWORD_…` di Render → Environment. Render memasang ulang otomatis.
- **Lihat masalah**: Render → layanan → **Logs**.

## Menambah brand baru

Tambahkan nama di `MEJA_BRANDS` (mis. `sanubari,porzia,merekbaru`) dan buat `MEJA_PASSWORD_MEREKBARU`.
Strategi bawaan bisa diletakkan di `data-merekbaru/brand.json` di repo.
