"""Meja Inspirasi: dashboard konten AI (koneksi FB & IG, usulan AI, video Reels, posting terjadwal).

Dua cara menjalankan:
- Laptop: klik dua kali "Jalankan Meja Inspirasi.bat". Hanya bisa dibuka dari laptop itu (http://127.0.0.1:8000),
  tanpa login.
- Online (Render + Supabase): isi MEJA_BRANDS dan MEJA_PASSWORD_<BRAND> -> satu layanan untuk semua brand,
  setiap brand login dengan akunnya sendiri. Lihat DEPLOY.md.
"""
import hashlib
import datetime as dt
import hmac
import json
import logging
import logging.handlers
import os
import re
import sys
import threading
import time
import subprocess
import uuid
import webbrowser
from urllib.parse import urlsplit

import requests
from flask import (Flask, abort, flash, g, redirect, render_template, request,
                   jsonify, send_from_directory, session, url_for)
from werkzeug.middleware.proxy_fix import ProxyFix

try:
    from PIL import Image, ImageOps
except ImportError:  # Pillow opsional
    Image = None

import ai
import berita
import gdrive
import toko
import video as perakit

BASE = os.path.dirname(os.path.abspath(__file__))
# Laptop: satu brand per jendela. "python app.py --brand porzia" memakai folder data-porzia.
_BR = next((sys.argv[i + 1] for i, a in enumerate(sys.argv[:-1]) if a == "--brand"), "").strip().lower()
# Online: satu layanan untuk semua brand di MEJA_BRANDS (mis. "sanubari,porzia").
# Setiap brand punya akun sendiri: nama akun = nama brand, kata sandi di MEJA_PASSWORD_<BRAND>.
BRANDS = [b.strip().lower() for b in os.environ.get("MEJA_BRANDS", "").split(",") if b.strip()]
SANDI = {b: os.environ.get(f"MEJA_PASSWORD_{b.upper()}", "") for b in BRANDS}
ONLINE = bool(BRANDS)
if ONLINE:
    for b, s in SANDI.items():
        if not re.fullmatch(r"[a-z0-9_]{1,30}", b):
            sys.exit(f"Nama brand '{b}' di MEJA_BRANDS hanya boleh huruf kecil, angka, dan garis bawah.")
        if len(s) < 10:
            sys.exit(f"MEJA_PASSWORD_{b.upper()} wajib diisi, minimal 10 karakter.")
else:
    BRANDS = [_BR or "utama"]
# Folder data lokal. Online dengan Supabase Storage: hanya salinan sementara.
DATA = os.environ.get("MEJA_DATA") or os.path.join(BASE, f"data-{_BR}" if _BR else "data")
os.makedirs(DATA, exist_ok=True)


def akar_brand(b):
    """Folder data lokal satu brand. Laptop: folder data seperti biasa. Online: satu subfolder per brand."""
    d = os.path.join(DATA, b) if ONLINE else DATA
    os.makedirs(d, exist_ok=True)
    return d


toko.mulai(akar_brand)
GRAPH = "https://graph.facebook.com/v23.0"
PORT = int(os.environ.get("PORT", 8000))

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 60 * 1024 * 1024
app.secret_key = toko.rahasia_bersama(os.path.join(DATA, ".kunci"))
if ONLINE:
    # di belakang proxy HTTPS (Render/nginx): pakai alamat & protokol asli pengunjung
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
    app.config.update(SESSION_COOKIE_SECURE=os.environ.get("MEJA_HTTP") != "1", SESSION_COOKIE_HTTPONLY=True,
                      SESSION_COOKIE_SAMESITE="Lax", PERMANENT_SESSION_LIFETIME=dt.timedelta(days=30),
                      SESSION_COOKIE_NAME="meja")

# Catatan kejadian & kesalahan: data/log.txt (maks 1 MB x 3 berkas), supaya masalah bisa dilacak.
log = logging.getLogger("meja")
log.setLevel(logging.INFO)
log.propagate = False  # jangan dicetak dua kali lewat logger bawaan
_lh = logging.handlers.RotatingFileHandler(os.path.join(DATA, "log.txt"), maxBytes=1_000_000, backupCount=3,
                                           encoding="utf-8")
_lh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S"))
log.addHandler(_lh)
app.logger.addHandler(_lh)  # error halaman (500) juga tercatat
if ONLINE:  # di server, catatan juga tampil di panel log hosting
    _sh = logging.StreamHandler(sys.stdout)
    _sh.setFormatter(_lh.formatter)
    log.addHandler(_sh)


# ---------------------------------------------------------------- keamanan
# Laptop: hanya bisa dibuka dari laptop itu sendiri. Online: wajib login.
# Keduanya: situs lain tidak boleh mengirim formulir ke sini (mis. memposting atau memutus koneksi diam-diam).
_HOST_OK = ("127.0.0.1", "localhost")
_BEBAS = {"masuk", "keluar", "sehat", "cron"}  # halaman yang boleh dibuka tanpa login
_gagal = {}  # alamat IP -> waktu-waktu salah sandi (kunci sementara setelah 5x salah)
_gagal_kunci = threading.Lock()


def _nama_host(h):
    return (urlsplit("//" + (h or "")).hostname or "").lower()


@app.before_request
def jaga_asal():
    toko.lepas()
    host = _nama_host(request.host)
    if not ONLINE and host not in _HOST_OK:
        log.warning("Ditolak: host %s", request.host)
        return "Alamat tidak dikenal. Buka aplikasi lewat http://127.0.0.1", 403
    if request.method == "POST":
        asal = request.headers.get("Origin") or request.headers.get("Referer")
        if asal and (urlsplit(asal).hostname or "").lower() != host:
            log.warning("Ditolak: formulir dari %s ke %s", asal, request.path)
            return "Permintaan dari situs lain ditolak.", 403
    if not ONLINE:
        toko.pakai(BRANDS[0])
        return
    b = session.get("brand")
    if b in BRANDS:
        toko.pakai(b)  # semua data halaman ini milik brand yang login
    elif request.endpoint not in _BEBAS:
        if request.endpoint == "video_status":
            return {"masuk": False}, 401
        return redirect(url_for("masuk", lanjut=request.full_path.rstrip("?") if request.method == "GET" else None))


def _cek_akun(akun, sandi):
    """Brand yang cocok dengan akun & sandi, atau None. Selalu membandingkan semua akun (waktu tetap)."""
    akun, cocok = akun.strip().lower(), None
    for b in BRANDS:
        if hmac.compare_digest(akun.encode(), b.encode()) & hmac.compare_digest(sandi.encode(), SANDI[b].encode()):
            cocok = b
    return cocok


@app.route("/masuk", methods=["GET", "POST"])
def masuk():
    if not ONLINE:
        return redirect(url_for("ringkasan"))
    lanjut = request.values.get("lanjut") or "/"
    if not lanjut.startswith("/") or lanjut.startswith("//"):
        lanjut = "/"  # jangan mau dialihkan ke situs lain
    salah = None
    if request.method == "POST":
        ip, kini = request.remote_addr or "?", time.time()
        with _gagal_kunci:
            daftar = [t for t in _gagal.get(ip, []) if kini - t < 900]
            _gagal[ip] = daftar
        b = None if len(daftar) >= 5 else _cek_akun(request.form.get("akun", ""), request.form.get("sandi", ""))
        if len(daftar) >= 5:
            salah = "Terlalu banyak percobaan salah. Coba lagi 15 menit lagi."
        elif b:
            with _gagal_kunci:
                _gagal.pop(ip, None)
            session.clear()
            session.permanent = True
            session["brand"] = b
            log.info("Login %s berhasil dari %s", b, ip)
            return redirect(lanjut)
        else:
            with _gagal_kunci:
                _gagal.setdefault(ip, []).append(kini)
            log.warning("Login gagal dari %s", ip)
            salah = "Nama akun atau kata sandi salah."
    return render_template("masuk.html", salah=salah, lanjut=lanjut), (401 if salah else 200)


@app.post("/keluar")
def keluar():
    session.clear()
    return redirect(url_for("masuk"))


@app.route("/sehat")
def sehat():
    """Dipakai hosting untuk mengecek aplikasi hidup. ?sibuk=1 dari server sendiri (perbarui.sh): daftar pekerjaan
    yang sedang berjalan, supaya aplikasi tidak dimulai ulang di tengah pengiriman posting."""
    if request.args.get("sibuk") and request.remote_addr in ("127.0.0.1", "::1"):
        return {"ok": True, "jeda": dijeda(), "sibuk": kesibukan()}
    return {"ok": True}


JEDA = os.path.join(DATA, ".jeda")  # dibuat perbarui.sh selama ganti versi


def dijeda():
    """True selama ganti versi: posting, Autopilot, dan rakit video baru tidak dimulai. Jeda yang tertinggal
    (mis. skrip pembaruan terhenti) diabaikan setelah 30 menit supaya posting tidak tertahan selamanya."""
    try:
        return time.time() - os.path.getmtime(JEDA) < 1800
    except OSError:
        return False


def kesibukan():
    """Pekerjaan yang akan rusak bila aplikasi dimulai ulang sekarang."""
    sibuk = ["Autopilot"] if _jalan_kunci.locked() else []
    for b in BRANDS:
        with toko.Db(b) as c:
            n = c.execute("select count(*) from posting where status='mengirim'").fetchone()[0]
            v = c.execute("select count(*) from video where status='merakit'").fetchone()[0]
        sibuk += [f"{b}: {n} posting sedang dikirim"] * bool(n) + [f"{b}: {v} video sedang dirakit"] * bool(v)
    return sibuk


@app.route("/cron/<kunci>")
def cron(kunci):
    """Dipanggil layanan cron gratis (mis. cron-job.org) tiap 5 menit: membangunkan server gratis yang tertidur
    dan langsung mengirim posting yang jadwalnya tiba. Alamat rahasianya diatur lewat MEJA_CRON."""
    rahasia = os.environ.get("MEJA_CRON", "")
    if not rahasia or not hmac.compare_digest(kunci.encode(), rahasia.encode()):
        abort(404)
    threading.Thread(target=jalankan_jadwal, daemon=True).start()  # cepat menjawab; pengiriman di belakang
    return {"ok": True}


@app.errorhandler(413)
def terlalu_besar(_):
    flash("Berkas terlalu besar (maksimal 60 MB sekali upload).", "b")
    return redirect(request.referrer or url_for("ringkasan"))


@app.errorhandler(toko.GagalSimpan)
def gagal_simpan(e):
    log.error("Penyimpanan: %s", e)
    flash(str(e), "b")
    return redirect(request.referrer or url_for("ringkasan"))


# ---------------------------------------------------------------- data
def db():
    """Database brand yang sedang login (laptop: brand jendela ini)."""
    if "db" not in g:
        g.db = toko.Db()
    return g.db


@app.teardown_appcontext
def _tutup(_):
    c = g.pop("db", None)
    if c:
        c.close()


def baca_cfg():
    return toko.baca("koneksi")


def simpan_cfg(c):
    toko.tulis("koneksi", c)


def baca_brand():
    # urutan: bawaan aplikasi < bawaan brand di repo (mis. data-porzia/brand.json) < isian menu Strategi
    awal = {}
    if ONLINE:
        try:
            with open(os.path.join(BASE, f"data-{toko.brand()}", "brand.json"), encoding="utf-8") as f:
                awal = json.load(f)
        except (OSError, ValueError):
            pass
    return {**ai.BRAND_AWAL, **awal, **toko.baca("brand")}


def akses_ai():
    """Pengaturan AI: penyedia (getrun/gemini), api_key, model, suara, gemini_key, gemini_model."""
    return toko.baca("ai")


def kunci_ai():
    """Kunci penyedia AI teks yang sedang dipakai (GetRun atau Gemini)."""
    ak = akses_ai()
    return ak.get("gemini_key", "") if ai.pakai_gemini(ak) else ak.get("api_key", "")


def sekarang():
    return dt.datetime.now().strftime("%Y-%m-%dT%H:%M")


# ---------------------------------------------------------------- Meta
class GagalMeta(Exception):
    kode = None  # kode kesalahan dari Meta (bila ada)


def meta(metode, jalur, **kw):
    try:
        r = requests.request(metode, f"{GRAPH}/{jalur}", timeout=90, **kw)
        j = r.json()
    except Exception as e:
        raise GagalMeta(f"Tidak bisa menghubungi Facebook ({e.__class__.__name__}). Cek internet laptop.")
    if isinstance(j, dict) and "error" in j:
        e = j["error"]
        pesan = e.get("error_user_msg") or e.get("message", "Kesalahan tidak dikenal")
        if e.get("code") == 190:
            pesan += " → Kunci akses kedaluwarsa atau salah. Buka menu Koneksi dan sambungkan ulang."
        elif e.get("code") in (10, 200):
            pesan += " → Izin belum diberikan. Ulangi pembuatan kunci akses dan centang semua izin."
        salah = GagalMeta(pesan)
        salah.kode = e.get("code")
        raise salah
    return j


