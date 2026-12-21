#!/usr/bin/env bash
# Perbarui Meja Inspirasi di VPS ke versi terbaru di GitHub (branch main). Jalankan sebagai root:
#   bash /opt/meja/vps/perbarui.sh
# Data, kata sandi, dan sertifikat tidak tersentuh. Aplikasi berhenti sebentar (± 10 detik) saat ganti versi.
set -euo pipefail
cd /opt/meja
git pull --ff-only
cd vps
docker compose up -d --build --remove-orphans
docker image prune -f >/dev/null
echo "Selesai. Versi: $(git -C /opt/meja log -1 --format='%h %s')"
