"""Perakit video Reels: foto proyek + teks animasi + subtitle + suara, tanpa AI video (biaya nol).

Hasil: MP4 vertikal 1080x1920, 30 fps, siap untuk Reels Instagram/Facebook.
"""
import os
import re
import subprocess

import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFont, ImageOps

W, H, FPS = 1080, 1920, 30
AKSEN = (255, 122, 48)      # oranye Sanubari
AKSEN2 = (34, 197, 214)     # toska
PUTIH = (255, 255, 255)
LABEL = {"PEMBUKA": "PEMBUKA", "MASALAH": "MASALAH", "PENYEBAB": "KENAPA TERJADI", "SOLUSI": "SOLUSI", "AJAKAN": "AYO MULAI"}

_FONT_TEBAL = ["C:/Windows/Fonts/segoeuib.ttf", "C:/Windows/Fonts/arialbd.ttf",
               "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
_FONT_BIASA = ["C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/arial.ttf",
               "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]


def _font(tebal, ukuran):
    for p in (_FONT_TEBAL if tebal else _FONT_BIASA):
        if os.path.exists(p):
            return ImageFont.truetype(p, ukuran)
    return ImageFont.load_default(ukuran)


def _bungkus(teks, font, lebar):
    baris, kini = [], ""
    for k in teks.split():
        coba = (kini + " " + k).strip()
        if font.getlength(coba) <= lebar or not kini:
            kini = coba
        else:
            baris.append(kini)
            kini = k
    if kini:
        baris.append(kini)
    return baris


def durasi_audio(path):
    """Panjang file suara dalam detik (0 bila tidak terbaca)."""
    try:
        r = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-i", path], capture_output=True, text=True,
                           encoding="utf-8", errors="ignore")
        m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", r.stderr)
        return int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]) if m else 0
    except OSError:
        return 0


def _kata(s):
    return max(1, len(s["narasi"].split()))


def hitung_durasi(adegan, durasi_vo=0):
    """Lama tiap adegan (detik): mengikuti panjang narasi, atau mengikuti rekaman suara bila ada."""
    d = [max(4.0, _kata(s) / 2.6 + 1.2) for s in adegan]
    if durasi_vo > 3:
        total = sum(_kata(s) for s in adegan)
        d = [max(3.0, (durasi_vo + 0.8) * _kata(s) / total) for s in adegan]
    return d


# ---------------------------------------------------------------- elemen gambar
class _Elemen:
    """Gambar transparan yang muncul dengan geser ke atas + memudar."""

    def __init__(self, img, x, y, muncul):
        self.x, self.y, self.muncul = x, y, muncul
        a = img.getchannel("A")
        self.tingkat = []
        for k in (0.15, 0.35, 0.55, 0.75, 0.9, 1.0):
            c = img.copy()
            c.putalpha(a.point(lambda v, k=k: int(v * k)))
            self.tingkat.append(c)

    def tempel(self, frame, t):
        if t < self.muncul:
            return
        k = min(1.0, (t - self.muncul) / 0.4)
        k = 1 - (1 - k) ** 3
        img = self.tingkat[min(5, int(k * 5.99))]
        frame.paste(img, (self.x, self.y + int(50 * (1 - k))), img)  # tempel dengan transparansi


def _kotak(teks, font, lebar, isi=(10, 20, 26, 190), garis=None, nomor=None, tengah=False):
    pad, jarak = 34, int(font.size * 1.3)
    sisi = 86 if nomor else 0
    baris = _bungkus(teks, font, lebar - pad * 2 - sisi)
    tinggi = pad * 2 + jarak * len(baris) - (jarak - font.size)
    img = Image.new("RGBA", (lebar, tinggi + 8), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, lebar - 1, tinggi), 26, fill=isi)
    if garis:
        d.rounded_rectangle((0, tinggi - 6, lebar - 1, tinggi + 4), 4, fill=garis)
    if nomor:
        d.ellipse((pad - 6, pad - 8, pad + 58, pad + 56), fill=AKSEN)
        fn = _font(True, 34)
        d.text((pad + 26, pad + 24), str(nomor), font=fn, fill=PUTIH, anchor="mm")
    for i, b in enumerate(baris):
        x = (lebar - font.getlength(b)) / 2 if tengah else pad + sisi
        d.text((x, pad + i * jarak), b, font=font, fill=PUTIH)
    return img


def _latar(path):
    """Foto disesuaikan ke 9:16, sedikit lebih besar untuk efek zoom pelan."""
    if path and os.path.exists(path):
        im = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
        return ImageOps.fit(im, (int(W * 1.12), int(H * 1.12)), Image.LANCZOS)
    im = Image.new("RGB", (int(W * 1.12), int(H * 1.12)), (8, 22, 28))
    ImageDraw.Draw(im).ellipse((-300, -200, 900, 1000), fill=(12, 48, 58))
    return im


