#!/usr/bin/env bash
# Pasang Meja Inspirasi di VPS yang sudah memakai nginx + certbot (tanpa Docker).
#   sudo DOMAIN=meja.jcdigital.co.id bash pasang.sh
#
# Susunan di server:
#   /opt/meja-inspirasi/kode   salinan repo GitHub
#   /opt/meja-inspirasi/venv   Python khusus aplikasi ini
#   /opt/meja-inspirasi/data   database, foto, video per brand
#   /opt/meja-inspirasi/.env   kata sandi & pengaturan (chmod 600)
#   /opt/meja-inspirasi/cadangan  cadangan harian (14 hari)
#   + layanan systemd meja-inspirasi (127.0.0.1:8100), situs nginx DOMAIN, cron /etc/cron.d/meja-inspirasi
# Tidak mengubah folder, situs, atau paket milik aplikasi lain: hanya membuat berkas baru di atas.
#
# Pilihan: MEJA_BRANDS (default sanubari,porzia), MEJA_PASSWORD_<BRAND> (bila kosong dibuat acak).
# Aman dijalankan berulang: .env, data, dan sertifikat yang sudah ada tidak ditimpa.
set -euo pipefail

REPO=https://github.com/porziastone/Uji-Coba-Aps.git
AKAR=/opt/meja-inspirasi
PENGGUNA=ubuntu
PORT_APP=8100
BRANDS=${MEJA_BRANDS:-sanubari,porzia}
DOMAIN=${DOMAIN:?isi DOMAIN, mis. DOMAIN=meja.jcdigital.co.id}

langkah() { printf '\n\033[1;36m==> %s\033[0m\n' "$*"; }
gagal() { printf '\n\033[1;31mGAGAL: %s\033[0m\n' "$*" >&2; exit 1; }
[ "$(id -u)" = 0 ] || gagal "jalankan dengan sudo."

langkah "Memeriksa prasyarat"
command -v nginx >/dev/null || gagal "nginx tidak ada."
command -v certbot >/dev/null || gagal "certbot tidak ada."
if ss -ltnH "sport = :$PORT_APP" | grep -q . && ! systemctl is-active -q meja-inspirasi; then
  gagal "port $PORT_APP sudah dipakai program lain."
fi
IP_SERVER=$(curl -4 -fsS --max-time 10 https://api.ipify.org || true)
IP_DNS=$(getent ahostsv4 "$DOMAIN" | awk 'NR==1 {print $1}')
[ -n "$IP_DNS" ] || gagal "DNS $DOMAIN belum ada. Tambahkan record A $DOMAIN -> $IP_SERVER, tunggu beberapa menit, ulangi."
[ -z "$IP_SERVER" ] || [ "$IP_DNS" = "$IP_SERVER" ] || gagal "DNS $DOMAIN menunjuk ke $IP_DNS, bukan server ini ($IP_SERVER)."
# pasang paket hanya bila belum ada (paket yang sudah ada tidak di-upgrade, supaya aplikasi lain aman)
KURANG=""
for p in git python3-venv fonts-dejavu-core; do dpkg -s "$p" >/dev/null 2>&1 || KURANG="$KURANG $p"; done
if [ -n "$KURANG" ]; then
  export DEBIAN_FRONTEND=noninteractive
  apt-get install -y -qq --no-upgrade $KURANG >/dev/null
fi

langkah "Kode aplikasi -> $AKAR/kode"
install -d -o $PENGGUNA -g $PENGGUNA "$AKAR" "$AKAR/data"
install -d -m 700 "$AKAR/cadangan"
if [ -d "$AKAR/kode/.git" ]; then
  sudo -u $PENGGUNA git -C "$AKAR/kode" pull --ff-only
else
  sudo -u $PENGGUNA git clone --depth 1 "$REPO" "$AKAR/kode"
fi

langkah "Python -> $AKAR/venv"
[ -x "$AKAR/venv/bin/python" ] || sudo -u $PENGGUNA python3 -m venv "$AKAR/venv"
sudo -u $PENGGUNA -H "$AKAR/venv/bin/pip" install -q --upgrade pip
sudo -u $PENGGUNA -H "$AKAR/venv/bin/pip" install -q -r "$AKAR/kode/meja-inspirasi/requirements.txt"

BARU=0
if [ ! -f "$AKAR/.env" ]; then
  langkah "Pengaturan rahasia -> $AKAR/.env"
  {
    echo "# Rahasia Meja Inspirasi. Jangan dibagikan; tidak ada di GitHub."
    echo "MEJA_BRANDS=$BRANDS"
    for b in ${BRANDS//,/ }; do
      v="MEJA_PASSWORD_${b^^}"
      echo "$v=${!v:-$(openssl rand -base64 24 | tr -dc 'A-Za-z0-9' | cut -c1-20)}"
    done
    echo "MEJA_HOST=127.0.0.1"
    echo "PORT=$PORT_APP"
    echo "MEJA_DATA=$AKAR/data"
    echo "TZ=Asia/Jakarta"
  } > "$AKAR/.env"
  chown $PENGGUNA:$PENGGUNA "$AKAR/.env"
  chmod 600 "$AKAR/.env"
  BARU=1
fi

langkah "Layanan systemd meja-inspirasi"
install -m 644 "$AKAR/kode/vps/meja-inspirasi.service" /etc/systemd/system/meja-inspirasi.service
systemctl daemon-reload
systemctl enable -q meja-inspirasi
systemctl restart meja-inspirasi
for i in $(seq 1 30); do curl -fsS -o /dev/null "http://127.0.0.1:$PORT_APP/sehat" 2>/dev/null && break; sleep 1; done
curl -fsS -o /dev/null "http://127.0.0.1:$PORT_APP/sehat" || gagal "aplikasi tidak menyala. Lihat: journalctl -u meja-inspirasi -n 50"

langkah "Situs nginx $DOMAIN"
SITUS=/etc/nginx/sites-available/$DOMAIN
if [ ! -f "$SITUS" ]; then   # jangan timpa situs yang sudah diberi HTTPS oleh certbot
  sed "s/__DOMAIN__/$DOMAIN/g" "$AKAR/kode/vps/nginx.conf" > "$SITUS"
fi
ln -sf "$SITUS" "/etc/nginx/sites-enabled/$DOMAIN"
nginx -t -q || gagal "konfigurasi nginx tidak valid (situs lain tidak diubah). Periksa $SITUS."
systemctl reload nginx

langkah "Sertifikat HTTPS (certbot)"
certbot --nginx -d "$DOMAIN" --non-interactive --agree-tos --redirect --keep-until-expiring -q
nginx -t -q && systemctl reload nginx

langkah "Cadangan harian (01.30) -> $AKAR/cadangan"
echo "30 1 * * * root $AKAR/kode/vps/cadangan.sh >> $AKAR/cadangan/cadangan.log 2>&1" > /etc/cron.d/meja-inspirasi
chmod 644 /etc/cron.d/meja-inspirasi

curl -fsS -o /dev/null "https://$DOMAIN/sehat" || gagal "https://$DOMAIN belum bisa dibuka dari server ini."
printf '\n\033[1;32mSELESAI: https://%s\033[0m\n' "$DOMAIN"
if [ "$BARU" = 1 ]; then
  echo "Akun login (simpan di password manager):"
  for b in ${BRANDS//,/ }; do printf '  %-10s %s\n' "$b" "$(grep "^MEJA_PASSWORD_${b^^}=" "$AKAR/.env" | cut -d= -f2)"; done
fi
echo "Perbarui versi:  sudo bash $AKAR/kode/vps/perbarui.sh"
