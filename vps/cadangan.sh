#!/usr/bin/env bash
# Cadangan harian Meja Inspirasi (dijalankan cron sebagai root, lihat /etc/cron.d/meja-inspirasi).
# Isi: salinan aman database semua brand + foto/suara/musik/video + .env. Disimpan 14 hari.
set -euo pipefail
AKAR=/opt/meja-inspirasi
TUJUAN=$AKAR/cadangan
mkdir -p "$TUJUAN"
sudo -u ubuntu env MEJA_DATA=$AKAR/data $AKAR/venv/bin/python $AKAR/kode/meja-inspirasi/cadangan.py >/dev/null
tar -czf "$TUJUAN/meja_$(date +%F).tar.gz" --exclude=sementara -C $AKAR data .env
chmod 600 "$TUJUAN/meja_$(date +%F).tar.gz"
find "$TUJUAN" -name 'meja_*.tar.gz' -mtime +13 -delete