def _gelap():
    """Lapisan gelap bergradasi supaya teks selalu terbaca di atas foto."""
    g = Image.new("L", (1, H))
    for y in range(H):
        r = y / H
        if r < 0.66:
            a = 150
        elif r < 0.76:
            a = 150 - 60 * (r - 0.66) / 0.10
        else:
            a = 90 + 120 * (r - 0.76) / 0.24
        g.putpixel((0, y), int(a))
    a = g.resize((W, H))
    lap = Image.new("RGBA", (W, H), (4, 14, 18, 0))
    lap.putalpha(a)
    return lap


def _siapkan_adegan(no, s, dur, merek, website):
    el = []
    lebar = W - 160
    y = 290
    lbl = _font(True, 34)
    chip = Image.new("RGBA", (int(lbl.getlength(LABEL[s["jenis"]])) + 64, 64), (0, 0, 0, 0))
    ImageDraw.Draw(chip).rounded_rectangle((0, 0, chip.width - 1, 63), 32, fill=AKSEN)
    ImageDraw.Draw(chip).text((32, 32), LABEL[s["jenis"]], font=lbl, fill=PUTIH, anchor="lm")
    el.append(_Elemen(chip, 80, y, 0.05))
    y += 100
    fj = _font(True, 92 if len(s["judul"]) < 28 else 78)
    baris = _bungkus(s["judul"], fj, lebar)[:4]
    judul = Image.new("RGBA", (lebar, int(fj.size * 1.15 * len(baris)) + 20), (0, 0, 0, 0))
    dj = ImageDraw.Draw(judul)
    for i, b in enumerate(baris):
        dj.text((0, i * fj.size * 1.15), b, font=fj, fill=PUTIH if i < len(baris) - 1 or len(baris) == 1 else AKSEN,
                stroke_width=2, stroke_fill=(0, 0, 0))
    el.append(_Elemen(judul, 80, y, 0.2))
    y += judul.height + 50
    poin = [p for p in s["poin"] if p.strip()][:3]
    if s["jenis"] == "AJAKAN":
        poin = poin[:2]
    fp = _font(True, 46)
    for i, p in enumerate(poin):
        k = _kotak(p, fp, lebar, nomor=i + 1, garis=AKSEN2 if s["jenis"] != "MASALAH" else AKSEN)
        el.append(_Elemen(k, 80, y, 0.9 + i * max(0.8, (dur - 2.5) * 0.55 / max(1, len(poin)))))
        y += k.height + 26
    if s["jenis"] == "AJAKAN":
        fw = _font(True, 56)
        web = _kotak(website, fw, lebar, isi=(255, 122, 48, 235), tengah=True)
        el.append(_Elemen(web, 80, max(y + 20, 1150), 1.2))
        ft = _font(True, 40)
        nm = _kotak(merek, ft, lebar, isi=(0, 0, 0, 0), tengah=True)
        el.append(_Elemen(nm, 80, max(y + 20, 1150) + web.height + 20, 1.6))
    return el


def _subtitle(kata, aktif, font):
    """Subtitle 2 baris, kata yang sedang dibaca berwarna oranye."""
    awal = (aktif // 6) * 6
    potong = kata[awal:awal + 6]
    lebar = W - 160
    baris = _bungkus(" ".join(potong), font, lebar - 60)
    img = Image.new("RGBA", (lebar, 60 + int(font.size * 1.3) * len(baris)), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, img.width - 1, img.height - 1), 24, fill=(0, 0, 0, 165))
    idx = awal
    for i, b in enumerate(baris):
        x = (lebar - font.getlength(b)) / 2
        for k in b.split():
            d.text((x, 30 + i * font.size * 1.3), k, font=font, fill=AKSEN if idx == aktif else PUTIH)
            x += font.getlength(k + " ")
            idx += 1
    return img


