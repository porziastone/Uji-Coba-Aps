# Meja Inspirasi versi online. Satu layanan = satu brand (atur MEJA_BRAND). Panduan: DEPLOY.md
FROM python:3.12-slim

# upgrade: tambalan keamanan terbaru untuk sistem dasar image.
# fonts-dejavu-core: huruf untuk teks di video Reels. tzdata: jadwal posting memakai jam WIB.
RUN apt-get update \
 && apt-get upgrade -y \
 && apt-get install -y --no-install-recommends fonts-dejavu-core tzdata \
 && rm -rf /var/lib/apt/lists/*

# MEJA_DATA: disk permanen (database, foto, video, kunci FB & AI), dipasang hosting di /app/data
ENV TZ=Asia/Jakarta \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    MEJA_DATA=/app/data

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .

# Hosting mengisi PORT (Render: 10000); aplikasi membaca PORT sendiri.
EXPOSE 10000
CMD ["python", "app.py", "--tanpa-browser"]
