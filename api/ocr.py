"""OCR no servidor (EasyOCR) para etiquetas de patrimonio, inclusive placas de inox.

Mesmo motor e mesmas regras do app Streamlit (src/extract.executar_ocr +
src/transform.extrair_codigo_ocr), com duas diferencas:
- varias variantes da imagem (original, contraste/nitidez, invertida) - placas
  gravadas em metal costumam ter pouco contraste;
- devolve candidatos ordenados, nao so um palpite, para o cliente conferir
  contra os itens da obra.

O EasyOCR e pesado (PyTorch, ~1 GB): importado so no primeiro uso e so se
OCR_HABILITADO=1. Em producao, rode como servico separado (ver README).
"""
import io
import re
from typing import Callable

from PIL import Image, ImageFilter, ImageOps

from api import config

_leitor = None
# motor(imagem PIL) -> lista de textos lidos; substituivel em testes
Motor = Callable[[Image.Image], list[str]]


class OcrIndisponivel(Exception):
    pass


def _motor_easyocr(imagem: Image.Image) -> list[str]:
    global _leitor
    try:
        import numpy as np
        if _leitor is None:
            import easyocr
            _leitor = easyocr.Reader(["pt", "en"], gpu=False, verbose=False)
    except Exception as e:  # easyocr/torch ausente
        raise OcrIndisponivel("EasyOCR nao esta instalado no servidor") from e
    resultados = _leitor.readtext(np.array(imagem.convert("RGB")), detail=1,
                                  allowlist="0123456789", paragraph=False)
    return [t for (_, t, conf) in resultados if conf >= 0.3]


motor: Motor = _motor_easyocr


def achatar(img: Image.Image, raio: int = 30) -> Image.Image:
    """Divide a imagem pelo seu proprio fundo borrado: remove reflexo, gradiente de luz
    e brilho do aco escovado, sobrando so o relevo local (a gravacao)."""
    import numpy as np
    g = ImageOps.grayscale(img)
    a = np.array(g, dtype=np.float32)
    fundo = np.array(g.filter(ImageFilter.GaussianBlur(raio)), dtype=np.float32) + 1
    n = np.clip(a / fundo, 0, 1.2)
    n = (n - n.min()) / max(float(n.max() - n.min()), 1e-6)
    return ImageOps.autocontrast(Image.fromarray((n * 255).astype("uint8")), cutoff=1).convert("RGB")


def variantes(img: Image.Image) -> list[Image.Image]:
    """Original + versoes para metal: sem reflexo/gradiente (achatada) e a mesma invertida
    (gravacao clara ou escura conforme a luz)."""
    img = ImageOps.exif_transpose(img).convert("RGB")
    maior = max(img.size)
    if maior > 2000:  # limita custo de CPU
        f = 2000 / maior
        img = img.resize((int(img.width * f), int(img.height * f)), Image.LANCZOS)
    plana = achatar(img)
    return [img, plana, ImageOps.invert(plana)]


def extrair_candidatos(texto: str) -> list[str]:
    """Candidatos a codigo, do mais para o menos provavel (regras do Streamlit)."""
    limpo = re.sub(r"[\s\-]", "", texto.upper())
    saida: list[str] = []

    def add(v):
        n = str(v).split("-")[0].lstrip("0")
        if len(n) >= 3 and n not in saida:
            saida.append(n)

    for m in re.finditer(r"CPBE[0-9]{3}([0-9]{3,6})", limpo):
        add(m.group(1))
    for m in re.finditer(r"[0-9]{6,8}", limpo):
        add(m.group(0))
    for m in re.finditer(r"[0-9]{3,6}", limpo):
        add(m.group(0))
    for n in sorted(re.findall(r"[0-9]+", limpo), key=len, reverse=True):
        add(n)
    return saida


def ler(conteudo: bytes) -> tuple[str, list[str]]:
    """Retorna (texto_bruto, candidatos). Levanta ValueError se nao for imagem valida."""
    try:
        img = Image.open(io.BytesIO(conteudo))
        img.load()
    except Exception as e:
        raise ValueError("Imagem invalida") from e
    textos: list[str] = []
    candidatos: list[str] = []
    for v in variantes(img):
        lidos = motor(v)
        textos.extend(lidos)
        for c in extrair_candidatos(" ".join(lidos)):
            if c not in candidatos:
                candidatos.append(c)
    return " | ".join(textos), candidatos


def habilitado() -> bool:
    return config.OCR_HABILITADO