# ---------------------------------------------------------------- perakit
def rakit(adegan, foto, keluar, vo=None, musik=None, merek="Studio Sanubari Container",
          website="sanubaricontainer.com", progres=lambda p: None, hemat=False):
    """Rakit video. adegan: daftar dict (jenis, judul, poin, narasi). foto: daftar path. Mengembalikan detik.
    hemat=True: bitrate dibatasi ±4 Mbps supaya video 70 detik tetap di bawah 50 MB (penyimpanan online gratis)."""
    dvo = durasi_audio(vo) if vo else 0
    durs = hitung_durasi(adegan, dvo)
    total = sum(durs)
    nframe = int(total * FPS)
    ff = imageio_ffmpeg.get_ffmpeg_exe()

    cmd = [ff, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(FPS), "-i", "-"]
    saring, n = [], 1
    if vo:
        cmd += ["-i", vo]
        saring.append(f"[{n}:a]apad[v]")
        n += 1
    if musik:
        cmd += ["-stream_loop", "-1", "-i", musik]
        saring.append(f"[{n}:a]volume={0.16 if vo else 0.7}[m]")
        n += 1
    if vo and musik:
        saring.append("[v][m]amix=inputs=2:duration=longest:normalize=0[c]")
    elif vo or musik:
        saring.append(f"[{'v' if vo else 'm'}]anull[c]")
    if saring:
        saring.append(f"[c]afade=t=out:st={max(0, total - 1.5):.2f}:d=1.5[a]")
        cmd += ["-filter_complex", ";".join(saring), "-map", "0:v", "-map", "[a]"]
    else:
        cmd += ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-map", "0:v", "-map", f"{n}:a"]
    cmd += ["-t", f"{total:.2f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23" if hemat else "21"]
    if hemat:
        # server gratis: memori 512 MB. Sedikit thread & lookahead pendek = memori ffmpeg jauh lebih kecil.
        cmd += ["-maxrate", "4M", "-bufsize", "8M", "-threads", "1", "-x264-params", "rc-lookahead=10:sync-lookahead=0"]
    cmd += ["-pix_fmt", "yuv420p",
            "-g", "60",  # keyframe tiap 2 detik: syarat Reels Facebook (closed GOP 2-5 detik)
            "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2", "-movflags", "+faststart", keluar]

    proses = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    # lapisan gelap dipisah jadi warna + tingkat transparansi, supaya bisa ditempel langsung ke frame RGB
    gelap = _gelap()
    gelap_warna, gelap_alfa = Image.new("RGB", (W, H), gelap.getpixel((0, 0))[:3]), gelap.getchannel("A")
    fb, fsub = _font(True, 30), _font(True, 50)
    try:
        f_no, mulai = 0, 0.0
        for no, (s, dur) in enumerate(zip(adegan, durs)):
            latar = _latar(foto[no % len(foto)] if foto else None)
            el = _siapkan_adegan(no, s, dur, merek, website)
            kata = s["narasi"].split()
            sub_cache = {}
            akhir = mulai + dur
            while f_no < nframe and f_no / FPS < akhir:
                t = f_no / FPS - mulai
                p = t / dur
                # zoom pelan (efek Ken Burns), arah bergantian tiap adegan
                z = (1.0 + 0.12 * (1 - p)) if no % 2 else (1.0 + 0.12 * p)
                cw = int(W * 1.12 / z)
                ch = int(H * 1.12 / z)
                x0, y0 = (latar.width - cw) // 2, (latar.height - ch) // 2
                # langsung RGB, tanpa salinan crop/RGBA: hemat memori & CPU (penting di server gratis)
                fr = latar.resize((W, H), Image.BILINEAR, box=(x0, y0, x0 + cw, y0 + ch))
                fr.paste(gelap_warna, (0, 0), gelap_alfa)
                d = ImageDraw.Draw(fr)
                d.text((80, 96), merek.upper(), font=fb, fill=PUTIH)
                d.text((W - 80, 96), f"{no + 1:02d}/{len(adegan):02d}", font=fb, fill=PUTIH, anchor="ra")
                lb = (W - 160 - 4 * 14) / 5
                for i in range(5):
                    xa = 80 + i * (lb + 14)
                    d.rounded_rectangle((xa, 160, xa + lb, 170), 5, fill=PUTIH)
                    isi = 1 if i < no else (p if i == no else 0)
                    if isi:
                        d.rounded_rectangle((xa, 160, xa + lb * isi, 170), 5, fill=AKSEN)
                for e in el:
                    e.tempel(fr, t)
                aktif = min(len(kata) - 1, int(max(0, t - 0.2) / max(0.1, dur - 0.5) * len(kata)))
                if aktif not in sub_cache:
                    sub_cache = {aktif: _subtitle(kata, aktif, fsub)}
                sb = sub_cache[aktif]
                fr.paste(sb, (80, 1560), sb)
                proses.stdin.write(fr.tobytes())
                f_no += 1
                if f_no % 15 == 0:
                    progres(f_no / nframe)
            mulai = akhir
        proses.stdin.close()
        err = proses.stderr.read().decode("utf-8", "ignore")
        if proses.wait() != 0:
            raise RuntimeError(err.strip()[-400:] or "ffmpeg gagal")
    except BrokenPipeError:
        err = proses.stderr.read().decode("utf-8", "ignore")
        raise RuntimeError("Perakit video berhenti: " + err.strip()[-400:])
    finally:
        if proses.poll() is None:
            proses.kill()
    progres(1.0)
    return total
