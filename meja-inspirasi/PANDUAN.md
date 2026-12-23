# Panduan Penggunaan Meja Inspirasi

Meja Inspirasi adalah meja kerja media sosial untuk **Sanubari Container** dan **Porzia Stone**. Dari satu tempat Anda bisa:

- merencanakan konten sebulan (Kalender konten),
- membuat gambar dengan AI,
- membuat video Reels,
- menjadwalkan posting ke **Facebook** dan **Instagram**, yang lalu terkirim otomatis walaupun laptop Anda mati.

> Alamat: **https://meja.jcdigital.co.id**
> Setiap brand punya akun sendiri: `sanubari` dan `porzia`. Data, foto, kunci, dan jadwal kedua brand terpisah.

---

## Daftar isi

1. [Masuk dan peta menu](#1-masuk-dan-peta-menu)
2. [Persiapan, cukup sekali](#2-persiapan-cukup-sekali)
3. [Alur kerja utama: dari kalender sampai tayang](#3-alur-kerja-utama-dari-kalender-sampai-tayang)
4. [Fitur lain](#4-fitur-lain)
5. [Setelah konten tayang](#5-setelah-konten-tayang)
6. [Biaya](#6-biaya)
7. [Kalau ada masalah](#7-kalau-ada-masalah)
8. [Aturan keamanan](#8-aturan-keamanan)
9. [Yang belum tersedia](#9-yang-belum-tersedia)
10. [Untuk pengelola server (Rizky)](#10-untuk-pengelola-server-rizky)

---

## 1. Masuk dan peta menu

1. Buka **https://meja.jcdigital.co.id**.
2. Isi nama akun (`sanubari` atau `porzia`) dan kata sandinya, lalu klik **Masuk**.
3. Nama brand yang aktif tampil di kiri atas. Untuk pindah brand, klik **Keluar**, lalu masuk dengan akun brand yang lain.

**Menu di sebelah kiri:**

| Menu | Gunanya |
|---|---|
| **Ringkasan** | Halaman depan: status koneksi, jumlah posting terjadwal, dan 5 posting terakhir |
| **Usulan konten** | AI membuat 5 ide konten lengkap dengan caption |
| **Video Reels** | Membuat video Reels dari ide konten dan foto |
| **Riset & tren** | Tren dari berita asli sebulan terakhir, lengkap dengan link sumbernya |
| **Strategi brand** | Data brand yang dibaca AI: produk, target, gaya bahasa, hashtag |
| **Kalender konten** | Rencana posting bulanan dari file CSV, tempat kerja utama |
| **+ Buat posting manual** | Posting satu foto atau carousel tanpa lewat kalender |
| **Jadwal & riwayat** | Semua posting: yang menunggu, terkirim, atau gagal |
| **Galeri foto** | Semua foto proyek dan hasil Render AI |
| **Koneksi FB, IG & AI** | Sambungan ke Facebook/Instagram dan kunci AI |

Bagian *Tahap berikutnya* (Inbox pesan) belum aktif.

---

## 2. Persiapan, cukup sekali

Lakukan untuk **setiap brand** (Sanubari dan Porzia masing-masing).

### 2.1 Sambungkan Facebook dan Instagram

Menu **Koneksi FB, IG & AI**, bagian atas.

1. Siapkan tiga hal dari situs **Meta for Developers**: **App ID**, **App Secret**, dan **Kunci akses (User Access Token)**.
2. Tempel ketiganya di kolomnya masing-masing, lalu klik **Sambungkan**.
3. Pilih Page Facebook brand Anda, lalu klik **Pakai Page ini**.
4. Kalau berhasil muncul **Tersambung ✓**, beserta nama Page, jumlah pengikut, dan akun Instagram yang terhubung.

- Klik **Tes koneksi** kapan saja untuk memastikan sambungan masih aktif.
- Kalau muncul pesan *"Kunci akses kedaluwarsa"*, ulangi langkah di atas dengan kunci baru. Tombolnya bernama **Sambungkan ulang**.
- Instagram harus akun **bisnis/kreator** yang sudah terhubung ke Page Facebook brand itu.

### 2.2 Isi kunci AI

Masih di menu **Koneksi**, bagian *Kunci AI*. Ada dua penyedia dengan tugas berbeda:

| Penyedia | Dipakai untuk | Biaya |
|---|---|---|
| **Gemini** (Google AI Studio) | Teks: usulan, caption, naskah video. Juga suara narasi video | Ada kuota gratis |
| **GetRun** | **Gambar** Render AI di Kalender | Saldo, ± Rp400 per gambar |

**Gemini:**
1. Buka **aistudio.google.com**, pilih **Kunci API**, lalu salin kunci (ikon salin).
2. Tempel di kolom **Kunci API Gemini**, lalu simpan.
3. **Model Gemini untuk teks:** pilih yang bertuliskan **Flash** (cepat, kuota gratis paling besar).
4. **Suara narasi untuk video Reels:** pilih suara, misalnya *Charon* atau *Sulafat*.
5. Klik **Tes AI**. Kalau berhasil muncul *"AI teks berfungsi ✓"*.

**GetRun:**
1. Masuk ke **getrun.id**, isi saldo (bisa QRIS), lalu buat **API key**. Awalannya `run_live_…`.
2. Tempel di kolom **Kunci API GetRun**, lalu klik **Simpan & cek saldo**.

> Kolom kunci yang sudah terisi boleh dikosongkan saat menyimpan ulang. Kunci lama tetap dipakai.

### 2.3 Sambungkan Google Drive & Sheets (untuk Autopilot penuh)

Menu **Koneksi → Google Drive & Sheets**. Ini cukup sekali per brand, memakai Gmail biasa.

**A. Buat "kunci aplikasi" di Google Cloud (gratis):**
1. Buka **console.cloud.google.com**, lalu buat project (misalnya "Meja Inspirasi").
2. **APIs & Services → Library**: cari **Google Drive API**, lalu klik **Enable**.
3. **OAuth consent screen**: pilih **External**, isi nama aplikasi dan email, lalu simpan. Klik **Publish app** supaya sambungan tidak putus setiap 7 hari.
4. **Credentials → Create credentials → OAuth client ID**, pilih jenis **Web application**. Di **Authorized redirect URIs**, tempel alamat yang tertera di kartu Google pada halaman Koneksi (`https://meja.jcdigital.co.id/google/kembali`).
5. Salin **Client ID** dan **Client Secret** ke kartu Google, lalu klik **Simpan & sambungkan**.
6. Login dengan Gmail Anda. Google akan menampilkan *"aplikasi belum diverifikasi"*: klik **Lanjutan → Buka (tidak aman)**. Aplikasi itu milik Anda sendiri. **Centang izin Google Drive**.

**B. Tempel dua link, lalu klik Simpan & cek:**
- **Link Google Sheets**: buka tab worksheet jadwal, lalu salin alamat dari browser (yang mengandung `#gid=`).
- **Link folder induk Google Drive**, misalnya folder "Porzia Konten".

**C. Aturan folder Drive:**
- Di dalam folder induk ada subfolder sesuai kolom **Folder Drive** di worksheet, misalnya `Minggu 2 (11-17 Jan)`. Subfolder yang belum ada akan dibuat aplikasi.
- **Foto/video asli** diberi nama **berawalan nomor konten**:
  - `31 - 21 Jan - Stok Slab.jpg`, lalu `31 - 21 Jan - Stok Slab (2).jpg` untuk carousel (diurutkan sesuai nama),
  - `21 - 14 Jan - Sample Bazebba.mp4` untuk Reel video asli. Video diposting apa adanya: 9:16, 3–90 detik.
- **Hasil buatan aplikasi** (gambar AI, video Reel) otomatis disalin ke subfolder itu dengan nama dari kolom **Nama File**.

### 2.4 Lengkapi Strategi brand

Menu **Strategi brand**. AI membaca halaman ini setiap kali membuat ide, caption, dan naskah. Semakin jelas isinya, semakin pas hasilnya.

Isi atau periksa: **Nama brand, Tentang brand, Produk & layanan, Target pelanggan, Gaya bahasa, Pantangan** (hal yang tidak boleh ditulis AI), **Kata kunci SEO, Hashtag andalan, Website**. Lalu klik **Simpan**.

---

## 3. Alur kerja utama: dari kalender sampai tayang

Ringkasnya:

```
Worksheet Google Sheets (sinkron otomatis) atau CSV → Kalender → (Autopilot mengerjakan sisanya, lihat 3.6) → Render AI gambar
   ├─ Feed (foto/carousel) → Unggah hasil → terjadwal otomatis
   └─ Reel → Buat Reel → Rakit video → Jadwalkan Reel → terjadwal otomatis
→ Tayang di FB & IG (+ komentar pertama + label AI di Instagram)
```

### 3.1 Siapkan file CSV jadwal

Buat jadwal di Google Sheets, lalu unduh lewat **File → Download → CSV**. Judul kolom yang dikenali:

| Kolom | Contoh isi | Wajib? |
|---|---|---|
| **No** | 12 | disarankan |
| **Hari, Tanggal & Jam** | `Jumat, 8 Jan 2027 · 19.00` | **wajib** |
| **Format** | `Feed (4:5)`, `Carousel`, `Reel (9:16)` | **wajib** |
| **Produk / Topik** | Top Kitchen Island Marmer Travertine | **wajib** |
| **Target** | B2C (pemilik rumah) | – |
| **Bahan** | `AI gambar + Meja Inspirasi` atau `Foto asli` | penting* |
| **AI Prompt / Panduan Rekam & Edit** | prompt gambar | penting* |
| **Caption** | caption siap tayang | **wajib** untuk posting |
| **Komentar Pertama** | info tambahan dan link | – |
| **Status** | Belum / Siap Render / Selesai | – |
| **Folder**, **Nama File**, **Catatan** | bebas | – |

\* **Bahan** yang mengandung kata **"AI"** memunculkan kotak **Render AI**. Untuk Reel, tulis prompt per gambar dengan awalan `Gambar A: …`, `Gambar B: …`, `Gambar C: …`, sehingga satu baris prompt menjadi satu kotak gambar.

**Reel dari gambar Feed/Carousel (tanpa biaya gambar baru):** di kolom prompt baris Reel, tulis `Ambil gambar dari: 14, 15` (nomor konten di bulan yang sama). Autopilot menunggu gambar konten itu jadi, lalu memakai maksimal 5 gambar sesuai urutan untuk latar Reel. Sisi kiri dan kanan gambar 4:5 terpotong sekitar 30%, jadi objek utama sebaiknya di tengah. Kalau konten sumbernya gagal, Reel ikut menunggu.

### 3.2 Impor ke Kalender

> **Sudah menyambungkan Google Sheets?** Langkah ini tidak perlu. Kalender **disinkron otomatis setiap 3 jam** dari worksheet. Untuk sinkron segera, klik **↻ Sinkronkan sekarang** di Kalender konten.
> Dalam mode worksheet: baris yang diubah ikut diperbarui, dan **baris mendatang yang dihapus dari worksheet ikut terhapus dari kalender** (jadwalnya dibatalkan). Konten yang sudah terjadwal tidak diubah.


1. Menu **Kalender konten**, klik **Pilih file CSV…**, pilih file, lalu klik **Impor**.
2. Muncul pesan *"Impor selesai: X konten baru, Y diperbarui"*.
3. Pilih bulan lewat tombol bulan (misalnya **Januari 2027**). Konten dikelompokkan per minggu.

**Aturan impor ulang:**
- Mengimpor ulang file yang sama **aman**. Baris dengan **tanggal + topik** yang sama diperbarui, tidak menjadi dobel.
- Kalau **topik atau tanggal diganti** di CSV, baris itu dianggap konten baru. **Hapus dulu baris lama** di kalender (tombol **Hapus** di kanan baris), baru impor.
- Baris yang **sudah terjadwal** tidak diubah oleh impor.

Di setiap baris Anda bisa:
- mengubah status lewat pilihan di kanan (Belum / Siap Render / Selesai / Diposting manual),
- membuka **Lihat caption & komentar**, lalu menyalinnya dengan **Salin caption** atau **Salin komentar**.

### 3.3 Render AI: membuat gambar

Untuk baris dengan Bahan "AI", ada kotak **Gambar A, B, C** (Reel 9:16) atau satu kotak **Gambar** (Feed 4:5).

1. (Disarankan) Di pilihan **"Tanpa foto contoh batu"**, pilih foto sample asli dari Galeri, misalnya foto slab Travertine. AI akan meniru motif dan warna batunya.
   *Foto sample harus sudah diunggah dulu ke Galeri foto.*
2. Klik **🎨 Render semua 3 gambar**, atau **🎨 Render** di bawah satu kotak saja.
3. Kotak berubah menjadi **"⏳ Sedang dibuat…"**. **Biarkan halaman tetap terbuka.** Sekitar 30 detik per gambar, gambar muncul sendiri.
4. Kalau hasilnya kurang pas:
   - **↻ Ulang** untuk membuat ulang gambar di kotak itu (biaya lagi ± Rp400),
   - **✕** untuk membuang gambar dari kotak (foto tetap ada di Galeri).

Semua hasil render otomatis masuk **Galeri foto** dengan judul seperti `12A Top Kitchen Island … (AI)`. Status baris berubah menjadi **Selesai**.

> Teks prompt tersimpan di bagian lipat *"Teks prompt untuk AI"*. Tidak perlu dibaca, gambarnya sudah tampil.

### 3.4 Posting Feed (foto atau carousel) dari kalender

1. Di baris Feed/Carousel, klik **⬆ Unggah hasil**.
2. Centang gambar hasil render yang mau dipakai dan/atau unggah foto lain (JPG/PNG).
   - 1 foto menjadi posting biasa.
   - 2–10 foto menjadi **carousel**, dengan urutan sesuai urutan nama file.
3. (Opsional) Isi **Alt text**. Untuk carousel, tulis satu baris per foto.
4. Centang **Facebook** dan/atau **Instagram**.
5. Klik **Jadwalkan**. Posting akan terkirim otomatis pada tanggal dan jam di kalender, lengkap dengan caption dan **komentar pertama**.
   - Kalau tanggalnya sudah lewat, tombolnya **Kirim sekarang** dan posting terkirim dalam 1 menit.

### 3.5 Reel dari kalender

**Langkah A: buat naskah.**
Di baris Reel, klik **🎬 Buat Reel (naskah AI)**. Tunggu 20–60 detik sampai halaman pindah ke halaman video. Gambar A, B, C hasil render otomatis menjadi foto latar.
Lain kali tombolnya bernama **🎬 Buka Reel** dan membuka video yang sama.

**Langkah B: periksa dan rakit video.** Kerjakan dari atas ke bawah di halaman video:

1. **Teks video**: periksa *Teks besar di layar*, *Poin yang muncul satu per satu*, dan *Narasi*. Ubah kalau perlu.
2. **Foto latar**: biasanya sudah terpilih. Bisa diganti dari Galeri.
3. **Suara narasi**, pilih salah satu:
   - **🔊 Buat suara AI dari narasi** (Gemini),
   - **● Mulai rekam** untuk merekam suara sendiri lewat mikrofon,
   - unggah rekaman dari HP.
   Klik **Simpan perubahan** dulu kalau teks narasi diubah.
4. **Musik latar** (opsional). Pakai musik **bebas royalti**, misalnya dari YouTube Audio Library atau Pixabay Music. Musik berhak cipta bisa membuat video dibisukan Instagram.
5. Klik **🎬 Rakit video** dan tunggu 1–3 menit. Aplikasi tetap bisa dipakai selama menunggu.
6. Setelah muncul **"Video jadi ✓"**, putar videonya untuk mengecek. Tersedia juga **Unduh MP4**.
   Kalau ada yang mau diubah, edit lalu klik **Rakit ulang video**.

**Langkah C: jadwalkan Reel.**
Kembali ke **Kalender konten**, ke baris Reel tersebut.
1. Centang **Facebook** dan/atau **Instagram**.
2. Klik **📅 Jadwalkan Reel**. Reel akan terkirim otomatis pada tanggal dan jam di kalender, beserta caption dan komentar pertama.
   - Kalau tanggalnya sudah lewat, tombolnya **📅 Kirim Reel sekarang**. Unggah dan proses video butuh 2–5 menit.

**Mau posting sendiri lewat HP?** Unduh MP4, unggah lewat aplikasi Instagram/Facebook, tempel caption, lalu klik **✓ Sudah diposting manual** di kalender.

### 3.6 Autopilot: semuanya berjalan sendiri

Dengan Autopilot, Anda cukup **impor worksheet**. Langkah 3.3 sampai 3.5 dikerjakan aplikasi sendiri.

1. Di **Kalender konten**, pada kartu **Autopilot**:
   - centang **Aktif**,
   - pilih **Siapkan H-2** (atau H-1/3/5/7),
   - centang **Facebook** dan/atau **Instagram**,
   - klik **Simpan**.
2. Sejak itu, untuk setiap konten yang tayang dalam 2 hari ke depan, aplikasi bekerja sendiri:
   - membuat **gambar AI** (A, B, C atau 1 gambar Feed),
   - **Feed** langsung **dijadwalkan**,
   - **Reel**: naskah ditulis, suara dibuat, video dirakit, lalu **dijadwalkan**.
3. Kemajuannya tampil di setiap baris dengan tanda 🤖, misalnya *"Membuat 3 gambar AI…"*, *"Merakit video Reel…"*, *"Reel siap ✓ Terjadwal …"*.
4. **Cek hasilnya** (gambar di kotak, video di **Buka Reel**). Kalau ada yang belum boleh tayang, klik **✋ Tahan** di baris itu.
   - Jadwalnya dibatalkan, tetapi gambar dan video tetap tersimpan.
   - Perbaiki dulu (misalnya **↻ Ulang** gambar atau edit Reel), lalu klik **▶ Lanjutkan**. Autopilot menjadwalkannya lagi tanpa membuat ulang.
5. **Tanpa ditahan, konten tayang otomatis** sesuai tanggal dan jam di kalender.

**Tips foto contoh batu:** unggah foto sample asli ke Galeri dengan judul yang mengandung kata **sample** (atau *contoh*/*slab*) **dan nama batunya**, misalnya `sample Travertine`. Autopilot otomatis memakainya supaya motif batu di gambar AI mirip aslinya.

**Catatan:**
- Baris berbahan **foto/video asli** (bukan AI): kalau Google Drive tersambung, Autopilot mengambil filenya dari Drive (lihat 2.3) lalu menjadwalkannya. Kalau file belum ada, baris diberi pesan *"Menunggu foto asli di Google Drive: folder …, nama file berawalan …"*. Tanpa Google Drive, unggah lewat **⬆ Unggah hasil**.
- Setelah terjadwal, baris menampilkan **📁 Tersimpan di Google Drive** (link ke file hasilnya).
- Kalau satu langkah gagal (misalnya saldo GetRun habis), baris diberi pesan ⚠. Autopilot mencoba lagi 30 menit kemudian.
- Konten yang sudah Anda jadwalkan sendiri, atau yang ditandai **Diposting manual**, tidak diubah Autopilot.
- Mematikan Autopilot tidak membatalkan konten yang sudah terjadwal.

### 3.7 Memantau di Jadwal & riwayat

Menu **Jadwal & riwayat** menampilkan semua posting. Lencana **▶ Reel** menandai video, dan **N foto** menandai carousel.

| Status | Artinya |
|---|---|
| **terjadwal** | Menunggu waktu tayang. Bisa **Batalkan** |
| **mengirim** | Sedang dikirim |
| **terkirim** | Berhasil tayang ✓ |
| **sebagian** | Berhasil di satu tempat saja (misalnya FB ✓, IG gagal) |
| **gagal** | Belum tayang. Baca pesannya, perbaiki, lalu klik **Kirim** lagi |

- Tombol **Kirim** mengirim sekarang juga. Yang sudah berhasil tidak dikirim dua kali.
- Pesan hasil di setiap posting menjelaskan apa yang berhasil dan apa yang gagal, termasuk komentar pertama.

---

## 4. Fitur lain

### 4.1 Usulan konten AI (ide harian)

Menu **Usulan konten**.
1. (Opsional) Isi **Arahan tema**, misalnya *"fokus dapur untuk Ramadan"*.
2. Klik **Buat 5 usulan**. Aplikasi mengambil berita sebulan terakhir dari Google News, AI memilih yang cocok, lalu membuat 5 ide, lengkap dengan:
   - Caption Facebook, Instagram, dan **Threads**,
   - teks alt,
   - saran foto/video yang perlu disiapkan,
   - alasan kenapa ide itu cocok sekarang.
3. Untuk setiap ide, pilih:
   - **✓ Setujui**,
   - **✎ Revisi**: tulis catatan untuk AI, lalu klik **Revisi dengan catatan ini**,
   - **Tolak**: catatannya tetap dipakai AI sebagai masukan.
4. Ide yang disetujui bisa langsung:
   - **Pakai untuk posting →**, yang membuka posting manual dengan caption terisi,
   - **🎬 Jadikan video Reels**.

Centang **Riset ulang dari awal** hanya kalau perlu. Normalnya riset hari ini dipakai ulang supaya hemat.

**Dari mana trennya?** Buka menu **Riset & tren**. Setiap tren menampilkan judul berita, media, tanggal, dan linknya.
- Tren tanpa sumber yang cocok dibuang. Kalau tidak ada berita yang cocok, aplikasi mengatakannya dan membuat ide dari data brand saja.
- AI hanya membaca **judul** berita. Buka linknya dulu sebelum memakai angka atau klaim penting.
- Topik yang dicari bisa diubah di **Strategi brand → Topik berita untuk riset tren** (maksimal 10). Kata umum seperti *"tren desain rumah"* hasilnya lebih baik daripada kata yang terlalu khusus.
- Yang dikirim ke Google hanya kata topik dan arahan tema, jadi jangan menulis data pelanggan di arahan tema.
- Kalau data **Laporan** sudah cukup (minimal 5 konten dalam 90 hari), AI juga melihat konten mana yang paling disukai.

### 4.2 Posting manual

Menu **+ Buat posting manual**.
1. **Foto**: pilih dari galeri atau unggah. Pilih 1 foto, atau 2–10 foto untuk carousel. Angka di foto menunjukkan urutannya.
2. **Caption**: Caption Facebook, Caption Instagram (kosongkan kalau sama), Alt text, Komentar pertama.
3. **Terbit ke**: Facebook dan/atau Instagram.
4. **Kapan**: kirim sekarang, atau isi **Tanggal & jam (WIB)**.
5. Klik **Kirim**.

### 4.3 Galeri foto

Menu **Galeri foto**: tempat semua foto proyek dan hasil Render AI.
- Unggah foto JPG/PNG/WEBP. Bisa beberapa sekaligus.
- Foto yang sedang dipakai di posting terjadwal tidak bisa dihapus.
- **Hapus otomatis setelah tayang**: foto dan video yang sudah terkirim lengkap dihapus dari server paling lambat 2 hari kemudian. Syaratnya, salinan yang sama persis masih ada di folder Google Drive. Postingan di Facebook/Instagram dan file di Drive tidak ikut terhapus. Foto yang Anda unggah sendiri ke Galeri, foto contoh (judul berisi *sample*/*contoh*), dan foto yang masih dipakai konten lain tidak dihapus. Bisa dimatikan lewat centang di halaman Galeri.
- Simpan juga **foto sample batu/slab asli** di sini untuk dijadikan "foto contoh" saat Render AI.

### 4.4 Video Reels dari usulan

Menu **Video Reels**. Pilih usulan konten, lalu klik **Tulis naskah video**. Langkah selanjutnya sama dengan [3.5 Langkah B](#35-reel-dari-kalender). Semua video yang pernah dibuat ada di daftar halaman ini (**Buka**, **Unduh MP4**, **Hapus**).

### 4.5 Threads

Aplikasi baru membuat **caption Threads** di Usulan konten. Posting ke Threads untuk sekarang **manual**: salin caption, lalu posting lewat aplikasi Threads.

### 4.5 Laporan

Menu **Laporan** menampilkan hasil 7, 30, atau 90 hari terakhir dari Facebook dan Instagram: jangkauan, suka, komentar, dibagikan, disimpan, pengikut, jenis konten yang paling ditanggapi, dan 5 konten terbaik.
- Data diperbarui sendiri tiap 12 jam, atau klik **↻ Perbarui sekarang**. Angka dari Meta bisa terlambat 1–2 hari.
- Angka jangkauan perlu izin `read_insights` (Facebook) dan `instagram_manage_insights` (Instagram) di aplikasi Meta, lalu kunci akses baru. Tanpa izin itu, jumlah suka dan komentar tetap tampil.
- Untuk Facebook, angka jangkauan hanya diberikan Meta untuk Page dengan minimal 100 suka.

---

## 5. Setelah konten tayang

- **Label AI** ("Dibuat dengan AI") dipasang otomatis di Instagram dan Reel Facebook untuk konten dengan gambar atau suara buatan AI. Pesan hasil menyebut *"+ label AI"*. Kalau pesannya *"nyalakan label AI di aplikasi Instagram"*, buka postingnya, pilih **Edit**, lalu nyalakan **Label AI**. Untuk Feed dan carousel Facebook, Meta belum menyediakan label otomatis. Gambar AI buatan luar yang ditaruh di Drive hanya dikenali kalau kolom **Bahan** menyebut kata **AI**.
- Cek **komentar pertama**. Kalau pesan hasil menyebut *"komentar pertama gagal"*, tempel komentar secara manual (lihat [bagian 7](#7-kalau-ada-masalah)).
- Balas komentar dan DM dari aplikasi FB/IG, karena fitur Inbox belum ada.

---

## 6. Biaya

| Pekerjaan | Penyedia | Perkiraan biaya |
|---|---|---|
| Usulan, caption, naskah | Gemini | Gratis (kuota harian) |
| Suara narasi Reels | Gemini | Gratis (kuota harian) |
| Render gambar AI | GetRun (Seedream) | ± Rp400 per gambar, jadi 1 Reel (3 gambar) ± Rp1.200 |
| Rakit video | Server sendiri | Gratis |
| Posting ke FB & IG | Meta | Gratis |

- Gambar yang **gagal** dibuat GetRun **tidak ditagih**.
- Saldo GetRun bisa dicek di **Koneksi → GetRun** (tombol simpan menampilkan saldo) atau di getrun.id.
- Riwayat dan hasil gambar ada di getrun.id. Hasil di sana **dihapus setelah 7 hari**, tetapi yang sudah masuk Galeri tetap aman.

---

## 7. Kalau ada masalah

| Pesan / gejala | Penyebab | Yang dilakukan |
|---|---|---|
| *"Layanan Gemini sedang sibuk… 503"* | Server Google sedang penuh | Tunggu beberapa menit lalu coba lagi. Aplikasi juga otomatis mencoba model lain |
| *"…kuota… limit"* / 429 dari Gemini | Kuota gratis hari ini habis | Coba lagi besok, atau pilih model Flash lain di Koneksi |
| *"Saldo GetRun tidak cukup"* | Saldo habis | Isi saldo di getrun.id (QRIS) |
| *"Kunci API … salah"* | Kunci terhapus atau salah salin | Buat kunci baru dan tempel ulang di Koneksi |
| Kotak "Sedang dibuat…" lama sekali | Antrean GetRun | Tunggu. Setelah 15 menit otomatis diberi pesan dan bisa di-Render lagi |
| *"Kunci akses kedaluwarsa"* (Facebook) | Token Meta habis masa berlakunya | Koneksi, lalu **Sambungkan ulang** dengan kunci baru |
| *"Izin belum diberikan"* | Izin di aplikasi Meta kurang | Buat kunci akses baru dan centang semua izin |
| *"Sambungan Google terputus"* | Akses Google dicabut atau kedaluwarsa | Koneksi → Google → **Sambungkan ulang** |
| *"Menunggu foto asli di Google Drive"* | File belum ada atau namanya tidak berawalan nomor konten | Taruh file di subfolder yang disebut, misalnya `31 - ….jpg` |
| *"komentar pertama gagal"* | Izin komentar belum ditambahkan | Tempel komentar manual. Minta panduan menambah izin `pages_manage_engagement` dan `instagram_manage_comments` |
| *"Instagram terlalu lama memproses…"* | Proses video IG lambat | Buka Jadwal & riwayat, lalu klik **Kirim** lagi (FB yang sudah berhasil tidak dikirim ulang) |
| Baris kalender jadi dobel | Topik/tanggal diubah di CSV | Hapus baris lama di kalender |
| Tombol tidak bereaksi atau halaman error | Gangguan server | Muat ulang halaman. Kalau tetap, kirim foto layar ke pengelola |

Saat melapor masalah, kirim **foto layar pesan merah di bagian atas halaman**. Pesan itu menyebut penyebabnya.

---

## 8. Aturan keamanan

- **Jangan pernah** mengirim kunci apa pun ke chat, WhatsApp, atau email: App Secret, token Meta (`EAA…`), kunci Gemini (`AIza…`), kunci GetRun (`run_live_…`), kata sandi. Kunci **hanya ditempel di halaman Koneksi**.
- Kata sandi dan kode verifikasi selalu diketik sendiri.
- Sembunyikan kunci sebelum mengambil foto layar.
- Kode aplikasi ada di GitHub yang **publik**, jadi kunci tidak pernah disimpan di sana.

---

## 9. Yang belum tersedia

- **Inbox pesan** (balas DM/komentar dari aplikasi).
- Posting otomatis ke **Threads**.
- **Label AI** otomatis untuk Feed dan carousel **Facebook** (belum disediakan Meta).
- **Komentar pertama** otomatis baru jalan setelah izin komentar ditambahkan di aplikasi Meta.
- Membuat **kalender sebulan otomatis dengan AI** (saat ini kalender dari CSV).
- Menulis kembali **link hasil** ke kolom "Link Hasil" di worksheet (link hasil saat ini tampil di aplikasi).

---

## 10. Untuk pengelola server (Rizky)

- Pengembangan di cabang **`development`**. Setelah dicek, gabungkan ke **`main`** lalu perbarui server.
- Kolom database baru ditambahkan **otomatis** saat aplikasi dijalankan, tanpa perlu langkah manual.
- Posting terjadwal dikirim oleh penjadwal di dalam aplikasi setiap 30 detik, jadi server harus selalu menyala.
- Proses panjang (Render AI GetRun, kirim Reel) tidak bergantung pada batas waktu permintaan web. Render dicek berkala oleh halaman, dan Reel dikirim oleh penjadwal.
- Panduan pemasangan server ada di `DEPLOY.md`.
