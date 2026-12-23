"""Tempat menyimpan data Meja Inspirasi, untuk brand yang sedang aktif.

Laptop (bawaan): database SQLite dan berkas di folder data, seperti sejak awal.
Online:
- DATABASE_URL diisi -> database di Postgres (mis. Supabase). Setiap brand punya skema sendiri: meja_<brand>.
- SUPABASE_URL + SUPABASE_SERVICE_KEY diisi -> berkas (foto, suara, musik, video) di Supabase Storage.
  Folder lokal hanya jadi salinan sementara (cache), karena disk server gratis terhapus setiap mulai ulang.

Brand aktif disimpan per permintaan/thread lewat pakai(brand).
"""
import contextvars
import json
import mimetypes
import os
import re
import sqlite3
import threading
import uuid

import requests

DB_URL = os.environ.get("DATABASE_URL", "").strip()
SB_URL = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
SB_KEY = os.environ.get("SUPABASE_SERVICE_KEY", "").strip()
SB_BUCKET = os.environ.get("SUPABASE_BUCKET", "meja").strip()
PAKAI_PG = bool(DB_URL)
PAKAI_SB = bool(SB_URL and SB_KEY)

_brand = contextvars.ContextVar("brand", default="")
_akar = None  # fungsi brand -> folder data lokal; diatur app lewat mulai()


class GagalSimpan(Exception):
    pass


def mulai(akar):
    """akar: fungsi(brand) -> folder data lokal brand itu."""
    global _akar
    _akar = akar
    if PAKAI_PG and ":6543" in DB_URL:
        raise GagalSimpan("DATABASE_URL memakai Transaction pooler (port 6543). Pakai Session pooler (port 5432).")
    if PAKAI_SB:
        _siapkan_bucket()


def pakai(brand):
    if not re.fullmatch(r"[a-z0-9_]{1,30}", brand or ""):
        raise ValueError(f"Nama brand tidak sah: {brand!r}")
    _brand.set(brand)


def lepas():
    """Kosongkan brand aktif. Wajib di awal setiap permintaan: thread server dipakai ulang antar-permintaan."""
    _brand.set("")


def brand():
    return _brand.get()


def folder(jenis, b=None):
    d = os.path.join(_akar(b or brand()), jenis)
    os.makedirs(d, exist_ok=True)
    return d


# ---------------------------------------------------------------- database
class Baris(dict):
    """Satu baris hasil: bisa dibaca dengan nama kolom (r["id"]) maupun nomor (r[0])."""

    def __init__(self, kolom, nilai):
        super().__init__(zip(kolom, nilai))
        self._nilai = tuple(nilai)

    def __getitem__(self, k):
        return self._nilai[k] if isinstance(k, int) else super().__getitem__(k)


class _Kursor:
    def __init__(self, cur, lastrowid=None):
        self._c = cur
        self.lastrowid = lastrowid
        self.rowcount = cur.rowcount

    def _kolom(self):
        return [d[0] for d in self._c.description] if self._c.description else []

    def fetchone(self):
        r = self._c.fetchone()
        return Baris(self._kolom(), r) if r is not None else None

    def fetchall(self):
        k = self._kolom()
        return [Baris(k, r) for r in self._c.fetchall()]

    def __iter__(self):
        return iter(self.fetchall())


_kolam = None
_kolam_kunci = threading.Lock()


def _ambil_kolam():
    global _kolam
    with _kolam_kunci:
        if _kolam is None:
            from psycopg_pool import ConnectionPool
            _kolam = ConnectionPool(DB_URL, min_size=1, max_size=5, open=True, timeout=30,
                                    kwargs={"autocommit": True, "prepare_threshold": None},
                                    check=ConnectionPool.check_connection)
        return _kolam


def skema(b):
    return f"meja_{b}"


class Db:
    """Koneksi database untuk satu brand. SQL ditulis gaya SQLite (tanda tanya); otomatis disesuaikan untuk Postgres."""

    def __init__(self, b=None):
        self.b = b or brand()
        if PAKAI_PG:
            self.k = _ambil_kolam().getconn()
            self.k.execute(f'set search_path to "{skema(self.b)}"')
        else:
            self.k = sqlite3.connect(os.path.join(_akar(self.b), "meja.db"), timeout=30)

    def execute(self, sql, p=()):
        if not PAKAI_PG:
            cur = self.k.execute(sql, p)
            return _Kursor(cur, cur.lastrowid)
        sql = sql.replace("?", "%s")
        sisip = sql.lstrip().lower().startswith("insert") and " on conflict " not in sql.lower()
        cur = self.k.execute(sql + (" returning id" if sisip else ""), p)
        return _Kursor(cur, cur.fetchone()[0] if sisip else None)

    def commit(self):
        if not PAKAI_PG:  # Postgres: autocommit
            self.k.commit()

    def close(self):
        if self.k is None:
            return
        if PAKAI_PG:
            _ambil_kolam().putconn(self.k)
        else:
            self.k.close()
        self.k = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.commit()
        self.close()