def siapkan_untuk_ig(path):
    """IG hanya menerima JPEG dengan rasio 4:5 sampai 1,91:1. Foto di luar itu diberi tepi putih."""
    if not Image:
        return path
    im = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    w, h = im.size
    if h / w > 1.25:
        baru = Image.new("RGB", (int(h / 1.25), h), "white")
        baru.paste(im, ((baru.width - w) // 2, 0))
        im = baru
    elif w / h > 1.91:
        baru = Image.new("RGB", (w, int(w / 1.91)), "white")
        baru.paste(im, (0, (baru.height - h) // 2))
        im = baru
    if max(im.size) > 2160:
        im.thumbnail((2160, 2160))
    out = os.path.join(toko.folder("sementara"), uuid.uuid4().hex + ".jpg")
    im.save(out, "JPEG", quality=90)
    return out


MAKS_FOTO = 10  # batas carousel Instagram & Facebook


def foto_posting(p):
    """Daftar ID foto sebuah posting, berurutan (carousel), atau satu foto untuk posting lama."""
    try:
        ids = json.loads(p["foto_ids"] or "[]") if "foto_ids" in p.keys() else []
    except ValueError:
        ids = []
    return [int(i) for i in ids] or ([p["foto_id"]] if p["foto_id"] else [])


def alt_per_foto(alt, n):
    """Alt text untuk n foto: satu foto memakai seluruh teks, carousel satu baris per foto."""
    baris = [" ".join(b.split()) for b in (alt or "").splitlines()]
    if n == 1:
        return [" ".join(" ".join(baris).split())]
    baris = [b for b in baris if b]
    return (baris + [""] * n)[:n]


def _kirim_alt(jalur, isi, kunci, hasil, label, **kw):
    """POST ke Meta; bila alt text ditolak, kirim ulang tanpa alt text supaya posting tetap jalan."""
    try:
        return _buka_dan_kirim(jalur, isi, kw)
    except GagalMeta:
        if not isi.pop(kunci, None):
            raise
        j = _buka_dan_kirim(jalur, isi, kw)
        catatan = f"{label}: alt text tidak diterima, foto dikirim tanpa alt text."
        if catatan not in hasil:
            hasil.append(catatan)
        return j


def _kirim_label_ai(jalur, isi, label_ai, kirim=None):
    """POST ke Meta dengan label "Dibuat dengan AI" bila perlu; bila Meta menolak labelnya, kirim tanpa label supaya
    posting tetap jalan. Hanya untuk langkah yang belum menayangkan apa pun, kecuali Meta menolak parameternya (kode 100).
    Mengembalikan (jawaban, label terpasang)."""
    kirim = kirim or (lambda x: meta("POST", jalur, data=x))
    if not label_ai:
        return kirim(dict(isi)), False
    try:
        return kirim({**isi, "is_ai_generated": "true"}), True
    except GagalMeta as e:
        if e.kode != 100:
            raise
        return kirim(dict(isi)), False


def pakai_ai(c, p):
    """True bila gambar atau suara posting ini buatan AI (berkas buatan aplikasi bernama ai_…, atau kolom Bahan menyebut AI)."""
    ids, vo = foto_posting(p), ""
    if p["video_id"]:
        v = c.execute("select foto, vo, naskah from video where id=?", (p["video_id"],)).fetchone()
        if v:
            asli = '"asli": true' in (v["naskah"] or "")
            ids, vo = ids + ([] if asli else _id_json(v["foto"])), v["vo"] or ""
    if vo.startswith("ai_"):
        return True
    for i in ids:
        f = c.execute("select file from foto where id=?", (i,)).fetchone()
        if f and (f["file"] or "").startswith("ai_"):
            return True
    k = c.execute("select bahan from kalender where posting_id=?", (p["id"],)).fetchone()
    return bool(k and bahan_ai(k))


def _buka_dan_kirim(jalur, isi, kw):
    if "berkas" in kw:
        with open(kw["berkas"], "rb") as fh:
            return meta("POST", jalur, data=dict(isi), files={"source": fh})
    return meta("POST", jalur, data=dict(isi))


def _tunggu_ig(wadah, tok):
    for _ in range(30):
        st = meta("GET", wadah, params={"fields": "status_code", "access_token": tok}).get("status_code")
        if st == "FINISHED":
            return
        if st == "ERROR":
            raise GagalMeta("Instagram menolak foto ini (cek ukuran/format).")
        time.sleep(3)
    raise GagalMeta("Instagram terlalu lama memproses foto. Coba kirim ulang.")


def _kirim_fb(page, tok, path_list, alts, caption, hasil):
    """Satu foto: posting foto biasa. Banyak foto: unggah tersembunyi lalu satukan dalam satu posting."""
    if len(path_list) == 1:
        isi = {"caption": caption, "access_token": tok}
        if alts[0]:
            isi["alt_text_custom"] = alts[0]
        j = _kirim_alt(f"{page}/photos", isi, "alt_text_custom", hasil, "Facebook", berkas=path_list[0])
        return j.get("post_id") or j.get("id")
    lampiran = {}
    for i, (path, alt) in enumerate(zip(path_list, alts)):
        isi = {"published": "false", "access_token": tok}
        if alt:
            isi["alt_text_custom"] = alt
        fid = _kirim_alt(f"{page}/photos", isi, "alt_text_custom", hasil, "Facebook", berkas=path)["id"]
        lampiran[f"attached_media[{i}]"] = json.dumps({"media_fbid": fid})
    return meta("POST", f"{page}/feed", data={"message": caption, "access_token": tok, **lampiran})["id"]


def _kirim_ig(page, ig, tok, path_list, alts, caption, hasil, label_ai=False):
    """IG butuh alamat foto online: tiap foto dititipkan dulu sebagai foto tersembunyi di Page.
    Mengembalikan (id, label AI terpasang). Carousel: label hanya di wadah induk (aturan Meta)."""
    berlabel = False
    titipan, jpgs = [], []
    try:
        wadah_anak = []
        for path, alt in zip(path_list, alts):
            jpg = siapkan_untuk_ig(path)
            if jpg != path:
                jpgs.append(jpg)
            with open(jpg, "rb") as fh:
                tmp_id = meta("POST", f"{page}/photos", data={"published": "false", "access_token": tok},
                              files={"source": fh})["id"]
            titipan.append(tmp_id)
            src = meta("GET", tmp_id, params={"fields": "images", "access_token": tok})["images"][0]["source"]
            isi = {"image_url": src, "access_token": tok}
            if len(path_list) == 1:
                isi["caption"] = caption
            else:
                isi["is_carousel_item"] = "true"
            if alt:
                isi["alt_text"] = alt
            j, ok_label = _kirim_label_ai(f"{ig}/media", isi, label_ai and len(path_list) == 1,
                                          lambda x: _kirim_alt(f"{ig}/media", x, "alt_text", hasil, "Instagram"))
            w, berlabel = j["id"], berlabel or ok_label
            _tunggu_ig(w, tok)
            wadah_anak.append(w)
        if len(wadah_anak) == 1:
            wadah = wadah_anak[0]
        else:
            j, berlabel = _kirim_label_ai(f"{ig}/media", {"media_type": "CAROUSEL", "children": ",".join(wadah_anak),
                                                          "caption": caption, "access_token": tok}, label_ai)
            wadah = j["id"]
            _tunggu_ig(wadah, tok)
        return meta("POST", f"{ig}/media_publish", data={"creation_id": wadah, "access_token": tok})["id"], berlabel
    finally:
        for jpg in jpgs:  # JPG sementara selalu dihapus, berhasil atau gagal
            try:
                os.remove(jpg)
            except OSError:
                pass
        for tmp_id in titipan:
            try:
                meta("DELETE", tmp_id, params={"access_token": tok})
            except GagalMeta:
                pass


RUPLOAD = "https://rupload.facebook.com"


def _siapkan_reel(path):
    """Salinan MP4 untuk Meta: gambar tidak diubah, suara jadi AAC 48 kHz stereo, info video di depan file."""
    import imageio_ffmpeg
    keluar = os.path.join(toko.folder("video"), f"kirim_{uuid.uuid4().hex[:8]}.mp4")
    r = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-y", "-i", path, "-c:v", "copy",
                        "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2", "-movflags", "+faststart", keluar],
                       capture_output=True, text=True, timeout=300)
    if r.returncode or not os.path.exists(keluar):
        raise GagalMeta(f"Video tidak bisa disiapkan untuk dikirim ({(r.stderr or '').strip()[-150:]}).")
    return keluar


def _rupload(url, tok, path):
    """Kirim isi file video langsung ke server unggah Meta (tanpa perlu alamat video online)."""
    try:
        with open(path, "rb") as fh:
            r = requests.post(url, data=fh, timeout=600, headers={
                "Authorization": f"OAuth {tok}", "offset": "0", "file_size": str(os.path.getsize(path)),
                "Content-Type": "application/octet-stream"})
        j = r.json()
    except Exception as e:
        raise GagalMeta(f"Gagal mengunggah video ke Meta ({e.__class__.__name__}). Cek internet lalu kirim ulang.")
    if not (isinstance(j, dict) and j.get("success")):
        e = (j.get("error") or j.get("debug_info") or {}) if isinstance(j, dict) else {}
        raise GagalMeta(f"Meta menolak unggahan video: {e.get('message') or str(j)[:200]}")


def _kirim_reel_fb(page, tok, path, caption, label_ai=False):
    """Mengembalikan (id, label AI terpasang)."""
    awal = meta("POST", f"{page}/video_reels", data={"upload_phase": "start", "access_token": tok})
    vid = awal["video_id"]
    _rupload(awal.get("upload_url") or f"{RUPLOAD}/video-upload/{GRAPH.rsplit('/', 1)[-1]}/{vid}", tok, path)
    _, berlabel = _kirim_label_ai(f"{page}/video_reels", {"upload_phase": "finish", "video_id": vid, "video_state": "PUBLISHED",
                                                          "description": caption, "access_token": tok}, label_ai)
    for _ in range(40):  # tunggu Facebook selesai memproses (maks ± 4 menit) supaya komentar pertama bisa masuk
        st = (meta("GET", vid, params={"fields": "status", "access_token": tok}).get("status") or {})
        if st.get("video_status") in ("error", "upload_failed", "expired"):
            pesan = ((st.get("processing_phase") or {}).get("error") or {}).get("message") or st.get("video_status")
            raise GagalMeta(f"Facebook gagal memproses Reel: {pesan}")
        if (st.get("publishing_phase") or {}).get("status") == "complete" or st.get("video_status") == "ready":
            break
        time.sleep(6)
    return vid, berlabel


def _kirim_reel_ig(ig, tok, path, caption, label_ai=False):
    """Mengembalikan (id, label AI terpasang)."""
    w, berlabel = _kirim_label_ai(f"{ig}/media", {"media_type": "REELS", "upload_type": "resumable", "caption": caption,
                                                  "share_to_feed": "true", "access_token": tok}, label_ai)
    _rupload(w.get("uri") or f"{RUPLOAD}/ig-api-upload/{GRAPH.rsplit('/', 1)[-1]}/{w['id']}", tok, path)
    for _ in range(40):  # Instagram memproses video: cek tiap 8 detik, maks ± 5 menit
        j = meta("GET", w["id"], params={"fields": "status_code,status", "access_token": tok})
        if j.get("status_code") == "FINISHED":
            return meta("POST", f"{ig}/media_publish", data={"creation_id": w["id"], "access_token": tok})["id"], berlabel
        if j.get("status_code") in ("ERROR", "EXPIRED"):
            raise GagalMeta(f"Instagram menolak video ini ({j.get('status') or j.get('status_code')}).")
        time.sleep(8)
    raise GagalMeta("Instagram terlalu lama memproses video. Coba kirim ulang dari Jadwal & riwayat.")


def _komentar_pertama(label, obj_id, teks, tok, izin):
    """Komentar pertama dari akun brand. Gagal di sini tidak membatalkan posting yang sudah tayang."""
    try:
        meta("POST", f"{obj_id}/comments", data={"message": teks, "access_token": tok})
        return f"{label}: komentar pertama ✓"
    except GagalMeta as e:
        return (f"{label}: komentar pertama gagal ({e}). Bila soal izin: tambahkan izin {izin} di aplikasi Meta, "
                "buat kunci akses baru, lalu sambungkan ulang. Sementara, tempel komentarnya manual.")


def _catat_id(c, pid, kolom, nilai):
    """Simpan ID posting Meta begitu terkirim, sebelum lanjut ke platform berikutnya."""
    c.execute(f"update posting set {kolom}=? where id=?", (nilai, pid))
    c.commit()


def terbitkan(pid):
    """Kirim satu posting (brand aktif) ke FB dan/atau IG, satu foto atau carousel. Mengembalikan (status, pesan)."""
    c = toko.Db()
    p = c.execute("select * from posting where id=?", (pid,)).fetchone()
    path_list = []
    for i in foto_posting(p):
        f = c.execute("select * from foto where id=?", (i,)).fetchone()
        path_list.append(toko.jalur("foto", f["file"]) if f else None)
    cfg = baca_cfg()
    tok, page, ig = cfg.get("page_token"), cfg.get("page_id"), cfg.get("ig_id")
    hasil, ok, fb_id, ig_id = [], 0, p["fb_id"], p["ig_id"]
    target = int(p["ke_fb"]) + int(p["ke_ig"])
    label_ai = pakai_ai(c, p)

    def info_label(berlabel):
        return "" if not label_ai else " + label AI" if berlabel else " (nyalakan label AI di aplikasi Instagram)"
    video = None
    if "video_id" in p.keys() and p["video_id"]:
        v = c.execute("select file from video where id=?", (p["video_id"],)).fetchone()
        video = toko.jalur("video", v["file"]) if v and v["file"] else ""
    if video is not None:
        komentar = ((p["komentar"] if "komentar" in p.keys() else "") or "").strip()
        kirim = None
        if not tok:
            hasil.append("Belum tersambung ke Facebook. Buka menu Koneksi.")
        elif not video or not os.path.exists(video):
            hasil.append("File video Reel tidak ditemukan. Rakit ulang videonya di menu Video Reels.")
        else:
            ok += int(bool(p["ke_fb"] and fb_id)) + int(bool(p["ke_ig"] and ig_id))
            try:
                kirim = _siapkan_reel(video)
            except GagalMeta as e:
                hasil.append(str(e))
        if kirim:
            try:
                if p["ke_fb"] and not fb_id:
                    try:
                        fb_id, berlabel = _kirim_reel_fb(page, tok, kirim, p["cap_fb"], label_ai)
                        _catat_id(c, pid, "fb_id", fb_id)
                        hasil.append("Facebook: Reel terkirim ✓" + (" + label AI" if berlabel else ""))
                        ok += 1
                        if komentar:
                            hasil.append(_komentar_pertama("Facebook", fb_id, komentar, tok, "pages_manage_engagement"))
                    except GagalMeta as e:
                        hasil.append(f"Facebook gagal: {e}")
                if p["ke_ig"] and not ig_id:
                    if not ig:
                        hasil.append("Instagram gagal: akun IG belum terhubung ke Page Facebook.")
                    else:
                        try:
                            ig_id, berlabel = _kirim_reel_ig(ig, tok, kirim, p["cap_ig"] or p["cap_fb"], label_ai)
                            _catat_id(c, pid, "ig_id", ig_id)
                            hasil.append("Instagram: Reel terkirim ✓" + info_label(berlabel))
                            ok += 1
                            if komentar:
                                hasil.append(_komentar_pertama("Instagram", ig_id, komentar, tok, "instagram_manage_comments"))
                        except GagalMeta as e:
                            hasil.append(f"Instagram gagal: {e}")
            finally:
                try:
                    os.remove(kirim)
                except OSError:
                    pass
        path_list = None  # bagian foto dilewati
    if path_list is None:
        pass
    elif not tok:
        hasil.append("Belum tersambung ke Facebook. Buka menu Koneksi.")
    elif not path_list or any(not x or not os.path.exists(x) for x in path_list):
        hasil.append("Foto tidak ditemukan di galeri." if len(path_list) <= 1 else
                     "Salah satu foto carousel tidak ditemukan di galeri.")
    else:
        # yang sudah terkirim sebelumnya tidak dikirim dua kali
        ok += int(bool(p["ke_fb"] and fb_id)) + int(bool(p["ke_ig"] and ig_id))
        alts = alt_per_foto(p["alt"] if "alt" in p.keys() else "", len(path_list))
        jenis = f" (carousel {len(path_list)} foto)" if len(path_list) > 1 else ""
        komentar = ((p["komentar"] if "komentar" in p.keys() else "") or "").strip()
        if p["ke_fb"] and not fb_id:
            try:
                fb_id = _kirim_fb(page, tok, path_list, alts, p["cap_fb"], hasil)
                _catat_id(c, pid, "fb_id", fb_id)
                hasil.append(f"Facebook: terkirim{jenis} ✓")
                ok += 1
                if komentar:
                    hasil.append(_komentar_pertama("Facebook", fb_id, komentar, tok, "pages_manage_engagement"))
            except GagalMeta as e:
                hasil.append(f"Facebook gagal: {e}")
        if p["ke_ig"] and not ig_id:
            if not ig:
                hasil.append("Instagram gagal: akun IG belum terhubung ke Page Facebook.")
            else:
                try:
                    ig_id, berlabel = _kirim_ig(page, ig, tok, path_list, alts, p["cap_ig"] or p["cap_fb"], hasil, label_ai)
                    _catat_id(c, pid, "ig_id", ig_id)
                    hasil.append(f"Instagram: terkirim{jenis} ✓" + info_label(berlabel))
                    ok += 1
                    if komentar:
                        hasil.append(_komentar_pertama("Instagram", ig_id, komentar, tok, "instagram_manage_comments"))
                except GagalMeta as e:
                    hasil.append(f"Instagram gagal: {e}")
    status = "terkirim" if ok == target else ("sebagian" if ok else "gagal")
    c.execute("update posting set status=?, hasil=?, fb_id=?, ig_id=?, tayang=? where id=?",
              (status, "\n".join(hasil), fb_id, ig_id, sekarang(), pid))
    c.commit()
    c.close()
    return status, " · ".join(hasil)


_kunci = threading.Lock()
_jalan_kunci = threading.Lock()  # hanya satu putaran Autopilot sekaligus (putaran menitan & tombol Simpan)
_jadwal_kunci = threading.Lock()  # satu konten kalender hanya punya satu posting
_auto_kunci = threading.Lock()  # Autopilot & tombol Render tidak memesan gambar yang sama bersamaan


def jalankan_jadwal():
    """Kirim posting yang jadwalnya sudah tiba, untuk semua brand."""
    if dijeda():
        return
    for b in BRANDS:
        try:
            toko.pakai(b)
            with _kunci:  # satu posting hanya boleh diambil sekali (penjadwal, cron, atau tombol Kirim)
                with toko.Db(b) as c:
                    ids = [r[0] for r in c.execute(
                        "select id from posting where status='terjadwal' and jadwal<=?", (sekarang(),))]
                    ids = [i for i in ids if c.execute(
                        "update posting set status='mengirim' where id=? and status='terjadwal'", (i,)).rowcount]
            for i in ids:
                try:
                    st, pesan = terbitkan(i)
                except Exception as e:  # jangan sampai posting tertahan di status 'mengirim' selamanya
                    log.exception("[%s] Posting %s gagal dikirim", b, i)
                    st, pesan = "gagal", f"Gagal mengirim ({e.__class__.__name__}: {e}). Klik Kirim untuk mencoba lagi."
                    with toko.Db(b) as c:
                        c.execute("update posting set status='gagal', hasil=? where id=? and status='mengirim'", (pesan[:500], i))
                        c.commit()
                log.info("[%s] Posting %s terjadwal: %s %s", b, i, st, pesan)
        except Exception:  # jangan sampai penjadwal mati karena satu brand bermasalah
            log.exception("Penjadwal error (%s)", b)


def penjadwal():
    """Setiap 30 detik: kirim posting yang jadwalnya sudah tiba (laptop/server harus menyala)."""
    while True:
        jalankan_jadwal()
        time.sleep(30)


# ---------------------------------------------------------------- halaman
@app.context_processor
def umum():
    if not toko.brand():  # halaman login: belum ada brand
        return {"nama_brand": "Meja Inspirasi", "online": ONLINE}
    cfg = baca_cfg()
    return {"cfg": cfg, "tersambung": bool(cfg.get("page_token")), "ada_ai": bool(kunci_ai()),
            "nama_brand": baca_brand().get("nama") or "Brand saya", "online": ONLINE, "akun": toko.brand()}


@app.route("/")
def ringkasan():
    d = db()
    hit = {s: d.execute("select count(*) from posting where status=?", (s,)).fetchone()[0]
           for s in ("terjadwal", "terkirim", "gagal", "sebagian", "terputus")}
    akhir = d.execute("select p.*, f.file from posting p left join foto f on f.id=p.foto_id "
                      "order by p.id desc limit 5").fetchall()
    nfoto = d.execute("select count(*) from foto").fetchone()[0]
    return render_template("ringkasan.html", hit=hit, akhir=akhir, nfoto=nfoto, hal="ringkasan")


def simpan_foto(berkas):
    simpan = []
    for b in berkas:
        if not b or not b.filename:
            continue
        ext = os.path.splitext(b.filename)[1].lower()
        if ext not in (".jpg", ".jpeg", ".png", ".webp"):
            flash(f"{b.filename} dilewati: hanya JPG, PNG, atau WEBP.", "w")
            continue
        nama = uuid.uuid4().hex[:12] + ext
        b.save(os.path.join(toko.folder("foto"), nama))
        toko.simpan("foto", nama)  # online: ke Supabase Storage
        judul = os.path.splitext(b.filename)[0][:80]
        cur = db().execute("insert into foto(file,judul,dibuat) values(?,?,?)", (nama, judul, sekarang()))
        simpan.append(cur.lastrowid)
    db().commit()
    return simpan


@app.route("/galeri", methods=["GET", "POST"])
def galeri():
    if request.method == "POST":
        n = len(simpan_foto(request.files.getlist("foto")))
        if n:
            flash(f"{n} foto ditambahkan ke galeri.", "ok")
        return redirect(url_for("galeri"))
    fotos = db().execute("select * from foto order by id desc").fetchall()
    return render_template("galeri.html", fotos=fotos, bersih=baca_bersih(), hal="galeri")


@app.post("/galeri/<int:fid>/hapus")
def hapus_foto(fid):
    d = db()
    f = d.execute("select * from foto where id=?", (fid,)).fetchone()
    dipakai = any(fid in foto_posting(p) for p in d.execute("select * from posting where status='terjadwal'"))
    if f and not dipakai:
        toko.hapus("foto", f["file"])
        d.execute("delete from foto where id=?", (fid,))
        d.commit()
        flash("Foto dihapus.", "ok")
    elif dipakai:
        flash("Foto ini masih dipakai posting terjadwal.", "w")
    return redirect(url_for("galeri"))


@app.route("/foto/<path:nama>")
def foto(nama):
    return kirim_berkas("foto", nama)


def kirim_berkas(jenis, nama, unduh=False):
    """Kirim berkas brand aktif ke browser (online: diambil dulu dari penyimpanan bila belum ada di server)."""
    p = toko.jalur(jenis, nama)
    if not p or not os.path.exists(p):
        abort(404)
    return send_from_directory(toko.folder(jenis), nama, as_attachment=unduh)


@app.route("/posting/baru", methods=["GET", "POST"])
def posting_baru():
    d = db()
    if request.method == "POST":
        fm = request.form
        # urutan foto: pilihan dari galeri (sesuai urutan klik), lalu foto yang baru diupload
        ada = {r[0] for r in d.execute("select id from foto")}
        ids = []
        for x in fm.get("urutan", "").split(","):
            if x.strip().isdigit() and int(x) in ada and int(x) not in ids:
                ids.append(int(x))
        ids += simpan_foto(request.files.getlist("foto"))
        ke_fb, ke_ig = int("fb" in fm), int("ig" in fm)
        cap_fb, cap_ig = fm.get("cap_fb", "").strip(), fm.get("cap_ig", "").strip()
        alt = "\n".join(" ".join(b.split()) for b in fm.get("alt", "").splitlines()).strip()[:2000]
        komentar = fm.get("komentar", "").strip()[:2200]
        salah = []
        if not ids:
            salah.append("Pilih atau upload minimal satu foto.")
        if len(ids) > MAKS_FOTO:
            salah.append(f"Carousel maksimal {MAKS_FOTO} foto. Sekarang terpilih {len(ids)}.")
        if not (ke_fb or ke_ig):
            salah.append("Pilih minimal Facebook atau Instagram.")
        if not cap_fb:
            salah.append("Caption Facebook belum diisi.")
        if len(cap_ig or cap_fb) > 2200:
            salah.append("Caption Instagram maksimal 2.200 karakter.")
        if (cap_ig or cap_fb).count("#") > 30:
            salah.append("Instagram maksimal 30 hashtag.")
        jadwal = sekarang() if fm.get("kapan") == "sekarang" else fm.get("jadwal", "")
        if fm.get("kapan") != "sekarang" and (not jadwal or jadwal < sekarang()):
            salah.append("Isi tanggal & jam jadwal yang belum lewat.")
        if salah:
            for s in salah:
                flash(s, "b")
            fotos = d.execute("select * from foto order by id desc").fetchall()
            ulang = {**fm.to_dict(), "urutan": ",".join(map(str, ids))}  # foto yang sudah diupload tetap terpilih
            return render_template("posting.html", fotos=fotos, f=ulang, hal="posting")
        cur = d.execute("insert into posting(foto_id,foto_ids,cap_fb,cap_ig,alt,komentar,ke_fb,ke_ig,jadwal,status,dibuat) "
                        "values(?,?,?,?,?,?,?,?,?,?,?)",
                        (ids[0], json.dumps(ids), cap_fb, cap_ig, alt, komentar, ke_fb, ke_ig, jadwal,
                         "mengirim" if fm.get("kapan") == "sekarang" else "terjadwal", sekarang()))
        d.commit()
        if fm.get("kapan") == "sekarang":
            st, pesan = terbitkan(cur.lastrowid)
            flash(pesan, "ok" if st == "terkirim" else "b")
        else:
            flash(f"Posting dijadwalkan {jadwal.replace('T', ' jam ')}. Biarkan laptop dan aplikasi menyala.", "ok")
        return redirect(url_for("jadwal"))
    fotos = d.execute("select * from foto order by id desc").fetchall()
    awal = {"fb": 1, "ig": 1, "kapan": "sekarang"}
    u = d.execute("select data from usulan where id=?", (request.args.get("usulan", 0, type=int),)).fetchone()
    if u:
        x = json.loads(u["data"])
        awal.update(cap_fb=x["cap_fb"], cap_ig=x["cap_ig"], judul_usulan=x["judul"], saran_foto=x["saran_foto"])
    return render_template("posting.html", fotos=fotos, f=awal, hal="posting")


@app.route("/jadwal")
def jadwal():
    rows = db().execute("select p.*, f.file from posting p left join foto f on f.id=p.foto_id "
                        "order by case status when 'terjadwal' then 0 else 1 end, jadwal desc").fetchall()
    return render_template("jadwal.html", rows=rows, hal="jadwal")


@app.post("/jadwal/<int:pid>/<aksi>")
def aksi_jadwal(pid, aksi):
    d = db()
    if aksi == "kirim" and dijeda():
        flash("Aplikasi sedang diperbarui. Coba kirim lagi 1–2 menit lagi.", "w")
    elif aksi == "kirim":
        with _kunci:  # sama dengan penjadwal: hanya satu yang boleh mengambil posting ini
            n = d.execute("update posting set status='mengirim' where id=? and status in ('terjadwal','gagal','sebagian','terputus')",
                          (pid,)).rowcount
            d.commit()
        if n and d.execute("select video_id from posting where id=?", (pid,)).fetchone()["video_id"]:
            d.execute("update posting set status='terjadwal', jadwal=? where id=?", (sekarang(), pid))
            d.commit()
            flash("Reel mulai dikirim dalam 1 menit. Unggah & proses video butuh 2–5 menit; muat ulang halaman ini nanti.", "ok")
        elif n:
            st, pesan = terbitkan(pid)
            flash(pesan, "ok" if st == "terkirim" else "b")
        else:
            flash("Posting ini sedang dikirim atau sudah terkirim. Tunggu sebentar lalu muat ulang halaman.", "w")
    elif aksi == "tayang":  # posting terputus yang ternyata sudah tayang lengkap
        d.execute("update posting set status='terkirim', hasil=coalesce(hasil,'') || ? where id=? and status='terputus'",
                  ("\nDitandai sudah tayang (dicek manual).", pid))
        d.commit()
        flash("Ditandai sudah tayang ✓", "ok")
    elif aksi == "batal":
        n = d.execute("delete from posting where id=? and status in ('terjadwal','gagal','terputus')", (pid,)).rowcount
        # Autopilot menjadwalkan ulang konten kalender yang belum punya posting: tahan supaya benar-benar batal.
        ditahan = n and baca_autopilot()["aktif"] and d.execute(
            "update kalender set tahan=1, posting_id=null where posting_id=?", (pid,)).rowcount
        d.commit()
        flash("Posting dibatalkan." + (" Kontennya ditahan ✋ di Kalender konten; klik Lanjutkan di sana bila ingin "
                                       "dijadwalkan lagi." if ditahan else ""), "ok")
    return redirect(url_for("jadwal"))


@app.route("/koneksi", methods=["GET", "POST"])
def koneksi():
    cfg = baca_cfg()
    info = None
    if request.method == "POST":
        fm = request.form
        aksi = fm.get("aksi")
        try:
            if aksi == "sambung":
                app_id, rahasia, tok = (fm.get(k, "").strip() for k in ("app_id", "app_secret", "token"))
                if not (app_id and rahasia and tok):
                    raise GagalMeta("Ketiga kolom wajib diisi.")
                panjang = meta("GET", "oauth/access_token", params={
                    "grant_type": "fb_exchange_token", "client_id": app_id,
                    "client_secret": rahasia, "fb_exchange_token": tok})["access_token"]
                kolom = "id,name,access_token,instagram_business_account{id,username}"
                pages = meta("GET", "me/accounts", params={"fields": kolom, "access_token": panjang}).get("data", [])
                if not pages:
                    # Page yang dikelola lewat portofolio bisnis tidak muncul di me/accounts:
                    # ambil ID Page yang dicentang saat membuat kunci dari rincian token.
                    rinci = meta("GET", "debug_token", params={
                        "input_token": panjang, "access_token": f"{app_id}|{rahasia}"}).get("data", {})
                    ids = []
                    for g in rinci.get("granular_scopes", []):
                        if g.get("scope") in ("pages_show_list", "pages_manage_posts", "pages_read_engagement"):
                            ids += [i for i in g.get("target_ids", []) if i not in ids]
                    for i in ids:
                        try:
                            p = meta("GET", i, params={"fields": kolom, "access_token": panjang})
                        except GagalMeta:
                            continue
                        if p.get("access_token"):
                            pages.append(p)
                if not pages:
                    raise GagalMeta("Tidak ada Page yang Anda kelola terbaca. Pastikan saat membuat kunci, Page Anda dicentang.")
                cfg = {"pilihan": [{"id": p["id"], "name": p["name"], "token": p["access_token"],
                                    "ig_id": (p.get("instagram_business_account") or {}).get("id"),
                                    "ig_user": (p.get("instagram_business_account") or {}).get("username")}
                                   for p in pages], "app_id": app_id}
                kata = (baca_brand().get("nama") or "").lower().split()
                pilih = next((p for p in cfg["pilihan"] if any(k in p["name"].lower() for k in kata if len(k) > 3)),
                             cfg["pilihan"][0])
                pakai_page(cfg, pilih["id"])
                flash(f"Tersambung ke Page “{cfg['page_name']}”"
                      + (f" dan Instagram @{cfg['ig_user']}." if cfg.get("ig_id") else
                         ". Instagram belum terhubung ke Page ini."), "ok" if cfg.get("ig_id") else "w")
            elif aksi == "pilih":
                pakai_page(cfg, fm.get("page_id"))
                flash(f"Sekarang memakai Page “{cfg['page_name']}”.", "ok")
            elif aksi == "putus":
                cfg = {}
                simpan_cfg(cfg)
                flash("Koneksi dihapus dari laptop ini.", "ok")
            elif aksi == "kunci_ai":  # GetRun
                lama = akses_ai()
                k = fm.get("api_key", "").strip() or lama.get("api_key", "")
                if not k.startswith("run_"):
                    raise ai.GagalAI("Kunci API GetRun biasanya diawali run_live_… Periksa lagi salinannya.")
                model = next((m for m in (fm.get("model"), lama.get("model")) if m in dict(ai.MODEL_PILIHAN)), ai.MODEL_AWAL)
                baru = {**lama, "api_key": k, "model": model,
                        "suara": fm.get("suara", "").strip() or lama.get("suara") or ai.SUARA_AWAL,
                        "penyedia": "gemini" if lama.get("gemini_key") else "getrun"}
                if ai.pakai_gemini(baru):  # teks lewat Gemini: GetRun cukup dicek kuncinya (saldo), tanpa tes teks
                    s, masalah = ai.saldo({**baru, "penyedia": "getrun"}), ""
                else:
                    s, masalah = ai.tes_kunci({**baru, "penyedia": "getrun"})
                toko.tulis("ai", baru)
                rp = f"Rp {s:,.0f}".replace(",", ".")
                if ai.pakai_gemini(baru):
                    flash(f"Kunci GetRun sah dan tersimpan ✓ (saldo {rp}). Dipakai untuk gambar (Render AI); "
                          "AI teks tetap memakai Gemini.", "ok")
                elif masalah:
                    flash(f"Kunci GetRun sah dan tersimpan ✓ (saldo {rp}), tetapi model yang dipilih belum mau menjawab: "
                          f"{masalah} Coba pilih model lain lalu Simpan lagi, atau pakai Gemini.", "w")
                else:
                    flash(f"Pengaturan GetRun tersimpan dan berfungsi ✓ Saldo GetRun: {rp}", "ok")
            elif aksi == "kunci_gemini":
                lama = akses_ai()
                k = fm.get("gemini_key", "").strip() or lama.get("gemini_key", "")
                if not k:
                    raise ai.GagalAI("Tempel kunci API Gemini dari aistudio.google.com (menu Kunci API).")
                daftar = ai.model_gemini(k)  # sekaligus memastikan kuncinya sah
                ids = [m for m, _ in daftar]
                pilih = fm.get("gemini_model") or lama.get("gemini_model")
                try:
                    tts = ai.model_tts_gemini(k)
                except ai.GagalAI:
                    tts = []
                try:
                    gbr = ai.model_gambar_gemini(k)
                except ai.GagalAI:
                    gbr = []
                sr = fm.get("gemini_suara") or lama.get("gemini_suara")
                tambahan = [(m, t) for m, t in (lama.get("gemini_daftar") or []) if m not in ids]  # model hasil ganti otomatis
                if pilih in dict(tambahan):
                    daftar, ids = [(pilih, pilih)] + daftar, [pilih] + ids
                baru = {**lama, "gemini_key": k, "gemini_model": pilih if pilih in ids else ids[0],
                        "gemini_daftar": daftar, "penyedia": "gemini", "gemini_tts": tts[0] if tts else "", "gemini_gambar": list(gbr[0]) if gbr else "",
                        "gemini_suara": sr if sr in dict(ai.SUARA_GEMINI) else ai.SUARA_GEMINI_AWAL}
                _, masalah = ai.tes_kunci(baru)
                ganti = ""
                if masalah and ("404" in masalah or "tidak ditemukan" in masalah):
                    # model sudah ditutup Google: coba model yang disarankan Google, lalu model lain di daftar
                    saran = [m.rstrip(".") for m in re.findall(r"models/(gemini[\w.\-]+)", masalah.split("Please", 1)[-1])]
                    calon = [m for m in saran if m != baru["gemini_model"]] + \
                            [m for m in ids if m != baru["gemini_model"] and m not in saran]
                    for m in calon[:8]:
                        _, gagal = ai.tes_kunci({**baru, "gemini_model": m})
                        if not gagal:
                            ganti, baru["gemini_model"], masalah = m, m, ""
                            if m not in ids:
                                baru["gemini_daftar"] = [(m, m)] + daftar
                            break
                toko.tulis("ai", baru)
                if masalah:
                    flash(f"Kunci Gemini sah dan tersimpan ✓, tetapi model {baru['gemini_model']} belum mau menjawab: "
                          f"{masalah} Coba pilih model lain lalu Simpan lagi.", "w")
                elif ganti:
                    flash(f"Model yang dipilih sudah ditutup Google, jadi diganti otomatis ke {ganti} ✓", "w")
                else:
                    flash(f"Gemini tersambung dan berfungsi ✓ AI teks memakai {baru['gemini_model']}"
                          + (f", suara narasi memakai {baru['gemini_tts']} (suara {baru['gemini_suara']})." if tts else
                             ". Model suara (TTS) tidak ditemukan untuk kunci ini: suara narasi tetap lewat GetRun."), "ok")
            elif aksi == "penyedia":
                lama = akses_ai()
                p = "gemini" if fm.get("penyedia") == "gemini" else "getrun"
                if not lama.get("gemini_key" if p == "gemini" else "api_key"):
                    raise ai.GagalAI("Isi dulu kuncinya di bawah sebelum memilih penyedia ini.")
                toko.tulis("ai", {**lama, "penyedia": p})
                flash(f"AI teks sekarang memakai {'Gemini' if p == 'gemini' else 'GetRun'}.", "ok")
            elif aksi in ("hapus_ai", "hapus_gemini"):
                lama = akses_ai()
                buang = ("gemini_key", "gemini_model", "gemini_daftar") if aksi == "hapus_gemini" else ("api_key", "model")
                baru = {k: v for k, v in lama.items() if k not in buang}
                if baru.get("penyedia") == ("gemini" if aksi == "hapus_gemini" else "getrun") or not baru.get("penyedia"):
                    baru["penyedia"] = "getrun" if baru.get("api_key") else "gemini" if baru.get("gemini_key") else ""
                toko.tulis("ai", baru)
                flash(f"Kunci {'Gemini' if aksi == 'hapus_gemini' else 'GetRun'} dihapus.", "ok")
            elif aksi == "tes_ai":
                ak = akses_ai()
                s, masalah = ai.tes_kunci(ak)
                if masalah:
                    raise ai.GagalAI(masalah)
                if ai.pakai_gemini(ak):
                    gbr = ""
                    if ak.get("api_key"):
                        try:
                            gbr = " Render AI gambar: GetRun, saldo Rp {:,.0f}.".format(ai.saldo(ak)).replace(",", ".")
                        except ai.GagalAI as e:
                            gbr = f" Render AI gambar (GetRun) bermasalah: {e}"
                    flash(f"AI teks berfungsi ✓ Gemini ({ak.get('gemini_model')}).{gbr}", "ok" if "bermasalah" not in gbr else "w")
                else:
                    flash(f"AI berfungsi ✓ Penyedia: GetRun. Saldo: Rp {s:,.0f}".replace(",", "."), "ok")
            elif aksi == "tes":
                pg = meta("GET", cfg["page_id"], params={"fields": "name,followers_count,fan_count", "access_token": cfg["page_token"]})
                info = {"fb": pg}
                if cfg.get("ig_id"):
                    info["ig"] = meta("GET", cfg["ig_id"], params={"fields": "username,followers_count,media_count", "access_token": cfg["page_token"]})
                flash("Koneksi berfungsi ✓", "ok")
        except (GagalMeta, ai.GagalAI) as e:
            flash(str(e), "b")
        if aksi != "tes":
            return redirect(url_for("koneksi"))
    return render_template("koneksi.html", info=info, hal="koneksi", akses=akses_ai(), gc=baca_google(),
                           google_kembali=url_for("google_kembali", _external=True),
                           model_pilihan=ai.MODEL_PILIHAN, model_awal=ai.MODEL_AWAL, suara_awal=ai.SUARA_AWAL,
                           suara_gemini=ai.SUARA_GEMINI, suara_gemini_awal=ai.SUARA_GEMINI_AWAL)


def pakai_page(cfg, page_id):
    p = next(x for x in cfg["pilihan"] if x["id"] == page_id)
    cfg.update(page_id=p["id"], page_name=p["name"], page_token=p["token"], ig_id=p["ig_id"], ig_user=p["ig_user"])
    simpan_cfg(cfg)


# ---------------------------------------------------------------- AI
def hari_ini():
    return dt.date.today().isoformat()


def tgl_indo(iso):
    bln = "Januari Februari Maret April Mei Juni Juli Agustus September Oktober November Desember".split()
    d = dt.date.fromisoformat(iso[:10])
    hari = "Senin Selasa Rabu Kamis Jumat Sabtu Minggu".split()[d.weekday()]
    return f"{hari}, {d.day} {bln[d.month - 1]} {d.year}"


app.jinja_env.filters["tgl"] = tgl_indo
app.jinja_env.filters["bulan"] = lambda ym: "Januari Februari Maret April Mei Juni Juli Agustus September Oktober November Desember".split()[int(ym[5:7]) - 1] + " " + ym[:4]
app.jinja_env.filters["jml_foto"] = lambda p: len(foto_posting(p))


def biaya_bulan_ini(d):
    awal = hari_ini()[:7]
    return sum(d.execute(f"select coalesce(sum(biaya),0) from {t} where dibuat like ?", (awal + "%",)).fetchone()[0]
               for t in ("riset", "usulan", "video"))


@app.route("/strategi", methods=["GET", "POST"])
def strategi():
    if request.method == "POST":
        toko.tulis("brand", {k: request.form.get(k, "").strip() for k in ai.BRAND_AWAL})
        flash("Strategi brand tersimpan. Usulan berikutnya memakai data ini.", "ok")
        return redirect(url_for("strategi"))
    return render_template("strategi.html", b=baca_brand(), hal="strategi")


@app.route("/usulan")
def usulan():
    d = db()
    rows = d.execute("select * from usulan where status!='ditolak' order by "
                     "case status when 'baru' then 0 when 'disetujui' then 1 else 2 end, id desc limit 40").fetchall()
    daftar = [dict(r) | {"x": json.loads(r["data"])} for r in rows]
    return render_template("usulan.html", daftar=daftar, biaya=biaya_bulan_ini(d), hal="usulan",
                           ditolak=d.execute("select count(*) from usulan where status='ditolak'").fetchone()[0])


def topik_berita(b):
    """Topik yang dicari di Google News: isian Strategi brand, atau kata kunci SEO bila dikosongkan."""
    return berita.pecah_topik(b.get("topik_berita")) or berita.pecah_topik(b.get("kata_kunci"))


def ringkas_laporan():
    """Hasil konten 90 hari terakhir sebagai bahan AI. Kosong bila datanya masih terlalu sedikit untuk disimpulkan."""
    lap = toko.baca("laporan") or {}
    if not lap.get("isi") or lap.get("page_id") != baca_cfg().get("page_id"):
        return ""
    batas = (dt.datetime.now() - dt.timedelta(days=90)).strftime("%Y-%m-%dT%H:%M")
    r = rekap([x for x in lap["isi"] if x["waktu"] >= batas])
    if len(r["isi"]) < 5 or not r["terbaik"]:
        return ""
    return ("Rata-rata tanggapan per format: " + "; ".join(f"{f['nama']} {f['rata']:.1f} ({f['jumlah']} konten)" for f in r["format"])
            + "\nPaling banyak ditanggapi:\n" + "\n".join(
                f"- {x['format']}: {' '.join((x['teks'] or '(tanpa teks)').split())[:120]}" for x in r["terbaik"]))


def buat_riset(d, brand, tgl, arahan):
    """Kumpulkan berita, minta AI merangkum yang nyambung, lalu simpan beserta sumbernya. Mengembalikan baris riset."""
    topik = ([" ".join(arahan.split())[:80]] if arahan else []) + topik_berita(brand)
    isi, gagal = berita.kumpulkan(topik)
    tren, dibuang, biaya = ai.riset(akses_ai(), brand, tgl, isi, arahan)
    sumber = {"tren": tren, "berita": len(isi), "gagal": gagal, "topik": min(len(topik), berita.MAKS_TOPIK), "dibuang": dibuang}
    rid = d.execute("insert into riset(tanggal,arahan,teks,biaya,dibuat,sumber) values(?,?,?,?,?,?)",
                    (hari_ini(), arahan, ai.teks_tren(tren), biaya, sekarang(), json.dumps(sumber, ensure_ascii=False))).lastrowid
    d.commit()
    return d.execute("select * from riset where id=?", (rid,)).fetchone()


def isi_riset(r):
    """Tren + sumber dari baris riset. None untuk riset lama yang dibuat tanpa sumber."""
    try:
        return json.loads(r["sumber"] or "null")
    except ValueError:
        return None


@app.post("/usulan/buat")
def usulan_buat():
    b = baca_brand()
    if not (b.get("tentang") and b.get("produk")):
        flash("Isi dulu menu Strategi brand (minimal 'Tentang brand' dan 'Produk'), supaya AI tahu bisnis ini.", "b")
        return redirect(url_for("strategi"))
    d = db()
    arahan = request.form.get("arahan", "").strip()[:500]
    tgl = tgl_indo(hari_ini())
    try:
        r = d.execute("select * from riset where tanggal=? and arahan=? order by id desc", (hari_ini(), arahan)).fetchone()
        # riset hari ini dipakai ulang supaya hemat, kecuali yang belum menemukan tren bersumber
        if not r or "riset_baru" in request.form or not (isi_riset(r) or {}).get("tren"):
            r = buat_riset(d, b, tgl, arahan)
        rid, teks, s = r["id"], r["teks"], isi_riset(r)
        catatan = "\n".join(f"- [{x['status']}] {json.loads(x['data'])['judul']}: {x['catatan']}" for x in d.execute(
            "select * from usulan where catatan!='' order by id desc limit 12"))
        judul = "\n".join("- " + json.loads(x["data"])["judul"] for x in d.execute(
            "select data from usulan order by id desc limit 40"))
        hasil, biaya = ai.usulan(akses_ai(), b, tgl, teks, catatan, judul, arahan, ringkas_laporan())
        for i, x in enumerate(hasil):
            d.execute("insert into usulan(riset_id,tanggal,data,status,catatan,biaya,dibuat) values(?,?,?,?,?,?,?)",
                      (rid, hari_ini(), json.dumps(x, ensure_ascii=False), "baru", "", biaya if i == 0 else 0, sekarang()))
        d.commit()
        if s["tren"]:
            flash(f"{len(hasil)} usulan baru siap ditinjau, dengan bahan {len(s['tren'])} tren dari berita asli. "
                  "Sumbernya ada di menu Riset & tren.", "ok")
        elif s["gagal"] and s["gagal"] == s["topik"]:
            flash(f"Google News tidak bisa dihubungi, jadi {len(hasil)} usulan ini dibuat dari data brand saja, tanpa tren.", "w")
        else:
            flash(f"Tidak ada berita yang cocok, jadi {len(hasil)} usulan ini dibuat dari data brand saja, tanpa tren.", "w")
    except ai.GagalAI as e:
        flash(str(e), "b")
    return redirect(url_for("usulan"))


@app.post("/usulan/<int:uid>/<aksi>")
def usulan_aksi(uid, aksi):
    d = db()
    u = d.execute("select * from usulan where id=?", (uid,)).fetchone()
    if not u:
        return redirect(url_for("usulan"))
    catatan = request.form.get("catatan", "").strip()[:1000]
    if aksi in ("revisi", "tolak") and not catatan:
        flash("Tulis catatan dulu supaya AI tahu apa yang perlu diubah.", "b")
        return redirect(url_for("usulan") + f"#u{uid}")
    if aksi == "setujui":
        d.execute("update usulan set status='disetujui' where id=?", (uid,))
        flash("Usulan disetujui. Klik “Pakai untuk posting” saat fotonya siap.", "ok")
    elif aksi == "tolak":
        d.execute("update usulan set status='ditolak', catatan=? where id=?", (catatan, uid))
        flash("Usulan ditolak. Catatan Anda dipakai agar usulan berikutnya lebih pas.", "ok")
    elif aksi == "revisi":
        try:
            baru, b = ai.revisi(akses_ai(), baca_brand(), json.loads(u["data"]), catatan)
            d.execute("update usulan set data=?, status='baru', catatan=?, biaya=biaya+? where id=?",
                      (json.dumps(baru, ensure_ascii=False), catatan, b, uid))
            flash("Usulan sudah direvisi AI. Silakan tinjau lagi.", "ok")
        except ai.GagalAI as e:
            flash(str(e), "b")
    elif aksi == "kembalikan":
        d.execute("update usulan set status='baru' where id=?", (uid,))
    d.commit()
    return redirect(url_for("usulan") + f"#u{uid}")


@app.route("/riset")
def riset():
    rows = db().execute("select * from riset order by id desc limit 20").fetchall()
    return render_template("riset.html", rows=[dict(r) | {"s": isi_riset(r)} for r in rows], topik=topik_berita(baca_brand())[:berita.MAKS_TOPIK],
                           hal="riset")


# ---------------------------------------------------------------- video Reels
AUDIO_OK = (".mp3", ".m4a", ".wav", ".aac", ".ogg", ".opus", ".webm")  # .webm = rekaman langsung dari browser


def simpan_audio(berkas, jenis):
    """Simpan upload suara/musik (jenis "suara" atau "musik"). Mengembalikan nama berkas atau None."""
    if not berkas or not berkas.filename:
        return None
    ext = os.path.splitext(berkas.filename)[1].lower()
    if ext not in AUDIO_OK:
        flash(f"{berkas.filename} dilewati: hanya MP3, M4A, WAV, AAC, OGG.", "w")
        return None
    nama = (os.path.splitext(berkas.filename)[0][:40].replace(" ", "_") if jenis == "musik" else uuid.uuid4().hex[:12]) + ext
    nama = "".join(ch for ch in nama if ch.isalnum() or ch in "._-") or uuid.uuid4().hex[:12] + ext
    folder = toko.folder(jenis)
    berkas.save(os.path.join(folder, nama))
    if ext == ".webm":
        # rekaman browser sering tanpa info durasi -> ubah ke M4A supaya durasi video bisa dihitung
        import subprocess
        import imageio_ffmpeg
        asal, baru = os.path.join(folder, nama), os.path.join(folder, nama[:-5] + ".m4a")
        r = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-i", asal,
                            "-vn", "-c:a", "aac", "-b:a", "160k", baru], capture_output=True)
        if r.returncode == 0 and os.path.exists(baru):
            os.remove(asal)
            nama = os.path.basename(baru)
    toko.simpan(jenis, nama)
    return nama


