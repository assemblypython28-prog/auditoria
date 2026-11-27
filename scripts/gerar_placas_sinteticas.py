"""Gera fotos SINTETICAS de placas de patrimonio em inox (aco escovado + gravacao
de baixo contraste + reflexo + ruido) para testar o OCR sem depender de fotos reais.

NAO substitui fotos reais: serve de piso de regressao no CI. Fotos reais de
etiquetas/placas devem ir em tests/ocr_amostras/ (nome: <codigo>_<descricao>.jpg).

Uso: python scripts/gerar_placas_sinteticas.py <pasta_saida> [quantidade]
"""
import random
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

FONTES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "DejaVuSans-Bold.ttf", "Arial.ttf",
]


def _fonte(tam):
    for f in FONTES:
        try:
            return ImageFont.truetype(f, tam)
        except OSError:
            continue
    return ImageFont.load_default()


def placa(codigo: str, nivel: int, semente: int) -> Image.Image:
    """nivel 0 = facil (contraste bom) ... 3 = dificil (baixo contraste, reflexo, borrado)."""
    rng = np.random.default_rng(semente)
    w, h = 900, 360
    base = 170 + rng.normal(0, 6, (h, w))
    escovado = np.cumsum(rng.normal(0, 2.2, (h, w)), axis=1)  # riscos horizontais
    escovado -= escovado.mean(axis=1, keepdims=True)
    metal = np.clip(base + escovado * 0.6, 0, 255).astype(np.uint8)
    img = Image.fromarray(metal).convert("RGB")

    contraste = [90, 55, 32, 20][nivel]  # quanto o texto difere do metal
    txt = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(txt)
    f = _fonte(150)
    box = d.textbbox((0, 0), codigo, font=f)
    d.text(((w - box[2]) / 2, (h - box[3]) / 2 - 10), codigo, fill=255, font=f)
    t = np.array(txt, dtype=np.float32) / 255.0
    arr = np.array(img, dtype=np.float32)
    arr -= t[..., None] * contraste          # gravacao um pouco mais escura que o metal
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))

    if nivel >= 2:  # reflexo da luz (faixa clara em diagonal)
        yy, xx = np.mgrid[0:h, 0:w]
        faixa = np.exp(-(((xx - 0.55 * w) + 0.7 * (yy - h / 2)) ** 2) / (2 * 90.0 ** 2))
        a = np.array(img, dtype=np.float32) + faixa[..., None] * (40 + 20 * nivel)
        img = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    img = img.rotate(random.Random(semente).uniform(-4, 4), resample=Image.BICUBIC, fillcolor=(150, 150, 150))
    if nivel >= 1:
        img = img.filter(ImageFilter.GaussianBlur(0.6 * nivel))
    ruido = rng.normal(0, 3 + 2 * nivel, (h, w, 3))
    return Image.fromarray(np.clip(np.array(img, dtype=np.float32) + ruido, 0, 255).astype(np.uint8))


def main():
    saida = Path(sys.argv[1]); saida.mkdir(parents=True, exist_ok=True)
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 20
    rnd = random.Random(7)
    for i in range(n):
        codigo = f"{rnd.randint(100, 99999):05d}" if i % 2 else str(rnd.randint(1000, 99999))
        nivel = i % 4
        placa(codigo, nivel, 1000 + i).save(saida / f"{codigo}_sintetica_n{nivel}.jpg", quality=88)
    print(f"{n} placas sinteticas em {saida}")


if __name__ == "__main__":
    main()
