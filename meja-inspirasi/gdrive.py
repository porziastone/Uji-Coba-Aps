"""Sambungan Google (akun Gmail biasa) untuk Meja Inspirasi: login OAuth, Google Drive, ekspor Google Sheets.

Kunci yang disimpan per brand (toko "google"): client_id, client_secret, refresh_token, email,
sheet_url, folder_url. Kunci akses (access token) hanya disimpan di memori dan diperbarui otomatis.
"""
import json
import os
import re
import threading
import time
from urllib.parse import urlencode

import requests

AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN = "https://oauth2.googleapis.com/token"
DRIVE = "https://www.googleapis.com/drive/v3"
UPLOAD = "https://www.googleapis.com/upload/drive/v3"
# drive: membaca foto/video yang Anda taruh di folder Drive, menyimpan hasil, dan mengekspor worksheet
LINGKUP = "openid email https://www.googleapis.com/auth/drive"
FOLDER = "application/vnd.google-apps.folder"
GAMBAR = (".jpg", ".jpeg", ".png", ".webp")
VIDEO = (".mp4", ".mov", ".m4v")


class GagalGoogle(Exception):
    pass


_token = {}  # (client_id, refresh_token) -> (access_token, kedaluwarsa)
_kunci = threading.Lock()


def tersambung(cfg):
    return bool(cfg and cfg.get("refresh_token") and cfg.get("client_id") and cfg.get("client_secret"))


def alamat_login(cfg, redirect, state):
    return AUTH + "?" + urlencode({
        "client_id": cfg["client_id"], "redirect_uri": redirect, "response_type": "code", "scope": LINGKUP,
        "access_type": "offline", "prompt": "consent", "include_granted_scopes": "true", "state": state})


def _pesan(r):
    try:
        j = r.json()
    except ValueError:
        return f"{r.status_code} {' '.join(r.text.split())[:150]}"
    e = j.get("error")
    if isinstance(e, dict):
        return f"{r.status_code} {e.get('message') or e.get('status')}"
    return f"{r.status_code} {j.get('error_description') or e}"


def tukar_kode(cfg, kode, redirect):
    """Kode dari halaman login Google -> {refresh_token, email}."""
    try:
        r = requests.post(TOKEN, data={"code": kode, "client_id": cfg["client_id"], "client_secret": cfg["client_secret"],
                                       "redirect_uri": redirect, "grant_type": "authorization_code"}, timeout=30)
    except requests.RequestException:
        raise GagalGoogle("Tidak bisa menghubungi Google. Coba lagi.")
    if r.status_code >= 400:
        raise GagalGoogle(f"Google menolak login ({_pesan(r)}). Periksa Client ID/Secret dan alamat pengalihan.")
    j = r.json()
    if not j.get("refresh_token"):
        raise GagalGoogle("Google tidak memberi kunci jangka panjang. Hapus akses aplikasi di myaccount.google.com → "
                          "Keamanan → Aplikasi pihak ketiga, lalu sambungkan lagi.")
    if "auth/drive" not in (j.get("scope") or ""):
        raise GagalGoogle("Izin Google Drive tidak dicentang saat login. Sambungkan lagi dan centang izin Drive.")
    email = ""
    try:
        email = requests.get("https://openidconnect.googleapis.com/v1/userinfo",
                             headers={"Authorization": f"Bearer {j['access_token']}"}, timeout=30).json().get("email", "")
    except (requests.RequestException, ValueError):
        pass
    _token[(cfg["client_id"], j["refresh_token"])] = (j["access_token"], time.time() + int(j.get("expires_in", 3600)) - 120)
    return {"refresh_token": j["refresh_token"], "email": email}