@app.route("/video")
def video_daftar():
    d = db()
    vids = [dict(v) | {"n": json.loads(v["naskah"])} for v in d.execute("select * from video order by id desc limit 30")]
    us = [dict(u) | {"x": json.loads(u["data"])} for u in d.execute(
        "select * from usulan where status in ('disetujui','baru') order by status='disetujui' desc, id desc limit 30")]
    return render_template("video.html", vids=vids, us=us, hal="video")


@app.post("/video/naskah")
def video_naskah():
    d = db()
    u = d.execute("select * from usulan where id=?", (request.form.get("usulan_id", 0, type=int),)).fetchone()
    if not u:
        flash("Pilih satu usulan dulu.", "b")
        return redirect(url_for("video_daftar"))
    try:
        n, b = ai.naskah(akses_ai(), baca_brand(), json.loads(u["data"]))
    except ai.GagalAI as e:
        flash(str(e), "b")
        return redirect(url_for("video_daftar"))
    vid = d.execute("insert into video(usulan_id,naskah,foto,status,progres,biaya,dibuat) values(?,?,?,?,?,?,?)",
                    (u["id"], json.dumps(n, ensure_ascii=False), "[]", "naskah", 0, b, sekarang())).lastrowid
    d.commit()
    flash("Naskah siap. Periksa teksnya, pilih foto, lalu tekan Rakit video.", "ok")
    return redirect(url_for("video_edit", vid=vid))


