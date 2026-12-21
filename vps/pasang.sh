#!/usr/bin/env bash
# Pasang (atau pasang ulang) Meja Inspirasi di VPS Ubuntu/Debian. Jalankan sebagai root:
#   curl -fsSL https://raw.githubusercontent.com/porziastone/Uji-Coba-Aps/main/vps/pasang.sh | bash
# atau dari dalam folder repo:  bash vps/pasang.sh
#
# Pilihan (variabel lingkungan, semuanya opsional):
#   DOMAIN=meja.domainanda.com       alamat sendiri (default: <ip>.sslip.io)
#   MEJA_BRANDS=sanubari,porzia      daftar brand
#   MEJA_PASSWORD_SANUBARI=...       kata sandi; bila kosong dibuatkan acak
# Aman dijalankan berulang: .env, data, dan sertifikat yang sudah ada tidak ditimpa.
set -euo pipefail

REPO=https://github.com/porziastone/Uji-Coba-Aps.git
DIR=/opt/meja
DATA=/srv/meja/data
BRANDS=${MEJA_BRANDS:-sanubari,porzia}

langkah() { printf '\n\033[1;36m==> %s\033[0m\n' "$*"; }
gagal() { printf '\n\033[1;31mGAGAL: %s\033[0m\n' "$*" >&2; exit 1; }

[ "$(id -u)" = 0 ] || gagal "jalankan sebagai root (ketik: sudo -i, lalu ulangi)."
. /etc/os-release
case "${ID:-}" in ubuntu|debian) ;; *) gagal "skrip ini untuk Ubuntu/Debian (terdeteksi: ${PRETTY_NAME:-?})." ;; esac

langkah "Memasang alat dasar"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq git curl ca-certificates openssl >/dev/null

if ! command -v docker >/dev/null 2>&1; then
  langkah "Memasang Docker"
  curl -fsSL https://get.docker.com | sh >/dev/null
fi
docker compose version >/dev/null 2>&1 || gagal "Docker Compose tidak tersedia."
systemctl enable --now docker >/dev/null 2>&1 || true

# Memori kecil (< 2 GB) dan belum ada swap: tambah swap 2 GB supaya merakit video tidak kehabisan memori
RAM_MB=$(awk '/MemTotal/ {print int($2/1024)}' /proc/meminfo)
if [ "$RAM_MB" -lt 2000 ] && ! swapon --noheadings | grep -q .; then
  langkah "Menambah swap 2 GB (RAM ${RAM_MB} MB)"
  fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile >/dev/null && swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

langkah "Mengambil kode aplikasi"
SINI=$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd || true)
if [ -n "$SINI" ] && [ -f "$SINI/docker-compose.yml" ]; then
  # dijalankan dari salinan kode yang sudah ada di server: pakai apa adanya (tanpa git pull)
  if [ "$(dirname "$SINI")" != "$DIR" ]; then mkdir -p "$DIR" && cp -a "$(dirname "$SINI")/." "$DIR/"; fi
elif [ -d "$DIR/.git" ]; then
  git -C "$DIR" pull --ff-only
elif [ ! -f "$DIR/vps/docker-compose.yml" ]; then
  git clone --depth 1 "$REPO" "$DIR"
fi
cd "$DIR/vps"

langkah "Memeriksa port 80 dan 443"
for p in 80 443; do
  pemakai=$(ss -ltnpH "sport = :$p" 2>/dev/null | grep -v docker-proxy || true)
  [ -z "$pemakai" ] || gagal "port $p sudah dipakai program lain (mis. nginx/apache/panel hosting):
$pemakai
Hentikan program itu dulu, atau hubungi Claude."
done
if command -v ufw >/dev/null 2>&1 && ufw status | grep -q "Status: active"; then
  ufw allow 80/tcp >/dev/null; ufw allow 443/tcp >/dev/null; ufw allow 443/udp >/dev/null
fi

BARU=0
if [ ! -f .env ]; then
  langkah "Membuat pengaturan rahasia (.env)"
  IP=$(curl -4 -fsS --max-time 10 https://api.ipify.org || hostname -I | awk '{print $1}')
  DOMAIN=${DOMAIN:-$(echo "$IP" | tr . -).sslip.io}
  {
    echo "# Rahasia Meja Inspirasi. Hanya ada di server ini, jangan dibagikan."
    echo "DOMAIN=$DOMAIN"
    echo "MEJA_BRANDS=$BRANDS"
    for b in ${BRANDS//,/ }; do
      v="MEJA_PASSWORD_${b^^}"
      echo "$v=${!v:-$(openssl rand -base64 24 | tr -dc 'A-Za-z0-9' | cut -c1-20)}"
    done
  } > .env
  chmod 600 .env
  BARU=1
fi
DOMAIN=$(grep '^DOMAIN=' .env | cut -d= -f2)

langkah "Membangun dan menyalakan aplikasi (pertama kali bisa 3-5 menit)"
mkdir -p "$DATA"
docker compose up -d --build --remove-orphans

langkah "Memasang cadangan harian"
cat > /etc/cron.daily/meja-cadangan <<CRON
#!/bin/sh
# Cadangan harian Meja Inspirasi: database (salinan aman) + foto/suara/musik/video. Disimpan 14 hari.
set -e
cd $DIR/vps && docker compose exec -T app python cadangan.py >/dev/null
mkdir -p /var/backups/meja
tar -czf /var/backups/meja/meja-\$(date +%F).tar.gz --exclude=sementara -C /srv/meja data
find /var/backups/meja -name 'meja-*.tar.gz' -mtime +13 -delete
CRON
chmod 755 /etc/cron.daily/meja-cadangan

langkah "Menunggu aplikasi & sertifikat HTTPS siap"
for i in $(seq 1 60); do
  if curl -fsS --max-time 5 "https://$DOMAIN/sehat" >/dev/null 2>&1; then OK=1; break; fi
  sleep 5
done
[ "${OK:-0}" = 1 ] || gagal "aplikasi belum bisa dibuka di https://$DOMAIN setelah 5 menit.
Lihat log: cd $DIR/vps && docker compose logs --tail 50"

printf '\n\033[1;32mSELESAI. Meja Inspirasi berjalan di: https://%s\033[0m\n' "$DOMAIN"
if [ "$BARU" = 1 ]; then
  echo
  echo "Akun login (SIMPAN SEKARANG, misalnya di password manager):"
  for b in ${BRANDS//,/ }; do
    printf '  %-10s  %s\n' "$b" "$(grep "^MEJA_PASSWORD_${b^^}=" .env | cut -d= -f2)"
  done
  echo "Kata sandi juga tersimpan di $DIR/vps/.env (hanya bisa dibaca root)."
fi
echo
echo "Perbarui setelah ada perubahan di GitHub:  bash $DIR/vps/perbarui.sh"