def _akses(cfg):
    if not tersambung(cfg):
        raise GagalGoogle("Google belum tersambung. Buka menu Koneksi → Google Drive & Sheets.")
    kunci = (cfg["client_id"], cfg["refresh_token"])
    with _kunci:
        tok, habis = _token.get(kunci, ("", 0))
        if tok and time.time() < habis:
            return tok
        try:
            r = requests.post(TOKEN, data={"client_id": cfg["client_id"], "client_secret": cfg["client_secret"],
                                           "refresh_token": cfg["refresh_token"], "grant_type": "refresh_token"}, timeout=30)
        except requests.RequestException:
            raise GagalGoogle("Tidak bisa menghubungi Google. Akan dicoba lagi.")
        if r.status_code >= 400:
            raise GagalGoogle(f"Sambungan Google terputus ({_pesan(r)}). Buka Koneksi lalu Sambungkan Google lagi.")
        j = r.json()
        _token[kunci] = (j["access_token"], time.time() + int(j.get("expires_in", 3600)) - 120)
        return j["access_token"]


def _minta(cfg, metode, url, **kw):
    kepala = {"Authorization": f"Bearer {_akses(cfg)}", **kw.pop("headers", {})}
    try:
        r = requests.request(metode, url, headers=kepala, timeout=kw.pop("timeout", 120), **kw)
    except requests.RequestException as e:
        raise GagalGoogle(f"Tidak bisa menghubungi Google Drive ({e.__class__.__name__}).")
    if r.status_code == 404:
        raise GagalGoogle("File/folder Google tidak ditemukan atau belum dibagikan ke akun yang disambungkan.")
    if r.status_code >= 400:
        raise GagalGoogle(f"Google Drive menolak ({_pesan(r)}).")
    return r


def id_dari_link(link):
    """ID file/folder dari link Google Drive/Sheets (atau ID langsung)."""
    link = (link or "").strip()
    m = re.search(r"/(?:folders|d)/([\w-]{10,})", link) or re.search(r"[?&]id=([\w-]{10,})", link)
    if m:
        return m.group(1)
    return link if re.fullmatch(r"[\w-]{10,}", link) else ""


def gid_dari_link(link):
    m = re.search(r"[#?&]gid=(\d+)", link or "")
    return m.group(1) if m else ""


def _q(teks):
    return teks.replace("\\", "\\\\").replace("'", "\\'")


def info(cfg, fid):
    return _minta(cfg, "GET", f"{DRIVE}/files/{fid}", params={
        "fields": "id,name,mimeType,webViewLink", "supportsAllDrives": "true"}).json()


def daftar(cfg, folder_id):
    """Isi satu folder: [{id, name, mimeType, size}] (tanpa yang di tempat sampah)."""
    hasil, halaman = [], None
    while True:
        p = {"q": f"'{_q(folder_id)}' in parents and trashed=false", "pageSize": 1000,
             "fields": "nextPageToken,files(id,name,mimeType,size,md5Checksum,webViewLink)",
             "supportsAllDrives": "true", "includeItemsFromAllDrives": "true"}
        if halaman:
            p["pageToken"] = halaman
        j = _minta(cfg, "GET", f"{DRIVE}/files", params=p).json()
        hasil += j.get("files", [])
        halaman = j.get("nextPageToken")
        if not halaman:
            return hasil


def subfolder(cfg, induk, nama, buat=True):
    """ID subfolder bernama `nama` di folder induk (dibuat bila belum ada dan buat=True)."""
    nama = (nama or "").strip()
    if not nama:
        return induk
    for f in daftar(cfg, induk):
        if f["mimeType"] == FOLDER and f["name"].strip().lower() == nama.lower():
            return f["id"]
    if not buat:
        return None
    return _minta(cfg, "POST", f"{DRIVE}/files", params={"supportsAllDrives": "true", "fields": "id"},
                  json={"name": nama, "mimeType": FOLDER, "parents": [induk]}).json()["id"]