@app.route("/video/<int:vid>", methods=["GET", "POST"])
def video_edit(vid):
    d = db()
    v = d.execute("select * from video where id=?", (vid,)).fetchone()
    if not v:
        return redirect(url_for("video_daftar"))
    if request.method == "POST":
        if v["status"] == "merakit":
            flash("Video sedang dirakit, tunggu selesai dulu.", "w")
            return redirect(url_for("video_edit", vid=vid))
        fm = request.form
        n = json.loads(v["naskah"])
        n["judul_video"] = fm.get("judul_video", n["judul_video"]).strip()
        for i, s in enumerate(n["adegan"]):
            s["judul"] = fm.get(f"judul{i}", s["judul"]).strip()
            s["poin"] = [p.strip() for p in fm.get(f"poin{i}", "\n".join(s["poin"])).splitlines() if p.strip()][:3]
            s["narasi"] = fm.get(f"narasi{i}", s["narasi"]).strip() or s["narasi"]
        foto = [int(x) for x in fm.getlist("foto")][:5]
        vo = simpan_audio(request.files.get("vo"), "suara") or (None if fm.get("hapus_vo") else v["vo"])
        musik = simpan_audio(request.files.get("musik_baru"), "musik") or (
            fm.get("musik") if fm.get("musik") in toko.daftar("musik") else None)
        d.execute("update video set naskah=?, foto=?, vo=?, musik=? where id=?",
                  (json.dumps(n, ensure_ascii=False), json.dumps(foto), vo, musik, vid))
        d.commit()
        if fm.get("aksi") == "suara_ai":
            teks = " ".join(s["narasi"] for s in n["adegan"])
            try:
                nama, b = ai.suara(akses_ai(), teks, toko.folder("suara"))
                toko.simpan("suara", nama)
                d.execute("update video set vo=?, biaya=coalesce(biaya,0)+? where id=?", (nama, b, vid))
                d.commit()
                flash(f"Suara AI siap (± Rp {b:,.0f}). Dengarkan dulu, lalu tekan Rakit video.".replace(",", "."), "ok")
            except ai.GagalAI as e:
                flash(str(e), "b")
            return redirect(url_for("video_edit", vid=vid))
        if fm.get("aksi") == "rakit":
            if dijeda():
                flash("Aplikasi sedang diperbarui. Tekan Rakit video lagi 1–2 menit lagi.", "w")
                return redirect(url_for("video_edit", vid=vid))
            if not foto:
                flash("Pilih minimal 1 foto proyek sebagai latar video.", "b")
                return redirect(url_for("video_edit", vid=vid))
            d.execute("update video set status='merakit', progres=0, pesan='' where id=?", (vid,))
            d.commit()
            threading.Thread(target=rakit_video, args=(vid, toko.brand()), daemon=True).start()
            flash("Video sedang dirakit. Biasanya 2–4 menit; halaman ini memperbarui sendiri.", "ok")
        else:
            flash("Perubahan tersimpan.", "ok")
        return redirect(url_for("video_edit", vid=vid))
    n = json.loads(v["naskah"])
    vo_dur = perakit.durasi_audio(toko.jalur("suara", v["vo"])) if v["vo"] else 0
    durs = perakit.hitung_durasi(n["adegan"], vo_dur)
    fotos = d.execute("select * from foto order by id desc").fetchall()
    musiks = toko.daftar("musik")
    return render_template("video_edit.html", v=v, n=n, durs=durs, total=sum(durs), vo_dur=vo_dur,
                           pilih=json.loads(v["foto"] or "[]"), fotos=fotos, musiks=musiks, hal="video",
                           label=perakit.LABEL)


def rakit_video(vid, b):
    toko.pakai(b)  # thread baru: tentukan brand-nya
    c = toko.Db(b)
    v = c.execute("select * from video where id=?", (vid,)).fetchone()
    try:
        n = json.loads(v["naskah"])
        ids = json.loads(v["foto"])
        rows = {r["id"]: r["file"] for r in c.execute(
            f"select id,file from foto where id in ({','.join('?' * len(ids))})", ids)}
        foto = [toko.jalur("foto", rows[i]) for i in ids if i in rows]
        nama = f"reels_{vid}_{uuid.uuid4().hex[:6]}.mp4"
        brand = baca_brand()

        def progres(p):
            c.execute("update video set progres=? where id=?", (p, vid))
            c.commit()

        musik = toko.jalur("musik", v["musik"]) if v["musik"] else None
        perakit.rakit(n["adegan"], foto, os.path.join(toko.folder("video"), nama),
                      vo=toko.jalur("suara", v["vo"]) if v["vo"] else None,
                      musik=musik if musik and os.path.exists(musik) else None,
                      merek=brand.get("nama") or "", website=brand.get("website") or "", progres=progres,
                      hemat=toko.PAKAI_SB)  # online: ukuran berkas dibatasi (penyimpanan gratis maks 50 MB)
        toko.simpan("video", nama)
        if v["file"]:
            toko.hapus("video", v["file"])
        c.execute("update video set status='selesai', file=?, progres=1, pesan='' where id=?", (nama, vid))
    except Exception as e:
        log.exception("Rakit video %s gagal", vid)
        c.execute("update video set status='gagal', pesan=? where id=?", (f"Gagal merakit: {e}", vid))
    c.commit()
    c.close()


@app.route("/video/<int:vid>/status")
def video_status(vid):
    v = db().execute("select status, progres, pesan, file from video where id=?", (vid,)).fetchone()
    return dict(v) if v else {}


@app.post("/video/<int:vid>/hapus")
def video_hapus(vid):
    d = db()
    v = d.execute("select * from video where id=? and status!='merakit'", (vid,)).fetchone()
    if v:
        if v["file"]:
            toko.hapus("video", v["file"])
        d.execute("delete from video where id=?", (vid,))
        d.commit()
        flash("Video dihapus.", "ok")
    return redirect(url_for("video_daftar"))


@app.route("/berkas-video/<path:nama>")
def berkas_video(nama):
    return kirim_berkas("video", nama, unduh=request.args.get("unduh") == "1")


@app.route("/berkas-suara/<path:nama>")
def berkas_suara(nama):
    return kirim_berkas("suara", nama)


# ---------------------------------------------------------------- kalender konten (rencana bulanan)
BULAN_ID = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "mei": 5, "may": 5, "jun": 6, "jul": 7, "agu": 8, "ags": 8,
            "aug": 8, "sep": 9, "okt": 10, "oct": 10, "nov": 11, "des": 12, "dec": 12}
KOLOM_CSV = {  # kolom kalender -> kata kunci judul kolom di CSV (huruf kecil)
    "nomor": ["no"], "jadwal": ["tanggal", "jadwal"], "format": ["format"], "topik": ["produk", "topik"],
    "target": ["target"], "bahan": ["bahan"], "prompt": ["prompt", "panduan"], "caption": ["caption"],
    "komentar": ["komentar"], "status": ["status"], "folder": ["folder"], "nama_file": ["nama file"],
    "catatan": ["catatan"],
}


def baca_tanggal(teks):
    """'Jumat, 1 Jan 2027 · 19.00' -> '2027-01-01T19:00'. Kosong bila tidak terbaca."""
    m = re.search(r"(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})\D+(\d{1,2})[.:](\d{2})", teks or "")
    if not m or m.group(2)[:3].lower() not in BULAN_ID:
        return ""
    try:
        return dt.datetime(int(m.group(3)), BULAN_ID[m.group(2)[:3].lower()], int(m.group(1)),
                           int(m.group(4)), int(m.group(5))).strftime("%Y-%m-%dT%H:%M")
    except ValueError:
        return ""


