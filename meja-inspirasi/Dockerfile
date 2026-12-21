# Meja Inspirasi versi online: satu layanan untuk semua brand (MEJA_BRANDS). Panduan: DEPLOY.md
FROM python:3.12-slim

# upgrade: tambalan keamanan terbaru untuk sistem dasar image.
# fonts-dejavu-core: huruf untuk teks di video Reels. tzdata: jadwal posting memakai jam WIB.
RUN apt-get update \
 && apt-get upgrade -y \
 && apt-get install -y --no-install-recommends fonts-dejavu-core tzdata \
 && rm -rf /var/lib/apt/lists/*

# MEJA_DATA: folder lokal. Dengan Supabase hanya salinan sementara; di VPS bisa jadi disk permanen.
# MALLOC_*: memori gambar video langsung dikembalikan ke sistem, supaya tidak menumpuk di server 512 MB.
ENV TZ=Asia/Jakarta \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    MALLOC_ARENA_MAX=2 \
    MALLOC_MMAP_THRESHOLD_=131072 \
    MEJA_DATA=/app/data

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .

# Hosting mengisi PORT (Render: 10000); aplikasi membaca PORT sendiri.
EXPOSE 10000
CMD ["python", "app.py", "--tanpa-browser"]