def cari_bahan(cfg, induk, nama_sub, nomor):
    """File asli untuk satu konten: di subfolder (kolom Folder Drive) atau folder induk, nama berawalan nomor
    konten (mis. '31 - 21 Jan - Stok Slab.jpg', '31 - ... (2).jpg'). Mengembalikan (gambar[], video[]) urut nama."""
    try:
        no = int(re.sub(r"\D", "", str(nomor or "")) or -1)
    except ValueError:
        return [], []
    if no < 0:
        return [], []
    tempat = [x for x in (subfolder(cfg, induk, nama_sub, buat=False) if nama_sub else None, induk) if x]
    for t in dict.fromkeys(tempat):
        gbr, vid = [], []
        for f in daftar(cfg, t):
            m = re.match(r"^\s*0*(\d+)\s*[-_. ]", f["name"])
            if not m or int(m.group(1)) != no:
                continue
            ext = os.path.splitext(f["name"])[1].lower()
            if ext in GAMBAR or f["mimeType"].startswith("image/"):
                gbr.append(f)
            elif ext in VIDEO or f["mimeType"].startswith("video/"):
                vid.append(f)
        if gbr or vid:
            urut = lambda x: os.path.splitext(x["name"])[0].lower()  # noqa: E731  'Slab' sebelum 'Slab (2)'
            return sorted(gbr, key=urut), sorted(vid, key=urut)
    return [], []


def unduh(cfg, fid, tujuan):
    r = _minta(cfg, "GET", f"{DRIVE}/files/{fid}", params={"alt": "media", "supportsAllDrives": "true"},
               stream=True, timeout=600)
    with open(tujuan, "wb") as fh:
        for potong in r.iter_content(1 << 20):
            fh.write(potong)
    return tujuan


def unggah(cfg, path, nama, folder_id, mime=None):
    """Unggah file ke folder Drive (file bernama sama diganti versi baru). Mengembalikan link lihatnya."""
    mime = mime or ("video/mp4" if path.lower().endswith(".mp4") else "image/jpeg")
    lama = next((f for f in daftar(cfg, folder_id) if f["name"] == nama and f["mimeType"] != FOLDER), None)
    meta = {} if lama else {"name": nama, "parents": [folder_id]}
    url = f"{UPLOAD}/files/{lama['id']}" if lama else f"{UPLOAD}/files"
    awal = _minta(cfg, "PATCH" if lama else "POST", url,
                  params={"uploadType": "resumable", "supportsAllDrives": "true", "fields": "id,webViewLink"},
                  headers={"X-Upload-Content-Type": mime, "Content-Type": "application/json; charset=UTF-8"},
                  data=json.dumps(meta))
    lokasi = awal.headers.get("Location")
    if not lokasi:
        raise GagalGoogle("Google Drive tidak memberi alamat unggah.")
    with open(path, "rb") as fh:
        try:
            r = requests.put(lokasi, data=fh, headers={"Content-Type": mime}, timeout=900)
        except requests.RequestException as e:
            raise GagalGoogle(f"Unggah ke Google Drive terputus ({e.__class__.__name__}).")
    if r.status_code >= 400:
        raise GagalGoogle(f"Unggah ke Google Drive gagal ({_pesan(r)}).")
    j = r.json()
    return j.get("webViewLink") or f"https://drive.google.com/file/d/{j.get('id')}/view"


def ekspor_sheet(cfg, link):
    """Isi worksheet sebagai CSV (bytes). Memakai tab dari link (#gid=…) bila ada; selain itu tab pertama."""
    sid = id_dari_link(link)
    if not sid:
        raise GagalGoogle("Link Google Sheets tidak dikenali. Salin link dari kolom alamat browser.")
    gid = gid_dari_link(link)
    if gid:
        r = _minta(cfg, "GET", f"https://docs.google.com/spreadsheets/d/{sid}/export",
                   params={"format": "csv", "gid": gid}, timeout=120)
        if r.content[:15].lower().startswith((b"<!doctype", b"<html")):
            raise GagalGoogle("Worksheet tidak bisa dibaca. Pastikan dibuat/dibagikan ke akun Google yang disambungkan.")
        return r.content
    return _minta(cfg, "GET", f"{DRIVE}/files/{sid}/export", params={"mimeType": "text/csv"}, timeout=120).content
