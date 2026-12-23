#!/usr/bin/env bash
# Perbarui Meja Inspirasi ke versi terbaru di GitHub (branch main). Jalankan:  sudo bash /opt/meja-inspirasi/kode/vps/perbarui.sh
# Data dan kata sandi tidak tersentuh. Aplikasi berhenti beberapa detik saat ganti versi.
# Sebelum dimulai ulang, aplikasi dijeda (tidak mengambil posting/Autopilot/rakit video baru) dan ditunggu sampai
# pekerjaan yang sedang berjalan selesai, supaya tidak ada posting yang terputus di tengah jalan (= posting dobel).
# Bila tetap ingin langsung dimulai ulang:  sudo PAKSA=1 bash .../perbarui.sh
set -euo pipefail
AKAR=/opt/meja-inspirasi
JEDA=$AKAR/data/.jeda
TUNGGU_MAKS=${TUNGGU_MAKS:-1200}  # detik

sudo -u ubuntu git -C $AKAR/kode pull --ff-only
sudo -u ubuntu $AKAR/venv/bin/pip install -q -r $AKAR/kode/meja-inspirasi/requirements.txt

sudo -u ubuntu touch "$JEDA"
trap 'rm -f "$JEDA"' EXIT
sleep 5  # posting yang baru saja diambil penjadwal sempat tercatat "mengirim"
sibuk() { curl -fsS "http://127.0.0.1:8100/sehat?sibuk=1" 2>/dev/null \
  | $AKAR/venv/bin/python -c 'import json,sys; print("; ".join(json.load(sys.stdin).get("sibuk", [])))'; }
mulai=$SECONDS
while [ "${PAKSA:-0}" != 1 ]; do
  kerja=$(sibuk || true)
  [ -z "$kerja" ] && break
  if (( SECONDS - mulai >= TUNGGU_MAKS )); then
    echo "Dibatalkan: aplikasi masih sibuk ($kerja). Versi baru sudah diunduh tapi belum dipakai." >&2
    echo "Coba lagi nanti, atau paksa:  sudo PAKSA=1 bash $0" >&2
    exit 1
  fi
  echo "Menunggu pekerjaan selesai: $kerja"
  sleep 10
done

systemctl restart meja-inspirasi
for i in $(seq 1 30); do
  curl -fsS -o /dev/null http://127.0.0.1:8100/sehat 2>/dev/null && { echo "Selesai. Versi: $(git -C $AKAR/kode log -1 --format='%h %s')"; exit 0; }
  sleep 1
done
echo "Aplikasi belum menyala. Lihat: journalctl -u meja-inspirasi -n 50" >&2; exit 1
