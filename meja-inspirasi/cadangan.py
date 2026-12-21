"""Salinan aman database semua brand, boleh dijalankan saat aplikasi sedang dipakai.

Hasil: <folder data>/cadangan-db/<brand>.db (memakai fitur backup SQLite, jadi tidak setengah tertulis).
Dipakai cadangan harian di VPS (lihat vps/pasang.sh). Untuk database Postgres (Supabase) tidak diperlukan.
"""
import os
import sqlite3
import sys

DATA = os.environ.get("MEJA_DATA") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
tujuan = os.path.join(DATA, "cadangan-db")
os.makedirs(tujuan, exist_ok=True)
n = 0
for akar, _, berkas in os.walk(DATA):
    if "meja.db" in berkas and not akar.startswith(tujuan):
        nama = os.path.relpath(akar, DATA).replace(os.sep, "_")
        nama = "utama" if nama == "." else nama
        asal = sqlite3.connect(os.path.join(akar, "meja.db"), timeout=60)
        hasil = sqlite3.connect(os.path.join(tujuan, f"{nama}.db"))
        with hasil:
            asal.backup(hasil)
        asal.close()
        hasil.close()
        n += 1
print(f"{n} database disalin ke {tujuan}")
sys.exit(0 if n else 1)