def baca_csv_kalender(isi):
    """Baris CSV jadwal konten -> daftar dict kolom kalender. Judul kolom dicocokkan dengan kata kunci."""
    import csv
    import io
    teks = isi.decode("utf-8-sig", errors="replace")
    pemisah = ";" if teks.split("\n", 1)[0].count(";") > teks.split("\n", 1)[0].count(",") else ","
    baris = list(csv.reader(io.StringIO(teks), delimiter=pemisah))
    if not baris:
        return [], []
    judul = [j.strip().lower() for j in baris[0]]
    peta = {}
    for kol, kunci in KOLOM_CSV.items():
        for i, j in enumerate(judul):
            if i in peta.values():
                continue
            if (j == "no" if kunci == ["no"] else any(k in j for k in kunci)):
                peta[kol] = i
                break
    hasil, salah = [], []
    for n, r in enumerate(baris[1:], start=2):
        if not any(x.strip() for x in r):
            continue
        d = {k: (r[i].strip() if i < len(r) else "") for k, i in peta.items()}
        d["jadwal"] = baca_tanggal(d.get("jadwal", ""))
        if not d["jadwal"]:
            salah.append(f"Baris {n}: tanggal & jam tidak terbaca.")
            continue
        hasil.append(d)
    if "caption" not in peta:
        salah.insert(0, "Kolom 'Caption' tidak ditemukan di file.")
    return hasil, salah


_POLA_SUMBER = re.compile(r"^[ \t]*ambil gambar dari[^:\n]*:(.*)$", re.M | re.I)


def sumber_gambar(k):
    """Reel dengan baris 'Ambil gambar dari: 14, 15' di prompt: nomor konten yang gambarnya dipakai. Selain itu []."""
    m = "reel" in (k["format"] or "").lower() and _POLA_SUMBER.search(k["prompt"] or "")
    return list(dict.fromkeys(int(x) for x in re.findall(r"\d+", m.group(1)))) if m else []


def gambar_sumber(d, k):
    """(ID foto dari konten sumber sesuai urutan, nomor yang gambarnya belum siap, nomor yang tidak ada di kalender).
    Sumber dicari di bulan yang sama dengan Reel."""
    baris = {}
    for r in d.execute("select * from kalender where jadwal like ? order by jadwal", (k["jadwal"][:7] + "%",)).fetchall():
        angka = re.sub(r"\D", "", r["nomor"] or "")
        if angka and r["id"] != k["id"]:
            baris.setdefault(int(angka), r)
    judul = {r["id"]: r["judul"] for r in d.execute("select id, judul from foto")}
    ids, belum, hilang = [], [], []
    for no in sumber_gambar(k):
        r = baris.get(no)
        if not r:
            hilang.append(no)
            continue
        p = r["posting_id"] and d.execute("select * from posting where id=?", (r["posting_id"],)).fetchone()
        punya = foto_posting(p) if p else []
        if not punya:  # belum dijadwalkan (mis. ditahan): pakai hasil render bila semuanya sudah jadi
            slot = slot_render(r, judul)[0]
            punya = [x["id"] for x in slot] if slot and all(x["id"] for x in slot) else []
        punya = [i for i in punya if i in judul]
        if punya:
            ids += [i for i in punya if i not in ids]
        else:
            belum.append(no)
    return ids, belum, hilang


def prompt_render(k):
    """Prompt gambar AI dari baris kalender: [(label, prompt)] dan rasio. Reel: baris 'Gambar A: …'; Feed: seluruh prompt."""
    teks = (k["prompt"] or "").strip()
    reel = "reel" in (k["format"] or "").lower()
    if sumber_gambar(k):
        return [], "9:16"  # Reel memakai gambar konten lain: tidak ada gambar baru yang dibuat
    daftar = [(m.group(1).upper(), m.group(2).strip()) for m in
              re.finditer(r"^\s*Gambar\s+([A-Z])[^:]*:\s*(.+)$", teks, re.M | re.I)]
    if not daftar and teks:
        daftar = [("", teks)]
    return daftar[:5], ai.rasio_dari_teks(teks, "9:16" if reel else "4:5")


def ids_render(k):
    try:
        return [int(i) for i in json.loads(k["render"] or "[]")] if "render" in k.keys() else []
    except (ValueError, TypeError):
        return []


def tugas_render(k):
    """Gambar GetRun yang sedang dibuat untuk baris ini: {label: {id, rasio, mulai}}."""
    try:
        t = json.loads(k["render_tugas"] or "{}")
        return t if isinstance(t, dict) else {}
    except (ValueError, TypeError, KeyError, IndexError):
        return {}


_kunci_render = threading.Lock()
_render_jalan = set()  # (brand, id kalender) yang sedang dicek: dua tab tidak mengunduh gambar yang sama dua kali


def ambil_render(d, k):
    """Cek gambar GetRun yang sedang dibuat; yang sudah jadi disimpan ke galeri. Mengembalikan (berubah, pesan gagal)."""
    kunci = (toko.brand(), k["id"])
    with _kunci_render:
        if kunci in _render_jalan:
            return False, []
        _render_jalan.add(kunci)
    try:
        return _ambil_render(d, k)
    finally:
        with _kunci_render:
            _render_jalan.discard(kunci)


def _ambil_render(d, k):
    tugas = tugas_render(k)
    if not tugas:
        return False, []
    baru, gagal, sisa = [], [], {}
    for label, t in tugas.items():
        try:
            hasil = ai.cek_gambar_getrun(akses_ai(), t["id"], t.get("rasio") or "1:1", toko.folder("foto"))
        except ai.GagalUnduh as e:
            # gambar sudah jadi & ditagih: simpan nomor tugasnya, unduh lagi nanti (hasil GetRun berlaku 7 hari)
            if time.time() - t.get("mulai", 0) < 6 * 86400:
                if not t.get("unduh"):
                    log.warning("Render %s tugas %s: %s", label, t["id"], e)
                sisa[label] = {**t, "unduh": str(e)}
            else:
                gagal.append(f"Gambar {label}: {e}" if label else str(e))
            continue
        except ai.GagalAI as e:
            # GetRun tidak bisa dihubungi: status tugas belum diketahui (bisa jadi sudah jadi & ditagih),
            # jadi jangan dibuang; coba lagi nanti selama hasil GetRun masih berlaku
            if "Tidak bisa menghubungi" in str(e) and time.time() - t.get("mulai", 0) < 6 * 86400:
                sisa[label] = t
            else:
                log.warning("Render %s tugas %s dibuang: %s", label, t["id"], e)
                gagal.append(f"Gambar {label}: {e}" if label else str(e))
            continue
        if hasil is None:
            if time.time() - t.get("mulai", 0) > 900 and not t.get("unduh"):
                log.warning("Render %s tugas %s dibuang: lebih dari 15 menit belum selesai", label, t["id"])
                gagal.append(f"Gambar {label}: terlalu lama di GetRun (lebih dari 15 menit). Coba Render lagi.")
            else:
                sisa[label] = t
            continue
        nama, _ = hasil
        toko.simpan("foto", nama)
        judul = f"{k['nomor'] or ''}{label} {k['topik'] or ''} (AI)".strip()[:80]
        baru.append(d.execute("insert into foto(file,judul,dibuat) values(?,?,?)", (nama, judul, sekarang())).lastrowid)
    if not baru and not gagal and sisa == tugas:
        return False, []
    # Pengecekan bisa makan waktu (GetRun lambat). Baca ulang baris ini supaya tugas yang baru dipesan
    # (tombol Render) atau foto yang ditambahkan selama itu tidak tertimpa data lama.
    kini = d.execute("select render, render_tugas from kalender where id=?", (k["id"],)).fetchone()
    antre = tugas_render(kini)
    for label, t in tugas.items():
        if (antre.get(label) or {}).get("id") == t["id"]:  # label ini belum diganti tugas baru
            if label in sisa:
                antre[label] = sisa[label]
            else:
                antre.pop(label)
    if baru:
        d.execute("update kalender set render=?, status=case when status in ('Belum','Siap Render','') or status is null "
                  "then 'Selesai' else status end where id=?", (json.dumps(ids_render(kini) + baru), k["id"]))
    d.execute("update kalender set render_tugas=? where id=?", (json.dumps(antre) if antre else None, k["id"]))
    d.commit()
    return bool(baru or gagal), gagal


def slot_render(k, judul):
    """Kotak gambar per prompt: [{label, prompt, id}] (id = hasil render terbaru untuk label itu) + hasil lain."""
    daftar, rasio = prompt_render(k)
    ids = [i for i in ids_render(k) if i in judul]
    per_label = {}
    for i in ids:  # urutan lama -> baru: yang terbaru menang
        m = re.match(r"^\s*\d*([A-Z])\s", judul[i] or "")
        per_label[m.group(1) if m else ""] = i
    proses = tugas_render(k)
    slot = [{"label": lb, "prompt": pr, "id": per_label.get(lb), "proses": lb in proses,
             "unduh": (proses.get(lb) or {}).get("unduh")} for lb, pr in daftar]
    dipakai = {x["id"] for x in slot}
    return slot, [i for i in ids if i not in dipakai], rasio


def status_kalender(k):
    """Status yang ditampilkan: ikut posting bila sudah dijadwalkan, selain itu status dari CSV."""
    if k["p_status"]:
        return {"terjadwal": "Terjadwal", "mengirim": "Sedang dikirim", "terkirim": "Terkirim",
                "sebagian": "Sebagian terkirim", "gagal": "Gagal", "terputus": "Perlu dicek"}.get(k["p_status"], k["p_status"])
    return k["status"] or "Belum"


def impor_kalender(d, rows, sumber=None, hapus_hilang=True):
    """Masukkan baris jadwal ke kalender. CSV biasa: cocokkan tanggal+topik. Worksheet (sumber='sheet'):
    cocokkan nomor konten di bulan yang sama, dan baris mendatang yang sudah tidak ada di worksheet dihapus
    (posting terjadwalnya ikut dibatalkan). Baris yang sudah dijadwalkan tidak diubah diam-diam.
    Mengembalikan (baru, diperbarui, dilewati, dihapus)."""
    baru = ubah = lewat = hapus = 0
    kolom = list(KOLOM_CSV)
    terlihat = set()
    for r in rows:
        ada = None
        if sumber and (r.get("nomor") or "").strip():
            ada = d.execute("select id, posting_id from kalender where sumber=? and nomor=? and substr(jadwal,1,7)=?",
                            (sumber, r["nomor"].strip(), r["jadwal"][:7])).fetchone()
            if ada and ada["id"] in terlihat:
                ada = None  # nomor ganda di worksheet: cocokkan lewat tanggal+topik
        if not ada:
            ada = d.execute("select id, posting_id from kalender where jadwal=? and topik=?",
                            (r["jadwal"], r.get("topik", ""))).fetchone()
        nilai = [r.get(k, "") for k in kolom]
        if not ada:
            cur = d.execute(f"insert into kalender({','.join(kolom)},sumber,dibuat) values({','.join('?' * (len(kolom) + 2))})",
                            (*nilai, sumber, sekarang()))
            terlihat.add(cur.lastrowid)
            baru += 1
            continue
        terlihat.add(ada["id"])
        if ada["posting_id"] and d.execute("select 1 from posting where id=?", (ada["posting_id"],)).fetchone():
            lewat += 1  # sudah dijadwalkan: jangan diubah diam-diam
            continue
        lama = d.execute(f"select {','.join(kolom)} from kalender where id=?", (ada["id"],)).fetchone()
        if [lama[k] or "" for k in kolom] != nilai:
            d.execute(f"update kalender set {','.join(k + '=?' for k in kolom)}, posting_id=null where id=?",
                      (*nilai, ada["id"]))
            ubah += 1
        if sumber:
            d.execute("update kalender set sumber=? where id=?", (sumber, ada["id"]))
    bulan = {r["jadwal"][:7] for r in rows}  # hanya bulan yang ada di worksheet: tab bulan lain tidak tersentuh
    if sumber and rows and hapus_hilang:
        for k in d.execute("select k.id, k.posting_id, k.jadwal, p.status from kalender k left join posting p on p.id=k.posting_id "
                           "where k.sumber=? and k.jadwal>?", (sumber, sekarang())).fetchall():
            if k["id"] in terlihat or k["jadwal"][:7] not in bulan or k["status"] in ("mengirim", "terkirim", "sebagian", "terputus"):
                continue
            if k["posting_id"]:
                d.execute("delete from posting where id=? and status in ('terjadwal','gagal')", (k["posting_id"],))
            d.execute("delete from kalender where id=?", (k["id"],))
            hapus += 1
    d.commit()
    return baru, ubah, lewat, hapus


def sinkron_sheet(b):
    """Baca worksheet Google Sheets brand ini dan perbarui kalender. Mengembalikan pesan ringkas."""
    toko.pakai(b)
    gc = baca_google()
    if not (gdrive.tersambung(gc) and gc.get("sheet_url")):
        return ""
    try:
        rows, salah = baca_csv_kalender(gdrive.ekspor_sheet(gc, gc["sheet_url"]))
        if not rows:
            raise gdrive.GagalGoogle("worksheet kosong atau kolom tanggal tidak terbaca. " + " ".join(salah[:2]))
        with toko.Db(b) as d:
            baru, ubah, lewat, hapus = impor_kalender(d, rows, "sheet", hapus_hilang=not salah)
        pesan = f"{tgl_indo(sekarang())} {sekarang()[11:]}: {baru} baru, {ubah} diperbarui, {hapus} dihapus"
        if lewat:
            pesan += f", {lewat} sudah terjadwal (tidak diubah)"
        if salah:  # baris rusak: jangan ada yang dihapus, supaya salah ketik tidak membatalkan jadwal
            pesan += f". ⚠ {len(salah)} baris tidak terbaca ({salah[0]}); baris yang hilang tidak dihapus sampai diperbaiki"
    except gdrive.GagalGoogle as e:
        pesan = f"⚠ {tgl_indo(sekarang())} {sekarang()[11:]}: {e}"
    toko.tulis("google", {**baca_google(), "sinkron_waktu": sekarang(), "sinkron_pesan": pesan})
    return pesan


