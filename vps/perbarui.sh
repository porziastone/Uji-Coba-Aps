#!/usr/bin/env bash
# Perbarui Meja Inspirasi ke versi terbaru di GitHub (branch main). Jalankan:  sudo bash /opt/meja-inspirasi/kode/vps/perbarui.sh
# Data dan kata sandi tidak tersentuh. Aplikasi berhenti beberapa detik saat ganti versi.
set -euo pipefail
AKAR=/opt/meja-inspirasi
sudo -u ubuntu git -C $AKAR/kode pull --ff-only
sudo -u ubuntu $AKAR/venv/bin/pip install -q -r $AKAR/kode/meja-inspirasi/requirements.txt
systemctl restart meja-inspirasi
for i in $(seq 1 30); do
  curl -fsS -o /dev/null http://127.0.0.1:8100/sehat 2>/dev/null && { echo "Selesai. Versi: $(git -C $AKAR/kode log -1 --format='%h %s')"; exit 0; }
  sleep 1
done
echo "Aplikasi belum menyala. Lihat: journalctl -u meja-inspirasi -n 50" >&2; exit 1