def siapkan_db(b):
    """Buat tabel (dan skema Postgres) brand ini bila belum ada."""
    idk = "bigserial primary key" if PAKAI_PG else "integer primary key"
    nyata = "double precision" if PAKAI_PG else "real"
    perintah = [
        f"create table if not exists foto(id {idk}, file text, judul text, dibuat text)",
        f"""create table if not exists posting(id {idk}, foto_id integer, cap_fb text, cap_ig text,
          ke_fb integer, ke_ig integer, jadwal text, status text, hasil text, fb_id text, ig_id text, dibuat text)""",
        f"create table if not exists riset(id {idk}, tanggal text, arahan text, teks text, biaya {nyata}, dibuat text)",
        f"""create table if not exists usulan(id {idk}, riset_id integer, tanggal text, data text,
          status text, catatan text, biaya {nyata}, dibuat text)""",
        f"""create table if not exists video(id {idk}, usulan_id integer, naskah text, foto text, vo text,
          musik text, status text, progres {nyata}, pesan text, file text, biaya {nyata}, dibuat text)""",
        f"""create table if not exists kalender(id {idk}, nomor text, jadwal text, format text, topik text,
          target text, bahan text, prompt text, caption text, komentar text, status text, folder text,
          nama_file text, catatan text, posting_id integer, dibuat text)""",
    ]
    tambahan = ["alter table posting add column alt text",  # kolom baru untuk database lama
                "alter table posting add column foto_ids text",  # carousel: daftar ID foto (JSON)
                "alter table posting add column komentar text",  # komentar pertama setelah posting tayang
                "alter table posting add column tayang text",  # waktu terakhir dikirim, untuk hapus otomatis
                "alter table kalender add column video_id integer",  # Reel yang dibuat dari baris kalender
                "alter table kalender add column render text",
                "alter table kalender add column render_tugas text",
                "alter table posting add column video_id integer",
                "alter table kalender add column tahan integer",  # 1 = jangan diproses/ditayangkan Autopilot
                "alter table kalender add column auto_pesan text",  # langkah/masalah Autopilot terakhir
                "alter table kalender add column auto_waktu text",
                "alter table riset add column sumber text",  # tren + berita sumbernya (JSON)
                "alter table kalender add column sumber text",  # 'sheet' = dari worksheet Google Sheets
                "alter table kalender add column drive_link text",  # hasil tersimpan di Google Drive
                "alter table kalender add column drive_coba text"]  # waktu gagal simpan ke Drive (dicoba ulang)  # posting Reel: ID video (MP4) yang dikirim  # gambar GetRun yang sedang dibuat (JSON)  # ID foto galeri hasil Render AI (JSON)
    if PAKAI_PG:
        k = _ambil_kolam().getconn()
        try:
            k.execute(f'create schema if not exists "{skema(b)}"')
            k.execute(f'set search_path to "{skema(b)}"')
            for s in perintah + ["create table if not exists pengaturan(kunci text primary key, isi text)"]:
                k.execute(s)
            for s in tambahan:
                k.execute(s.replace("add column", "add column if not exists"))
        finally:
            _ambil_kolam().putconn(k)
    else:
        c = sqlite3.connect(os.path.join(_akar(b), "meja.db"), timeout=30)
        c.execute("pragma journal_mode=wal")  # baca & tulis bisa bersamaan (halaman, penjadwal, perakit video)
        for s in perintah:
            c.execute(s)
        for s in tambahan:
            try:
                c.execute(s)
            except sqlite3.OperationalError:  # kolom sudah ada
                pass
        c.commit()
        c.close()


def rahasia_bersama(berkas_lokal):
    """Kunci rahasia sesi login, sama untuk semua brand dan tetap sama setelah server mulai ulang."""
    import secrets
    if PAKAI_PG:
        k = _ambil_kolam().getconn()
        try:
            k.execute("create table if not exists public.meja_rahasia(kunci text primary key, isi text)")
            k.execute("insert into public.meja_rahasia values ('sesi', %s) on conflict do nothing",
                      (secrets.token_hex(32),))
            return k.execute("select isi from public.meja_rahasia where kunci='sesi'").fetchone()[0]
        finally:
            _ambil_kolam().putconn(k)
    if not os.path.exists(berkas_lokal):
        with open(berkas_lokal, "w") as f:
            f.write(secrets.token_hex(32))
    with open(berkas_lokal) as f:
        return f.read().strip()