def sinkron_semua(b=None):
    """Sinkron worksheet untuk satu brand (tombol) atau semua brand yang sudah 3 jam belum disinkron."""
    batas = (dt.datetime.now() - dt.timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M")
    for x in ([b] if b else BRANDS):
        try:
            toko.pakai(x)
            gc = baca_google()
            if b or (gc.get("sheet_url") and (gc.get("sinkron_waktu") or "") < batas):
                sinkron_sheet(x)
        except Exception:
            log.exception("Sinkron worksheet error (%s)", x)


@app.post("/kalender/sinkron")
def kalender_sinkron():
    pesan = sinkron_sheet(toko.brand())
    flash(("Worksheet disinkron ✓ " + pesan) if pesan and not pesan.startswith("⚠") else
          (pesan or "Google Sheets belum diatur di menu Koneksi."), "ok" if pesan and not pesan.startswith("⚠") else "b")
    return redirect(url_for("kalender"))


@app.route("/kalender", methods=["GET", "POST"])
def kalender():
    d = db()
    if request.method == "POST":
        f = request.files.get("csv")
        if not f or not f.filename.lower().endswith(".csv"):
            flash("Pilih file CSV (dari Google Sheets: File → Download → CSV).", "b")
            return redirect(url_for("kalender"))
        rows, salah = baca_csv_kalender(f.read())
        baru, ubah, lewat, _ = impor_kalender(d, rows)
        d.commit()
        pesan = f"Impor selesai: {baru} konten baru, {ubah} diperbarui"
        pesan += f", {lewat} dilewati karena sudah dijadwalkan." if lewat else "."
        flash(pesan, "ok" if rows else "b")
        for x in salah[:5]:
            flash(x, "w")
        return redirect(url_for("kalender", bulan=rows[0]["jadwal"][:7] if rows else None))
    semua = d.execute("select k.*, p.status as p_status, p.hasil as p_hasil, p.foto_ids as p_foto_ids, "
                      "p.foto_id as p_foto_id, v.status as v_status, v.file as v_file from kalender k "
                      "left join posting p on p.id=k.posting_id left join video v on v.id=k.video_id "
                      "order by k.jadwal").fetchall()
    bulan_ada = sorted({k["jadwal"][:7] for k in semua})
    bulan = request.args.get("bulan") or next((b for b in bulan_ada if b >= sekarang()[:7]),
                                              bulan_ada[-1] if bulan_ada else "")
    minggu = {}
    for k in semua:
        if k["jadwal"][:7] != bulan:
            continue
        tgl = int(k["jadwal"][8:10])
        ke = min((tgl - 1) // 7 + 1, 4) if tgl <= 31 else 4
        minggu.setdefault(ke, []).append(k)
    foto = {r["id"]: r["file"] for r in d.execute("select id, file from foto")}
    galeri = d.execute("select id, judul from foto order by id desc limit 200").fetchall()
    judul = {r["id"]: r["judul"] for r in d.execute("select id, judul from foto")}
    return render_template("kalender.html", bahan_ai=bahan_ai, minggu=minggu, bulan=bulan, bulan_ada=bulan_ada, foto=foto, galeri=galeri,
                           ids_render=ids_render, prompt_render=prompt_render, slot_render=lambda k: slot_render(k, judul), bisa_render=bool(ai.penyedia_gambar(akses_ai())),
                           penyedia_gambar=ai.penyedia_gambar(akses_ai()),
                           status_kalender=status_kalender, sekarang=sekarang(), hal="kalender", ap=baca_autopilot(),
                           gc=baca_google(),
                           json=json)


def jadwalkan_konten(d, k, ids, ke_fb, ke_ig, alt="", video_id=None):
    """Buat posting terjadwal dari baris kalender (foto/carousel, atau Reel bila video_id). Mengembalikan jadwalnya."""
    with _jadwal_kunci:
        # Baca ulang dari database: k bisa sudah basi bila konten yang sama baru saja dijadwalkan proses lain.
        kini = d.execute("select posting_id from kalender where id=?", (k["id"],)).fetchone()
        pid = kini["posting_id"] if kini else k["posting_id"]
        ada = pid and d.execute("select status, jadwal from posting where id=?", (pid,)).fetchone()
        if ada and ada["status"] in ("mengirim", "terkirim", "terputus"):
            return ada["jadwal"]  # sudah (mungkin) tayang: jangan dibuat dua kali
        if ada:  # posting terjadwal/gagal sebelumnya diganti yang baru
            d.execute("delete from posting where id=?", (pid,))
        jadwal = k["jadwal"] if k["jadwal"] > sekarang() else sekarang()
        cur = d.execute("insert into posting(foto_id,foto_ids,video_id,cap_fb,cap_ig,alt,komentar,ke_fb,ke_ig,jadwal,status,dibuat) "
                        "values(?,?,?,?,?,?,?,?,?,?,?,?)",
                        (ids[0] if ids else None, json.dumps(ids), video_id, (k["caption"] or "").strip(), "", alt[:2000],
                         (k["komentar"] or "").strip(), ke_fb, ke_ig, jadwal, "terjadwal", sekarang()))
        d.execute("update kalender set posting_id=? where id=?", (cur.lastrowid, k["id"]))
        d.commit()
        return jadwal


def mulai_render(d, k, daftar, rasio, ref=None):
    """Buat gambar AI untuk kotak-kotak di daftar [(label, prompt)]. GetRun: hanya memesan (hasil diambil
    ambil_render). Gemini: langsung dibuat. Mengembalikan (pesan berhasil, daftar pesan gagal)."""
    if ai.penyedia_gambar(akses_ai()) == "getrun":
        tugas = tugas_render(k)
        daftar = [x for x in daftar if x[0] not in tugas]
        if not daftar:
            return "", []
        gagal = []
        try:
            ref_url = ai.unggah_ref_getrun(akses_ai(), ref) if ref else None
            for label, prompt in daftar:
                tugas[label] = {"id": ai.mulai_gambar_getrun(akses_ai(), prompt, rasio, ref_url),
                                "rasio": rasio, "mulai": time.time()}
        except ai.GagalAI as e:
            gagal.append(str(e))
        if tugas:
            d.execute("update kalender set render_tugas=? where id=?", (json.dumps(tugas), k["id"]))
            d.commit()
        return ("GetRun sedang membuat gambar (± 30 detik per gambar)." if tugas else ""), gagal
    baru, gagal = [], []
    for label, prompt in daftar:
        try:
            nama, _ = ai.gambar(akses_ai(), prompt, rasio, toko.folder("foto"), ref)
        except ai.GagalAI as e:
            gagal.append(f"Gambar {label}: {e}" if label else str(e))
            if any(x in str(e) for x in ("kuota", "penagihan", "Kunci", "Saldo", "saldo")):
                break  # gambar berikutnya pasti gagal juga
            continue
        toko.simpan("foto", nama)
        judul = f"{k['nomor'] or ''}{label} {k['topik'] or ''} (AI)".strip()[:80]
        baru.append(d.execute("insert into foto(file,judul,dibuat) values(?,?,?)", (nama, judul, sekarang())).lastrowid)
    if baru:
        d.execute("update kalender set render=?, status=case when status in ('Belum','Siap Render','') or status is null "
                  "then 'Selesai' else status end where id=?", (json.dumps(ids_render(k) + baru), k["id"]))
        d.commit()
    return (f"{len(baru)} gambar AI selesai dan masuk Galeri foto ✓" if baru else ""), gagal


def buat_naskah_reel(d, k):
    """Naskah Reel dari baris kalender; foto latar = Gambar A, B, C. Mengembalikan id video. Bisa GagalAI."""
    ide = {"judul": k["topik"], "format": k["format"], "target": k["target"], "bahan": k["bahan"],
           "caption": k["caption"], "panduan_rekam_dan_edit": _POLA_SUMBER.sub("", k["prompt"] or "").strip(), "catatan": k["catatan"]}
    catatan = ("Ide ini dari kalender konten. Ikuti pesan utama dan teks layar di 'panduan_rekam_dan_edit' sebisa "
               "mungkin, tetapi tetap tepat 5 adegan. Bila panduan meminta video pendek (misalnya maksimal 15 detik), "
               "buat narasi singkat: total 35-60 kata dan poin seperlunya. Caption sudah ada, jangan diulang utuh.")
    n, b = ai.naskah(akses_ai(), baca_brand(), ide, catatan)
    judul = {r["id"]: r["judul"] for r in d.execute("select id, judul from foto")}
    slot, lain, _ = slot_render(k, judul)
    latar = ([x["id"] for x in slot if x["id"]] or lain)[:5]  # urutan Gambar A, B, C
    if sumber_gambar(k):
        latar = gambar_sumber(d, k)[0][:5]
    vid = d.execute("insert into video(usulan_id,naskah,foto,status,progres,biaya,dibuat) values(?,?,?,?,?,?,?)",
                    (None, json.dumps(n, ensure_ascii=False), json.dumps(latar), "naskah", 0, b, sekarang())).lastrowid
    d.execute("update kalender set video_id=? where id=?", (vid, k["id"]))
    d.commit()
    return vid


def bahan_ai(k):
    """Kolom Bahan menyebut AI sebagai kata sendiri (bukan 'lantai', 'pakai', 'rantai')."""
    return bool(re.search(r"\bai\b", (k["bahan"] or "").lower()))


def latar_video(v):
    try:
        return [i for i in json.loads(v["foto"] or "[]") if isinstance(i, int)]
    except (ValueError, TypeError):
        return []


# ---------------------------------------------------------------- Autopilot
AUTOPILOT_AWAL = {"aktif": False, "hari": 2, "fb": 1, "ig": 1}
_KATA_UMUM = {"marmer", "granit", "granite", "marble", "lantai", "dapur", "meja", "kitchen", "island", "persiapan",
              "ramadan", "mewah", "foyer", "wastafel", "tangga", "dinding", "kamar", "mandi", "untuk", "dengan", "rumah",
              "kontainer", "container", "desain", "custom", "batu", "alam", "sample", "contoh", "slab"}
PERLU_FOTO = "Butuh foto asli: unggah lewat ⬆ Unggah hasil (ambil otomatis dari Google Drive menyusul)."


def baca_autopilot():
    return {**AUTOPILOT_AWAL, **(toko.baca("autopilot") or {})}


def foto_contoh(d, k):
    """Foto sample/slab asli di galeri yang cocok dengan topik (mis. judul 'sample Travertine'), untuk Render AI."""
    kata = {w for w in re.findall(r"[a-z]{4,}", (k["topik"] or "").lower()) if w not in _KATA_UMUM}
    if not kata:
        return None
    for f in d.execute("select file, judul from foto order by id desc"):
        j = (f["judul"] or "").lower()
        if "(ai)" not in j and any(x in j for x in ("sample", "contoh", "slab")) and kata & set(re.findall(r"[a-z]{4,}", j)):
            return toko.jalur("foto", f["file"])
    return None


def _catat_auto(d, kid, pesan):
    d.execute("update kalender set auto_pesan=?, auto_waktu=? where id=?", (pesan[:500], sekarang(), kid))
    d.commit()


def autopilot_baris(d, k, ap):
    """Satu langkah Autopilot untuk satu baris kalender. Dipanggil berulang (tiap menit) sampai konten terjadwal."""
    def ambil():
        return d.execute("select * from kalender where id=?", (k["id"],)).fetchone()
    if sumber_gambar(k):  # Reel dari gambar konten lain: tunggu gambarnya siap, tidak membuat gambar baru
        ids, belum, hilang = gambar_sumber(d, k)
        if hilang or belum:
            if hilang:
                pesan = f"Menunggu: konten nomor {', '.join(map(str, hilang))} tidak ada di kalender bulan ini. Cek tulisan \u201cAmbil gambar dari\u201d."
            else:
                pesan = f"Menunggu gambar dari konten nomor {', '.join(map(str, belum))}\u2026"
            if k["auto_pesan"] != pesan:
                _catat_auto(d, k["id"], pesan)
            return
        siapkan_reel(d, k, ap, ids)
        return
    daftar, rasio = prompt_render(k)
    if not (bahan_ai(k) and daftar):
        bahan_asli_drive(d, k, ap)
        return
    # 1. gambar AI
    with _auto_kunci:
        if tugas_render(k):
            _, gagal = ambil_render(d, k)
            if gagal:
                _catat_auto(d, k["id"], "⚠ " + " · ".join(gagal)[:400])
                return
            k = ambil()
            if tugas_render(k):
                return  # masih dibuat GetRun
        judul = {r["id"]: r["judul"] for r in d.execute("select id, judul from foto")}
        slot, _, rasio = slot_render(k, judul)
        kurang = [(x["label"], x["prompt"]) for x in slot if not x["id"]]
        if kurang:
            _, gagal = mulai_render(d, k, kurang, rasio, foto_contoh(d, k))
            _catat_auto(d, k["id"], ("⚠ " + " · ".join(gagal)[:400]) if gagal else f"Membuat {len(kurang)} gambar AI…")
            return
    ids = [x["id"] for x in slot]
    if "reel" not in (k["format"] or "").lower():  # 2a. Feed / carousel: langsung dijadwalkan
        jadwal = jadwalkan_konten(d, k, ids[:MAKS_FOTO], ap["fb"], ap["ig"])
        _catat_auto(d, k["id"], f"Siap ✓ Terjadwal {tgl_indo(jadwal)} jam {jadwal[11:]}.")
        return
    siapkan_reel(d, k, ap, ids)  # 2b


def siapkan_reel(d, k, ap, ids):
    """Satu langkah Reel dengan latar foto ids: naskah -> suara -> rakit -> jadwal."""
    v = k["video_id"] and d.execute("select * from video where id=?", (k["video_id"],)).fetchone()
    if not v:
        _catat_auto(d, k["id"], "Menulis naskah Reel…")
        buat_naskah_reel(d, d.execute("select * from kalender where id=?", (k["id"],)).fetchone())
        return
    if v["status"] == "merakit":
        return
    if v["status"] == "gagal":
        _catat_auto(d, k["id"], f"⚠ {v['pesan'] or 'Rakit video gagal.'} Buka Reel lalu Rakit video lagi.")
        return
    if v["status"] != "selesai":
        if not v["vo"]:
            _catat_auto(d, k["id"], "Membuat suara narasi…")
            n = json.loads(v["naskah"])
            nama, b = ai.suara(akses_ai(), " ".join(x["narasi"] for x in n["adegan"]), toko.folder("suara"))
            toko.simpan("suara", nama)
            d.execute("update video set vo=?, biaya=coalesce(biaya,0)+? where id=?", (nama, b, v["id"]))
        if not latar_video(v):
            d.execute("update video set foto=? where id=?", (json.dumps(ids[:5]), v["id"]))
        d.execute("update video set status='merakit', progres=0, pesan='' where id=?", (v["id"],))
        _catat_auto(d, k["id"], "Merakit video Reel… (2–4 menit)")
        rakit_video(v["id"], toko.brand())
        return
    jadwal = jadwalkan_konten(d, k, latar_video(v)[:1], ap["fb"], ap["ig"], video_id=v["id"])
    _catat_auto(d, k["id"], f"Reel siap ✓ Terjadwal {tgl_indo(jadwal)} jam {jadwal[11:]}.")


def cek_video_reel(path):
    """Syarat Reel Facebook/Instagram: tegak (9:16) dan 3–90 detik. Mengembalikan pesan salah atau ''."""
    import imageio_ffmpeg
    try:
        gen = imageio_ffmpeg.read_frames(path)
        meta = next(gen)
        gen.close()
    except Exception:
        return "file tidak terbaca sebagai video."
    lebar, tinggi = meta.get("size") or (0, 0)
    if int(meta.get("rotate") or 0) % 180 == 90:  # video HP yang direkam tegak sering disimpan mendatar + tanda putar
        lebar, tinggi = tinggi, lebar
    durasi = float(meta.get("duration") or 0)
    if lebar and tinggi and lebar >= tinggi:
        return f"ukurannya {lebar}×{tinggi} (mendatar). Reel harus tegak 9:16, mis. 1080×1920."
    if durasi and not 3 <= durasi <= 90:
        return f"durasinya {durasi:.0f} detik. Reel harus 3–90 detik."
    return ""


def bahan_asli_drive(d, k, ap):
    """Konten berbahan foto/video asli: ambil file dari Google Drive (nama berawalan nomor konten), lalu jadwalkan."""
    gc = baca_google()
    if not (gdrive.tersambung(gc) and gc.get("folder_url")):
        if k["auto_pesan"] != PERLU_FOTO:
            _catat_auto(d, k["id"], PERLU_FOTO)
        return
    induk = gdrive.id_dari_link(gc["folder_url"])
    gambar, video = gdrive.cari_bahan(gc, induk, k["folder"], k["nomor"])
    reel = "reel" in (k["format"] or "").lower()
    if reel and video:
        f = video[0]
        nama = f"asli_{k['id']}_{uuid.uuid4().hex[:6]}{os.path.splitext(f['name'])[1].lower() or '.mp4'}"
        _catat_auto(d, k["id"], f"Mengambil video {f['name']} dari Google Drive…")
        path = gdrive.unduh(gc, f["id"], os.path.join(toko.folder("video"), nama))
        salah = cek_video_reel(path)
        if salah:
            os.remove(path)
            _catat_auto(d, k["id"], f"⚠ Video {f['name']} di Drive belum bisa jadi Reel: {salah} Ganti filenya; dicoba lagi 30 menit lagi.")
            return
        toko.simpan("video", nama)
        naskah = {"judul_video": k["topik"] or f["name"], "adegan": [], "asli": True}
        vid = d.execute("insert into video(usulan_id,naskah,foto,status,progres,biaya,file,dibuat) values(?,?,?,?,?,?,?,?)",
                        (None, json.dumps(naskah, ensure_ascii=False), "[]", "selesai", 1, 0, nama, sekarang())).lastrowid
        d.execute("update kalender set video_id=?, drive_link=? where id=?", (vid, f.get("webViewLink") or "", k["id"]))
        d.commit()
        jadwal = jadwalkan_konten(d, k, [], ap["fb"], ap["ig"], video_id=vid)
        _catat_auto(d, k["id"], f"Video asli dari Drive ✓ Terjadwal {tgl_indo(jadwal)} jam {jadwal[11:]}.")
        return
    if not reel and gambar:
        ids = []
        _catat_auto(d, k["id"], f"Mengambil {len(gambar[:MAKS_FOTO])} foto dari Google Drive…")
        for f in gambar[:MAKS_FOTO]:
            judul = os.path.splitext(f["name"])[0][:80]
            lama = d.execute("select id from foto where judul=? order by id desc", (judul,)).fetchone()
            if lama:  # sudah pernah diunduh (percobaan sebelumnya terputus): jangan dobel di galeri
                ids.append(lama["id"])
                continue
            nama = uuid.uuid4().hex[:12] + (os.path.splitext(f["name"])[1].lower() or ".jpg")
            gdrive.unduh(gc, f["id"], os.path.join(toko.folder("foto"), nama))
            toko.simpan("foto", nama)
            ids.append(d.execute("insert into foto(file,judul,dibuat) values(?,?,?)",
                                 (nama, judul, sekarang())).lastrowid)
        d.execute("update kalender set drive_link=? where id=?", (gambar[0].get("webViewLink") or "", k["id"]))
        d.commit()
        jadwal = jadwalkan_konten(d, k, ids, ap["fb"], ap["ig"])
        _catat_auto(d, k["id"], f"{len(ids)} foto asli dari Drive ✓ Terjadwal {tgl_indo(jadwal)} jam {jadwal[11:]}.")
        return
    angka = re.sub(r"\D", "", k["nomor"] or "")
    awalan = f"{int(angka):02d} - " if angka else "nomor konten"
    pesan = (f"Menunggu {'video' if reel else 'foto'} asli di Google Drive: folder \u201c{k['folder'] or 'induk'}\u201d, "
             f"nama file berawalan \u201c{awalan}\u201d.")
    if k["auto_pesan"] != pesan:
        _catat_auto(d, k["id"], pesan)


def simpan_hasil_drive(d, k):
    """Salin hasil buatan aplikasi (gambar AI, video Reel rakitan) ke Google Drive: folder induk/kolom Folder Drive,
    memakai kolom Nama File. Gagal di sini tidak membatalkan posting."""
    gc = baca_google()
    if not (gdrive.tersambung(gc) and gc.get("folder_url")):
        return
    try:
        folder = gdrive.subfolder(gc, gdrive.id_dari_link(gc["folder_url"]), k["folder"] or "")
        dasar = os.path.splitext(k["nama_file"] or f"{k['nomor'] or k['id']} - {k['topik'] or 'konten'}")[0].strip()
        link = ""
        v = k["video_id"] and d.execute("select file, naskah from video where id=?", (k["video_id"],)).fetchone()
        if v and v["file"] and '"asli": true' not in (v["naskah"] or ""):
            link = gdrive.unggah(gc, toko.jalur("video", v["file"]), dasar + ".mp4", folder, "video/mp4")
        judul = {r["id"]: (r["file"], r["judul"]) for r in d.execute("select id, file, judul from foto")}
        slot, _, _ = slot_render(k, {i: j for i, (_, j) in judul.items()})
        gbr = [(x["label"], judul[x["id"]][0]) for x in slot if x["id"] in judul]
        for label, f in gbr:
            nama = dasar + (f" - Gambar {label}" if label and (len(gbr) > 1 or v) else "") + ".jpg"
            l_ = gdrive.unggah(gc, toko.jalur("foto", f), nama, folder, "image/jpeg")
            link = link or l_
        d.execute("update kalender set drive_link=? where id=?", (link or f"https://drive.google.com/drive/folders/{folder}", k["id"]))
    except gdrive.GagalGoogle as e:
        d.execute("update kalender set drive_link=?, drive_coba=? where id=?",
                  (f"⚠ Gagal menyimpan ke Drive (dicoba lagi 30 menit lagi): {e}", sekarang(), k["id"]))
    d.commit()


def jalankan_autopilot():
    """Satu putaran Autopilot. Putaran lain (mis. dari tombol Simpan) menunggu, supaya konten tidak terjadwal dobel."""
    with _jalan_kunci:
        if not dijeda():
            _putaran_autopilot()


def _putaran_autopilot():
    """Untuk setiap brand dengan Autopilot aktif: siapkan konten kalender yang tayang dalam H-x hari."""
    for b in BRANDS:
        try:
            toko.pakai(b)
            ap = baca_autopilot()
            batas = (dt.datetime.now() + dt.timedelta(days=int(ap["hari"]))).strftime("%Y-%m-%dT%H:%M")
            tadi = (dt.datetime.now() - dt.timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M")
            with toko.Db(b) as d:
                if ap["aktif"]:
                    rows = d.execute("select k.*, p.status as p_status from kalender k left join posting p on p.id=k.posting_id "
                                     "where k.jadwal>? and k.jadwal<=? and coalesce(k.tahan,0)=0 order by k.jadwal",
                                     (sekarang(), batas)).fetchall()
                    for k in rows:
                        if k["p_status"] or k["status"] == "Diposting manual":
                            continue  # sudah terjadwal/terkirim; posting gagal ditangani lewat Jadwal & riwayat
                        if (k["auto_pesan"] or "").startswith("⚠") and (k["auto_waktu"] or "") > tadi:
                            continue  # baru gagal: tunggu 30 menit sebelum mencoba lagi
                        kini = d.execute("select tahan, posting_id from kalender where id=?", (k["id"],)).fetchone()
                        if not kini or kini["tahan"] or kini["posting_id"] != k["posting_id"]:
                            continue  # ditahan, dihapus, atau dijadwalkan pengguna selagi putaran ini berjalan
                        try:
                            autopilot_baris(d, k, ap)
                        except (ai.GagalAI, GagalMeta, gdrive.GagalGoogle) as e:
                            _catat_auto(d, k["id"], f"⚠ {e}")
                        except Exception as e:
                            log.exception("[%s] Autopilot baris %s", b, k["id"])
                            _catat_auto(d, k["id"], f"⚠ Kesalahan {e.__class__.__name__}. Dicoba lagi 30 menit lagi.")
                # Hasil yang sudah dijadwalkan (oleh Autopilot atau tombol) disalin ke Google Drive.
                # Yang gagal dicoba lagi setelah 30 menit.
                gc = baca_google()
                if gdrive.tersambung(gc) and gc.get("folder_url"):
                    for k in d.execute("select k.* from kalender k join posting p on p.id=k.posting_id "
                                       "where k.jadwal>? and p.status in ('terjadwal','terkirim') and "
                                       "(k.drive_link is null or (k.drive_link like '⚠%' and coalesce(k.drive_coba,'')<?))",
                                       (tadi, tadi)).fetchall():
                        simpan_hasil_drive(d, k)
        except Exception:
            log.exception("Autopilot error (%s)", b)


# ---------------------------------------------------------------- hapus otomatis berkas yang sudah tayang
UMUR_BERSIH = 47  # jam setelah tayang; dicek tiap jam, jadi berkas hilang paling lambat 2 hari setelah tayang


def baca_bersih():
    return {"aktif": True, **(toko.baca("bersih") or {})}


def _md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for potong in iter(lambda: f.read(1 << 20), b""):
            h.update(potong)
    return h.hexdigest()


def _id_json(teks):
    try:
        return [int(i) for i in json.loads(teks or "[]")]
    except (ValueError, TypeError):
        return []


def bersihkan_brand(d):
    """Hapus foto/video di server yang semua postingnya sudah terkirim lengkap lebih dari UMUR_BERSIH jam lalu.
    Hanya bila berkas yang sama persis (md5) masih ada di Google Drive. Drive tidak pernah diubah.
    Mengembalikan (jumlah foto, jumlah video)."""
    gc = baca_google()
    if not (gdrive.tersambung(gc) and gc.get("folder_url")):
        return 0, 0
    batas = (dt.datetime.now() - dt.timedelta(hours=UMUR_BERSIH)).strftime("%Y-%m-%dT%H:%M")
    posting = d.execute("select * from posting").fetchall()
    selesai = {p["id"] for p in posting if p["status"] == "terkirim" and (p["tayang"] or p["jadwal"]) <= batas}
    if not selesai:
        return 0, 0
    kal = d.execute("select * from kalender").fetchall()
    videos = d.execute("select id, file, foto, naskah from video").fetchall()
    # pemakai: ID posting yang memakai berkas; None = dipakai sesuatu yang belum diposting (jangan dihapus)
    foto_pakai, video_pakai = {}, {}
    for p in posting:
        for i in foto_posting(p):
            foto_pakai.setdefault(i, set()).add(p["id"])
        if p["video_id"]:
            video_pakai.setdefault(p["video_id"], set()).add(p["id"])
    for v in videos:
        for i in _id_json(v["foto"]):
            foto_pakai.setdefault(i, set()).update(video_pakai.get(v["id"]) or {None})
    for k in kal:
        for i in ids_render(k):
            foto_pakai.setdefault(i, set()).add(k["posting_id"])
        if sumber_gambar(k):  # Reel yang akan/sudah memakai gambar konten lain
            for i in gambar_sumber(d, k)[0]:
                foto_pakai.setdefault(i, set()).add(k["posting_id"])
        if k["video_id"]:
            video_pakai.setdefault(k["video_id"], set()).add(k["posting_id"])
    folder_kal = {k["posting_id"]: k["folder"] or "" for k in kal if k["posting_id"]}
    induk, cache = gdrive.id_dari_link(gc["folder_url"]), {}

    def di_drive(jenis, nama, pakai):
        """Berkas yang sama persis masih ada di folder Drive kontennya (atau folder induk)."""
        path = toko.jalur(jenis, nama)
        if not path or not os.path.exists(path):
            return False
        tempat = [folder_kal[p] for p in pakai if p in folder_kal]
        for sub in dict.fromkeys(tempat + [""] * bool(tempat)):
            if sub not in cache:
                fid = gdrive.subfolder(gc, induk, sub, buat=False)
                cache[sub] = {f.get("md5Checksum") for f in gdrive.daftar(gc, fid)} if fid else set()
            if _md5(path) in cache[sub]:
                return True
        return False

    nf = nv = 0
    for f in d.execute("select * from foto").fetchall():
        pakai = foto_pakai.get(f["id"])
        if not pakai or not pakai <= selesai or re.search(r"sample|contoh", f["judul"] or "", re.I):
            continue  # belum tayang, masih dipakai konten lain, atau foto contoh untuk Render AI
        if di_drive("foto", f["file"], pakai):
            toko.hapus("foto", f["file"])
            d.execute("delete from foto where id=?", (f["id"],))
            d.commit()
            nf += 1
    for v in videos:
        pakai = video_pakai.get(v["id"])
        if not v["file"] or not pakai or not pakai <= selesai or not di_drive("video", v["file"], pakai):
            continue
        toko.hapus("video", v["file"])
        if '"asli": true' in (v["naskah"] or ""):
            d.execute("delete from video where id=?", (v["id"],))
        else:  # naskahnya tetap disimpan, bisa dirakit ulang
            d.execute("update video set file=null, status='naskah', pesan=? where id=?",
                      ("Video sudah tayang dan dihapus dari server. Arsipnya ada di Google Drive.", v["id"]))
        d.commit()
        nv += 1
    return nf, nv


_bersih_terakhir = 0.0


def bersihkan():
    """Setiap 1 jam, untuk semua brand: hapus berkas yang sudah tayang dari server."""
    global _bersih_terakhir
    if dijeda() or time.time() - _bersih_terakhir < 3600:
        return
    _bersih_terakhir = time.time()
    with _jalan_kunci:  # tidak bersamaan dengan Autopilot yang sedang menyiapkan foto/video
        for b in BRANDS:
            try:
                toko.pakai(b)
                if not baca_bersih()["aktif"]:
                    continue
                with toko.Db(b) as d:
                    nf, nv = bersihkan_brand(d)
                if nf or nv:
                    log.info("[%s] Hapus otomatis: %s foto, %s video", b, nf, nv)
                    toko.tulis("bersih", {**baca_bersih(), "waktu": sekarang(), "foto": nf, "video": nv})
            except gdrive.GagalGoogle as e:
                log.warning("[%s] Hapus otomatis ditunda: %s", b, e)
            except Exception:
                log.exception("Hapus otomatis error (%s)", b)


@app.post("/galeri/otomatis")
def atur_bersih():
    aktif = bool(request.form.get("aktif"))
    toko.tulis("bersih", {**baca_bersih(), "aktif": aktif})
    flash("Hapus otomatis AKTIF." if aktif else "Hapus otomatis dimatikan. Foto lama tetap tersimpan.", "ok")
    return redirect(url_for("galeri"))


def autopilot_loop():
    """Setiap 1 menit: satu langkah Autopilot (gambar, naskah, suara, rakit, jadwal) untuk semua brand."""
    while True:
        sinkron_semua()
        jalankan_autopilot()
        bersihkan()
        time.sleep(60)


@app.post("/kalender/<int:kid>/<aksi>")
def aksi_kalender(kid, aksi):
    d = db()
    k = d.execute("select * from kalender where id=?", (kid,)).fetchone()
    if not k:
        abort(404)
    balik = redirect(url_for("kalender", bulan=k["jadwal"][:7]) + f"#k{kid}")
    if aksi == "unggah":
        ada = k["posting_id"] and d.execute("select status from posting where id=?", (k["posting_id"],)).fetchone()
        if ada and ada["status"] != "gagal":
            flash("Konten ini sudah dijadwalkan. Batalkan dulu di Jadwal & riwayat bila ingin mengganti foto.", "w")
            return balik
        fm = request.form
        ada_foto = {r[0] for r in d.execute("select id from foto")}
        ids = [int(i) for i in fm.getlist("pakai") if i.isdigit() and int(i) in ada_foto]
        ids += simpan_foto(sorted(request.files.getlist("foto"), key=lambda x: (x.filename or "").lower()))
        ke_fb, ke_ig = int("fb" in fm), int("ig" in fm)
        if not ids or len(ids) > MAKS_FOTO or not (ke_fb or ke_ig) or not (k["caption"] or "").strip():
            flash("Pilih gambar hasil render atau unggah 1–10 foto (JPG/PNG), pilih Facebook atau Instagram, "
              "dan pastikan caption terisi.", "b")
            return balik
        jadwal = jadwalkan_konten(d, k, ids, ke_fb, ke_ig, fm.get("alt", "").strip())
        if jadwal == sekarang():
            flash("Jadwalnya sudah lewat, jadi posting dikirim dalam 1 menit ke depan.", "w")
        else:
            flash(f"Terjadwal: {tgl_indo(jadwal)} jam {jadwal[11:]}. Akan terkirim otomatis.", "ok")
    elif aksi == "render":
        daftar, rasio = prompt_render(k)
        hanya = request.form.get("label")
        if hanya is not None:  # render ulang satu kotak saja
            daftar = [x for x in daftar if x[0] == hanya]
        if not daftar:
            flash("Baris ini belum punya prompt gambar.", "b")
            return balik
        ref = None
        if request.form.get("referensi", "").isdigit():
            f = d.execute("select file from foto where id=?", (int(request.form["referensi"]),)).fetchone()
            ref = toko.jalur("foto", f["file"]) if f else None
        if not _auto_kunci.acquire(timeout=20):
            flash("Autopilot sedang menyiapkan konten. Coba klik lagi sebentar lagi.", "w")
            return balik
        try:
            pesan, gagal = mulai_render(d, k, daftar, rasio, ref)
        finally:
            _auto_kunci.release()
        if pesan:
            flash(pesan + (" Biarkan halaman ini terbuka: gambar muncul sendiri di kotaknya."
                           if "GetRun" in pesan else " Cek hasilnya di baris ini."), "ok")
        elif not gagal:
            flash("Gambar ini masih dibuat GetRun. Tunggu sebentar.", "w")
        for g_ in gagal[:3]:
            flash(g_, "b")
        return balik
    elif aksi == "jadwal_reel":
        ada = k["posting_id"] and d.execute("select status from posting where id=?", (k["posting_id"],)).fetchone()
        if ada and ada["status"] != "gagal":
            flash("Reel ini sudah dijadwalkan. Lihat di Jadwal & riwayat.", "w")
            return balik
        v = k["video_id"] and d.execute("select * from video where id=?", (k["video_id"],)).fetchone()
        if not v or v["status"] != "selesai" or not v["file"]:
            flash("Video Reel belum jadi. Klik Buka Reel, lalu Rakit video sampai muncul 'Video jadi ✓'.", "b")
            return balik
        ke_fb, ke_ig = int(bool(request.form.get("fb"))), int(bool(request.form.get("ig")))
        if not (ke_fb or ke_ig) or not (k["caption"] or "").strip():
            flash("Pilih Facebook dan/atau Instagram, dan pastikan caption terisi.", "b")
            return balik
        jadwal = jadwalkan_konten(d, k, latar_video(v)[:1], ke_fb, ke_ig, video_id=v["id"])
        if jadwal == sekarang():
            flash("Jadwalnya sudah lewat, jadi Reel dikirim dalam 1 menit (prosesnya 2–5 menit).", "w")
        else:
            flash(f"Reel terjadwal: {tgl_indo(jadwal)} jam {jadwal[11:]}. Akan terkirim otomatis ke "
                  f"{' & '.join(x for x, y in (('Facebook', ke_fb), ('Instagram', ke_ig)) if y)}.", "ok")
    elif aksi == "cek_render":
        berubah, gagal = ambil_render(d, k)
        for g in gagal[:3]:
            flash(g, "b")
        k = d.execute("select render_tugas from kalender where id=?", (kid,)).fetchone()
        return jsonify(berubah=berubah, sisa=len(tugas_render(k)))
    elif aksi == "buang_render":
        fid = request.form.get("foto", type=int)
        d.execute("update kalender set render=? where id=?", (json.dumps([i for i in ids_render(k) if i != fid]), kid))
        d.commit()
        return balik
    elif aksi == "reel":
        v = k["video_id"] and d.execute("select id, file, naskah from video where id=?", (k["video_id"],)).fetchone()
        if v and '"asli": true' in (v["naskah"] or "") and v["file"]:
            return redirect(url_for("berkas_video", nama=v["file"]))  # video asli dari Drive: tidak dirakit
        if v:
            return redirect(url_for("video_edit", vid=v["id"]))
        try:
            vid = buat_naskah_reel(d, k)
        except ai.GagalAI as e:
            flash(str(e), "b")
            return balik
        flash("Naskah Reel dari kalender siap. Periksa teksnya, pilih foto latar, buat suara, lalu tekan Rakit video.", "ok")
        return redirect(url_for("video_edit", vid=vid))
    elif aksi == "tahan":
        d.execute("update kalender set tahan=1 where id=?", (kid,))
        p = k["posting_id"] and d.execute("select status from posting where id=?", (k["posting_id"],)).fetchone()
        if p and p["status"] == "terjadwal":  # jadwalnya dibatalkan; gambar & video tetap tersimpan
            d.execute("delete from posting where id=?", (k["posting_id"],))
            d.execute("update kalender set posting_id=null where id=?", (kid,))
        d.commit()
        flash("Ditahan ✋ Konten ini tidak tayang otomatis sampai Anda klik Lanjutkan.", "ok")
    elif aksi == "lanjut":
        d.execute("update kalender set tahan=0, auto_pesan=null where id=?", (kid,))
        d.commit()
        flash("Autopilot dilanjutkan untuk konten ini.", "ok")
    elif aksi == "manual":
        d.execute("update kalender set status='Diposting manual' where id=?", (kid,))
        d.commit()
        flash("Ditandai sudah diposting manual.", "ok")
    elif aksi == "status":
        st = request.form.get("status", "")
        if st in ("Belum", "Siap Render", "Selesai", "Diposting manual"):
            d.execute("update kalender set status=? where id=?", (st, kid))
            d.commit()
    elif aksi == "hapus":
        d.execute("delete from kalender where id=?", (kid,))
        d.commit()
        flash("Baris kalender dihapus (posting yang sudah terjadwal tidak ikut terhapus).", "ok")
    return balik


@app.post("/autopilot")
def atur_autopilot():
    fm = request.form
    hari = fm.get("hari", type=int)
    ap = {"aktif": bool(fm.get("aktif")), "hari": hari if hari in (1, 2, 3, 5, 7) else 2,
          "fb": int(bool(fm.get("fb"))), "ig": int(bool(fm.get("ig")))}
    if ap["aktif"] and not (ap["fb"] or ap["ig"]):
        flash("Pilih Facebook dan/atau Instagram untuk Autopilot.", "b")
        return redirect(url_for("kalender"))
    toko.tulis("autopilot", ap)
    if ap["aktif"]:
        threading.Thread(target=jalankan_autopilot, daemon=True).start()
        flash(f"Autopilot AKTIF 🤖 Konten disiapkan otomatis {ap['hari']} hari sebelum tayang, lalu dijadwalkan.", "ok")
    else:
        flash("Autopilot dimatikan. Konten yang sudah terjadwal tetap tayang.", "ok")
    return redirect(url_for("kalender"))


# ---------------------------------------------------------------- Google Drive & Sheets
def baca_google():
    return toko.baca("google") or {}


@app.post("/google/<aksi>")
def google_aksi(aksi):
    gc = baca_google()
    fm = request.form
    try:
        if aksi == "kunci":
            cid = fm.get("client_id", "").strip() or gc.get("client_id", "")
            rahasia = fm.get("client_secret", "").strip() or gc.get("client_secret", "")
            if not cid.endswith(".apps.googleusercontent.com") or not rahasia:
                raise gdrive.GagalGoogle("Client ID biasanya diakhiri .apps.googleusercontent.com, dan Client Secret wajib diisi.")
            baru = {**gc, "client_id": cid, "client_secret": rahasia}
            if cid != gc.get("client_id"):
                baru.pop("refresh_token", None)
                baru.pop("email", None)
            toko.tulis("google", baru)
            return redirect(url_for("google_masuk"))
        if aksi == "atur":
            sheet, folder = fm.get("sheet_url", "").strip(), fm.get("folder_url", "").strip()
            pesan = []
            if sheet:
                if not gdrive.id_dari_link(sheet):
                    raise gdrive.GagalGoogle("Link Google Sheets tidak dikenali.")
                rows, salah = baca_csv_kalender(gdrive.ekspor_sheet(gc, sheet))
                if not rows:
                    raise gdrive.GagalGoogle("Worksheet terbaca tetapi tidak ada baris jadwal. " + " ".join(salah[:2]))
                pesan.append(f"worksheet terbaca ({len(rows)} konten)")
            if folder:
                fid = gdrive.id_dari_link(folder)
                i = gdrive.info(gc, fid) if fid else {}
                if i.get("mimeType") != gdrive.FOLDER:
                    raise gdrive.GagalGoogle("Link folder Google Drive tidak dikenali. Buka foldernya di Drive lalu salin link dari browser.")
                pesan.append(f"folder Drive “{i.get('name')}” terbaca")
            toko.tulis("google", {**gc, "sheet_url": sheet, "folder_url": folder, "sinkron_waktu": ""})
            if sheet:
                threading.Thread(target=sinkron_semua, args=(toko.brand(),), daemon=True).start()
            teks = ", ".join(pesan)
            flash("Tersimpan ✓ " + (teks[:1].upper() + teks[1:] + "." if teks else ""), "ok")
        elif aksi == "putus":
            toko.tulis("google", {k: v for k, v in gc.items() if k not in ("refresh_token", "email")})
            flash("Google diputus. Kalender tetap; sinkron worksheet & Drive berhenti.", "ok")
    except gdrive.GagalGoogle as e:
        flash(str(e), "b")
    return redirect(url_for("koneksi") + "#google")


@app.route("/google/masuk")
def google_masuk():
    gc = baca_google()
    if not (gc.get("client_id") and gc.get("client_secret")):
        flash("Isi Client ID dan Client Secret Google dulu.", "b")
        return redirect(url_for("koneksi") + "#google")
    session["google_state"] = uuid.uuid4().hex
    return redirect(gdrive.alamat_login(gc, url_for("google_kembali", _external=True), session["google_state"]))


@app.route("/google/kembali")
def google_kembali():
    gc = baca_google()
    if request.args.get("error"):
        flash(f"Login Google dibatalkan ({request.args['error']}).", "w")
    elif not request.args.get("state") or request.args.get("state") != session.pop("google_state", None):
        flash("Login Google kedaluwarsa. Klik Sambungkan Google lagi.", "b")
    else:
        try:
            hasil = gdrive.tukar_kode(gc, request.args.get("code", ""), url_for("google_kembali", _external=True))
            toko.tulis("google", {**gc, **hasil})
            flash(f"Google tersambung ✓ ({hasil['email'] or 'akun Google'}). Sekarang tempel link worksheet & folder Drive.", "ok")
        except gdrive.GagalGoogle as e:
            flash(str(e), "b")
    return redirect(url_for("koneksi") + "#google")


# ---------------------------------------------------------------- laporan (statistik Facebook & Instagram)
LAPORAN_HARI = 90
_lapor_kunci = threading.Lock()
_lapor_jalan = set()  # brand yang datanya sedang diambil


def _waktu_meta(teks):
    """'2026-12-23T04:10:00+0000' (UTC) -> waktu server '2026-12-23T11:10'."""
    return dt.datetime.strptime(teks, "%Y-%m-%dT%H:%M:%S%z").astimezone().strftime("%Y-%m-%dT%H:%M")


def _halaman_meta(jalur, fields, tok, waktu, batas):
    """Semua isi daftar Meta (maks. 4 halaman) sampai lebih tua dari batas."""
    hasil, setelah = [], None
    for _ in range(4):
        p = {"fields": fields, "limit": 50, "access_token": tok}
        if setelah:
            p["after"] = setelah
        j = meta("GET", jalur, params=p)
        isi = j.get("data") or []
        hasil += [x for x in isi if x.get(waktu) and _waktu_meta(x[waktu]) >= batas]
        pg = j.get("paging") or {}
        setelah = (pg.get("cursors") or {}).get("after")
        if not isi or not pg.get("next") or not setelah or _waktu_meta(isi[-1][waktu]) < batas:
            break
    return hasil


def _insight(oid, metrik, tok):
    """{metrik: angka}. Bila salah satu metrik ditolak, dicoba satu per satu. Izin/kunci bermasalah: GagalMeta."""
    def ambil(m):
        hasil = {}
        for x in meta("GET", f"{oid}/insights", params={"metric": m, "access_token": tok}).get("data") or []:
            nilai = (x.get("values") or [{}])[0].get("value")
            if nilai is None:
                nilai = (x.get("total_value") or {}).get("value")
            if isinstance(nilai, (int, float)):
                hasil[x["name"]] = int(nilai)
        return hasil
    try:
        return ambil(",".join(metrik))
    except GagalMeta as e:
        if e.kode in (4, 10, 17, 32, 190, 200, 613) or e.kode is None:
            raise
    hasil = {}
    for m in metrik:
        try:
            hasil.update(ambil(m))
        except GagalMeta as e:
            if e.kode in (4, 10, 17, 32, 190, 200, 613) or e.kode is None:
                raise
    return hasil


def _jml(x, kunci):
    s = (x.get(kunci) or {}).get("summary") or {}
    return s.get("total_count")


def _konten_ig(cfg, batas):
    isi = _halaman_meta(f"{cfg['ig_id']}/media", "id,caption,media_type,media_product_type,timestamp,permalink,"
                        "like_count,comments_count,media_url,thumbnail_url", cfg["page_token"], "timestamp", batas)
    return [{"id": x["id"], "dari": "ig", "waktu": _waktu_meta(x["timestamp"]), "teks": (x.get("caption") or "")[:200],
             "format": "Reel" if x.get("media_product_type") == "REELS" or x.get("media_type") == "VIDEO" else
             "Carousel" if x.get("media_type") == "CAROUSEL_ALBUM" else "Foto",
             "link": x.get("permalink"), "gambar": x.get("thumbnail_url") or x.get("media_url"),
             "suka": x.get("like_count"), "komentar": x.get("comments_count")} for x in isi]


def _konten_fb(cfg, batas):
    dasar = "id,message,created_time,permalink_url,full_picture,shares,attachments{media_type}"
    jalur, tok = f"{cfg['page_id']}/published_posts", cfg["page_token"]
    try:
        isi = _halaman_meta(jalur, dasar + ",reactions.limit(0).summary(true),comments.limit(0).summary(true)", tok,
                            "created_time", batas)
    except GagalMeta as e:
        if e.kode not in (10, 200):
            raise
        isi = _halaman_meta(jalur, dasar, tok, "created_time", batas)  # izin baca komentar belum ada
    hasil = []
    for x in isi:
        jenis = ((x.get("attachments") or {}).get("data") or [{}])[0].get("media_type")
        if not (x.get("message") or jenis):
            continue  # kabar otomatis Facebook (mis. ganti foto profil), bukan konten
        hasil.append({"id": x["id"], "dari": "fb", "waktu": _waktu_meta(x["created_time"]),
                      "teks": (x.get("message") or "")[:200],
                      "format": "Reel" if jenis == "video" or "/reel/" in (x.get("permalink_url") or "") else
                      "Carousel" if jenis == "album" else "Foto" if jenis == "photo" else "Lainnya",
                      "link": x.get("permalink_url"), "gambar": x.get("full_picture"),
                      "suka": _jml(x, "reactions"), "komentar": _jml(x, "comments"),
                      "bagikan": (x.get("shares") or {}).get("count", 0)})
    return hasil


def ambil_laporan():
    """Ambil statistik brand aktif dari Meta lalu simpan. Bagian yang gagal memakai data lama + pesan masalah."""
    cfg, lama = baca_cfg(), toko.baca("laporan") or {}
    if lama.get("page_id") != cfg.get("page_id"):
        lama = {}  # Page diganti: jangan campur angka dua akun
    tok, masalah = cfg["page_token"], []
    batas = (dt.datetime.now() - dt.timedelta(days=LAPORAN_HARI)).strftime("%Y-%m-%dT%H:%M")
    sebulan = (dt.datetime.now() - dt.timedelta(days=30)).strftime("%Y-%m-%dT%H:%M")
    dulu = {x["id"]: x for x in lama.get("isi", [])}
    semua, ikut = [], {}
    for dari, nama in (("fb", "Facebook"), ("ig", "Instagram")):
        if dari == "ig" and not cfg.get("ig_id"):
            continue
        try:
            j = meta("GET", cfg["page_id" if dari == "fb" else "ig_id"], params={
                "fields": "followers_count", "access_token": tok})
            if j.get("followers_count") is not None:
                ikut[dari] = j["followers_count"]
            isi = (_konten_fb if dari == "fb" else _konten_ig)(cfg, batas)
        except GagalMeta as e:
            masalah.append(f"{nama}: data belum bisa diambil. {e}")
            semua += [x for x in lama.get("isi", []) if x["dari"] == dari and x["waktu"] >= batas]
            continue
        metrik = ["reach", "views", "saved", "shares"] if dari == "ig" else ["post_total_media_view_unique", "post_media_view"]
        berhenti, ada = "", False
        for x in isi:
            sebelum = dulu.get(x["id"]) or {}
            for kolom in ("jangkauan", "dilihat", "simpan", "bagikan"):
                if x.get(kolom) is None:
                    x[kolom] = sebelum.get(kolom)
            if berhenti or (x["waktu"] < sebulan and x["jangkauan"] is not None):
                continue  # konten lama angkanya sudah tidak banyak berubah
            try:
                s = _insight(x["id"], metrik, tok)
            except GagalMeta as e:
                berhenti = str(e) if e.kode not in (10, 200) else "izin"
                continue
            ada = ada or bool(s)
            for kolom, m in (("jangkauan", metrik[0]), ("dilihat", metrik[1]), ("simpan", "saved"), ("bagikan", "shares")):
                if m in s:
                    x[kolom] = s[m]
        izin = "read_insights" if dari == "fb" else "instagram_manage_insights"
        if berhenti == "izin" or (dari == "fb" and isi and not ada and not berhenti
                                  and all(x["jangkauan"] is None for x in isi)):
            masalah.append(f"{nama}: angka jangkauan belum tersedia. Tambahkan izin {izin} di aplikasi Meta, lalu buat kunci "
                           "akses baru." + (" Facebook juga hanya memberi angka ini untuk Page dengan minimal 100 suka." if dari == "fb" else ""))
        elif berhenti:
            masalah.append(f"{nama}: sebagian angka jangkauan belum terambil. {berhenti}")
        semua += isi
    riwayat = {**lama.get("riwayat", {})}
    if ikut:
        riwayat[hari_ini()] = {**riwayat.get(hari_ini(), {}), **ikut}
    toko.tulis("laporan", {"waktu": sekarang(), "page_id": cfg.get("page_id"), "masalah": masalah,
                           "isi": sorted(semua, key=lambda x: x["waktu"], reverse=True),
                           "riwayat": dict(sorted(riwayat.items())[-400:])})


def perbarui_laporan(b):
    """Jalankan ambil_laporan untuk satu brand di thread ini; tidak pernah dua kali bersamaan untuk brand yang sama."""
    with _lapor_kunci:
        if b in _lapor_jalan:
            return
        _lapor_jalan.add(b)
    try:
        toko.pakai(b)
        if baca_cfg().get("page_token"):
            ambil_laporan()
    except Exception:
        log.exception("[%s] Laporan gagal diambil", b)
    finally:
        _lapor_jalan.discard(b)


def laporan_loop():
    """Tiap 12 jam per brand. Thread sendiri supaya tidak menahan Autopilot & pengiriman posting."""
    while True:
        time.sleep(300)
        batas = (dt.datetime.now() - dt.timedelta(hours=12)).strftime("%Y-%m-%dT%H:%M")
        for b in BRANDS:
            try:
                if not dijeda() and (toko.baca("laporan", b).get("waktu") or "") < batas:
                    perbarui_laporan(b)
            except Exception:
                log.exception("Laporan error (%s)", b)


def rekap(isi):
    """Jumlahkan per platform, per format, dan urutkan konten terbaik."""
    def jumlah(rows):
        h = {"jumlah": len(rows)}
        for k in ("jangkauan", "dilihat", "suka", "komentar", "bagikan", "simpan"):
            ada = [x[k] for x in rows if x.get(k) is not None]
            h[k] = sum(ada) if ada else None
        return h

    def tanggapan(x):
        return sum(x.get(k) or 0 for k in ("suka", "komentar", "bagikan", "simpan"))
    fmt = {}
    for x in isi:
        fmt.setdefault(x["format"], []).append(tanggapan(x))
    return {"total": jumlah(isi), "fb": jumlah([x for x in isi if x["dari"] == "fb"]),
            "ig": jumlah([x for x in isi if x["dari"] == "ig"]), "isi": isi,
            "format": sorted(({"nama": k, "jumlah": len(v), "total": sum(v), "rata": sum(v) / len(v)}
                              for k, v in fmt.items()), key=lambda f: -f["rata"]),
            "terbaik": sorted((x for x in isi if tanggapan(x)),
                              key=lambda x: (tanggapan(x), x.get("jangkauan") or 0), reverse=True)[:5]}


def _hari_laporan():
    h = request.args.get("hari", type=int)
    return h if h in (7, 30, 90) else 30


@app.route("/laporan")
def laporan():
    hari, lap = _hari_laporan(), toko.baca("laporan") or {}
    if lap.get("page_id") != baca_cfg().get("page_id"):
        lap = {}
    batas = (dt.datetime.now() - dt.timedelta(days=hari)).strftime("%Y-%m-%dT%H:%M")
    ikut = {}
    for k in ("fb", "ig"):
        r = [(t, v[k]) for t, v in lap.get("riwayat", {}).items() if k in v]
        awal = next((x for x in r if x[0] >= batas[:10]), None)
        beda = awal and awal[0] != r[-1][0]
        ikut[k] = {"kini": r[-1][1] if r else None, "naik": r[-1][1] - awal[1] if beda else None, "sejak": awal[0] if beda else ""}
    return render_template("laporan.html", lap=lap, hari=hari, ikut=ikut, jalan=toko.brand() in _lapor_jalan,
                           r=rekap([x for x in lap.get("isi", []) if x["waktu"] >= batas]), hal="laporan")


@app.post("/laporan/perbarui")
def laporan_perbarui():
    if not baca_cfg().get("page_token"):
        flash("Sambungkan dulu Facebook dan Instagram di menu Koneksi.", "b")
    else:
        threading.Thread(target=perbarui_laporan, args=(toko.brand(),), daemon=True).start()
        time.sleep(0.3)  # supaya halaman berikutnya sudah menampilkan "Sedang mengambil data"
    return redirect(url_for("laporan", hari=_hari_laporan()))


@app.route("/segera/<nama>")
def segera(nama):
    return render_template("segera.html", nama=nama, hal=nama)


TERPUTUS = ("⚠ Pengiriman terputus karena aplikasi dimulai ulang. Bisa jadi sudah tayang. Cek dulu Facebook & "
            "Instagram: bila sudah tayang klik Sudah tayang, bila belum klik Kirim ulang.")


if __name__ == "__main__":
    for _b in BRANDS:
        toko.siapkan_db(_b)
        with toko.Db(_b) as c:
            # Posting yang terputus di tengah pengiriman TIDAK dikirim ulang otomatis: bisa jadi sudah tayang
            # di Facebook/Instagram walau ID-nya belum tercatat (kirim ulang = posting dobel). Pengguna mengecek dulu.
            c.execute("update posting set status='terputus', hasil=? where status='mengirim'", (TERPUTUS,))
            c.execute("update video set status='gagal', pesan='Aplikasi ditutup saat merakit. Tekan Rakit video lagi.' "
                      "where status='merakit'")
    toko.pakai(BRANDS[0])
    threading.Thread(target=penjadwal, daemon=True).start()
    threading.Thread(target=autopilot_loop, daemon=True).start()
    threading.Thread(target=laporan_loop, daemon=True).start()
    if ONLINE:
        # server: hosting/nginx yang mengatur HTTPS di depannya. Di VPS dengan nginx: MEJA_HOST=127.0.0.1
        HOST = os.environ.get("MEJA_HOST", "0.0.0.0")
        print(f"Meja Inspirasi online untuk {', '.join(BRANDS)} di port {PORT} "
              f"(database: {'Postgres' if toko.PAKAI_PG else 'SQLite'}, "
              f"berkas: {'Supabase Storage' if toko.PAKAI_SB else 'disk'})", flush=True)
    else:
        HOST = "127.0.0.1"
        # beberapa Meja Inspirasi (mis. Sanubari & Porzia) bisa berjalan bersamaan di nomor port berbeda
        import socket
        for p in range(8000 if not _BR else 8001, 8020):
            with socket.socket() as s:
                if s.connect_ex(("127.0.0.1", p)) != 0:
                    PORT = p
                    break
        if "--tanpa-browser" not in sys.argv:
            threading.Timer(1.5, lambda: webbrowser.open(f"http://127.0.0.1:{PORT}")).start()
        app.config["SESSION_COOKIE_NAME"] = f"meja_{PORT}"
        print(f"\n  Meja Inspirasi {baca_brand().get('nama', '')} berjalan di http://127.0.0.1:{PORT}\n"
              "  JANGAN tutup jendela ini selama aplikasi dipakai.\n")
    log.info("Aplikasi dimulai di port %s (brand: %s, %s)", PORT, ", ".join(BRANDS), "online" if ONLINE else "laptop")
    try:
        from waitress import serve  # server produksi: stabil, banyak pengguna serentak, jalan di Windows
    except ImportError:
        print("  (waitress belum terpasang: memakai server cadangan Flask)\n")
        app.run(host=HOST, port=PORT, debug=False, threaded=True)
    else:
        # channel_timeout panjang: kirim ke Instagram & membuat suara AI bisa 1-4 menit
        # Online: header X-Forwarded-* dari nginx/hosting jangan dibuang (bawaan waitress), supaya ProxyFix
        # tahu IP asli pengunjung. Tanpa ini semua login tercatat dari 127.0.0.1 dan kunci 5x-salah
        # berlaku untuk semua orang sekaligus.
        serve(app, host=HOST, port=PORT, threads=8, channel_timeout=600, ident="MejaInspirasi",
              clear_untrusted_proxy_headers=not ONLINE)
