"""Berita terbaru dari Google News (gratis, tanpa kunci) untuk bahan riset tren.

Yang dikirim ke Google hanya kata topiknya, tanpa nama brand atau data lain."""
import datetime as dt
import re
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from email.utils import parsedate_to_datetime

import requests

ALAMAT = "https://news.google.com/rss/search"
HARI = 30          # hanya berita sebulan terakhir
MAKS_TOPIK = 10
PER_TOPIK = 8
MAKS = 60          # batas judul yang dibaca AI


def pecah_topik(teks):
    """Topik dipisah koma, titik koma, atau baris baru. Mengembalikan daftar tanpa dobel."""
    hasil = []
    for t in re.split(r"[,;\n]+", teks or ""):
        t = " ".join(t.split())[:80]
        if t and t.lower() not in (x.lower() for x in hasil):
            hasil.append(t)
    return hasil


def _ambil(topik):
    """Berita satu topik, urutan paling cocok menurut Google. None bila dua kali gagal menghubungi Google."""
    akar = None
    for coba in range(2):
        try:
            r = requests.get(ALAMAT, params={"q": f"{topik} when:{HARI}d", "hl": "id", "gl": "ID", "ceid": "ID:id"}, timeout=15)
            if r.status_code == 200:
                akar = ET.fromstring(r.content)
                break
        except (requests.RequestException, ET.ParseError):
            pass
        if coba == 0:
            time.sleep(1.5)
    if akar is None:
        return None
    batas, hasil = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=HARI + 1), []
    for i in akar.iter("item"):
        judul, media = " ".join((i.findtext("title") or "").split()), " ".join((i.findtext("source") or "").split())
        url = (i.findtext("link") or "").strip()
        try:
            waktu = parsedate_to_datetime(i.findtext("pubDate") or "")
            if waktu.tzinfo is None:
                waktu = waktu.replace(tzinfo=dt.timezone.utc)
        except (TypeError, ValueError):
            continue  # tanpa tanggal: tidak bisa dipastikan baru
        if media and judul.endswith(f" - {media}"):
            judul = judul[:-len(media) - 3].strip()
        if judul and waktu >= batas and url.startswith("https://news.google.com/"):
            hasil.append({"judul": judul[:200], "media": media[:60], "url": url, "topik": topik,
                          "tanggal": waktu.astimezone(dt.timezone(dt.timedelta(hours=7))).strftime("%Y-%m-%d")})
    return hasil


def kumpulkan(topik):
    """Kumpulkan berita semua topik. Mengembalikan (daftar berita, jumlah topik yang gagal diambil)."""
    topik = topik[:MAKS_TOPIK]
    if not topik:
        return [], 0
    with ThreadPoolExecutor(4) as p:
        per = list(p.map(_ambil, topik))
    hasil, ada = [], set()
    for n in range(PER_TOPIK):  # bergiliran antar topik supaya satu topik ramai tidak menghabiskan jatah
        for daftar in per:
            if daftar and n < len(daftar):
                kunci = re.sub(r"\W+", "", daftar[n]["judul"].lower())
                if kunci not in ada and len(hasil) < MAKS:
                    ada.add(kunci)
                    hasil.append(daftar[n])
    return hasil, sum(x is None for x in per)