# ---------------------------------------------------------------- pengaturan (koneksi, ai, brand)
def baca(nama, b=None):
    b = b or brand()
    try:
        if PAKAI_PG:
            with Db(b) as d:
                r = d.execute("select isi from pengaturan where kunci=?", (nama,)).fetchone()
            return json.loads(r[0]) if r else {}
        with open(os.path.join(_akar(b), nama + ".json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def tulis(nama, isi, b=None):
    b = b or brand()
    teks = json.dumps(isi, indent=1, ensure_ascii=False)
    if PAKAI_PG:
        with Db(b) as d:
            d.execute("insert into pengaturan(kunci, isi) values(?, ?) on conflict (kunci) do update set isi=excluded.isi",
                      (nama, teks))
        return
    with open(os.path.join(_akar(b), nama + ".json"), "w", encoding="utf-8") as f:
        f.write(teks)


# ---------------------------------------------------------------- berkas
def _nama_aman(nama):
    return bool(nama) and nama == os.path.basename(nama) and not nama.startswith(".") and "\\" not in nama


def _kepala():
    return {"apikey": SB_KEY, "Authorization": f"Bearer {SB_KEY}"}


def _kunci_sb(jenis, nama, b):
    return f"{b}/{jenis}/{nama}"


def _siapkan_bucket():
    try:
        r = requests.post(f"{SB_URL}/storage/v1/bucket", headers=_kepala(),
                          json={"id": SB_BUCKET, "name": SB_BUCKET, "public": False}, timeout=30)
    except requests.RequestException as e:
        raise GagalSimpan(f"Tidak bisa menghubungi Supabase Storage: {e.__class__.__name__}")
    if r.status_code >= 300 and "exist" not in r.text.lower():
        raise GagalSimpan(f"Gagal menyiapkan bucket Supabase '{SB_BUCKET}' ({r.status_code}): {r.text[:200]}")


def simpan(jenis, nama, b=None):
    """Berkas yang sudah ditulis di folder(jenis) dikirim ke penyimpanan online (bila dipakai)."""
    b = b or brand()
    if not PAKAI_SB:
        return
    path = os.path.join(folder(jenis, b), nama)
    try:
        with open(path, "rb") as f:
            r = requests.post(f"{SB_URL}/storage/v1/object/{SB_BUCKET}/{_kunci_sb(jenis, nama, b)}",
                              headers={**_kepala(), "x-upsert": "true",
                                       "Content-Type": mimetypes.guess_type(nama)[0] or "application/octet-stream"},
                              data=f, timeout=600)
    except requests.RequestException as e:
        raise GagalSimpan(f"Gagal mengunggah ke penyimpanan online ({e.__class__.__name__}). Coba lagi.")
    if r.status_code >= 300:
        besar = "Payload too large" in r.text or r.status_code == 413
        raise GagalSimpan("Berkas terlalu besar untuk penyimpanan gratis (maks 50 MB)." if besar else
                          f"Gagal menyimpan berkas online ({r.status_code}): {r.text[:200]}")


def jalur(jenis, nama, b=None):
    """Alamat berkas di disk lokal; diunduh dulu dari penyimpanan online bila belum ada. None bila nama tidak sah.
    Berkas yang tidak ada di mana pun: alamatnya tetap dikembalikan, tetapi os.path.exists() bernilai False."""
    b = b or brand()
    if not _nama_aman(nama):
        return None
    path = os.path.join(folder(jenis, b), nama)
    if os.path.exists(path) or not PAKAI_SB:
        return path
    try:
        r = requests.get(f"{SB_URL}/storage/v1/object/{SB_BUCKET}/{_kunci_sb(jenis, nama, b)}",
                         headers=_kepala(), stream=True, timeout=300)
        if r.status_code == 200:
            sementara = f"{path}.{uuid.uuid4().hex[:6]}.part"
            with open(sementara, "wb") as f:
                for potong in r.iter_content(1 << 16):
                    f.write(potong)
            os.replace(sementara, path)
    except (requests.RequestException, OSError):
        pass
    return path


def hapus(jenis, nama, b=None):
    b = b or brand()
    if not _nama_aman(nama):
        return
    try:
        os.remove(os.path.join(folder(jenis, b), nama))
    except OSError:
        pass
    if PAKAI_SB:
        try:
            requests.delete(f"{SB_URL}/storage/v1/object/{SB_BUCKET}", headers=_kepala(),
                            json={"prefixes": [_kunci_sb(jenis, nama, b)]}, timeout=60)
        except requests.RequestException:
            pass


def daftar(jenis, b=None):
    """Nama-nama berkas jenis ini, urut abjad."""
    b = b or brand()
    if not PAKAI_SB:
        return sorted(n for n in os.listdir(folder(jenis, b)) if _nama_aman(n) and not n.endswith(".part"))
    try:
        r = requests.post(f"{SB_URL}/storage/v1/object/list/{SB_BUCKET}", headers=_kepala(), timeout=30,
                          json={"prefix": f"{b}/{jenis}", "limit": 1000, "offset": 0,
                                "sortBy": {"column": "name", "order": "asc"}})
        r.raise_for_status()
        return sorted(x["name"] for x in r.json() if x.get("id") and _nama_aman(x.get("name", "")))
    except (requests.RequestException, ValueError):
        return []
