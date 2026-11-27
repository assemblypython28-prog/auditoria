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
# motor(imagem PIL) -> [(texto, confianca 0..1)] por caixa de texto; substituivel em testes
Motor = Callable[[Image.Image], list[tuple[str, float]]]
CONFIANCA_PARA_PARAR = 0.95  # leitura nitida: nao precisa testar as outras variantes


class OcrIndisponivel(Exception):
    pass


def _motor_easyocr(imagem: Image.Image, rotacoes: bool = True) -> list[tuple[str, float]]:
    global _leitor
    try:
        import numpy as np
        if _leitor is None:
            import easyocr
            _leitor = easyocr.Reader(["pt", "en"], gpu=False, verbose=False)
    except Exception as e:  # easyocr/torch ausente
        raise OcrIndisponivel("EasyOCR nao esta instalado no servidor") from e
    # rotation_info: placas aparecem de lado/de cabeca para baixo conforme a posicao da ferramenta
    # (foto real: numero na vertical so era lido com rotacao). Custa ~3x mais CPU.
    resultados = _leitor.readtext(np.array(imagem.convert("RGB")), detail=1, allowlist="0123456789",
                                  paragraph=False, rotation_info=[90, 180, 270] if rotacoes else None)
    return [(t, float(conf)) for (_, t, conf) in resultados if conf >= 0.3]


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


def _candidatos_da_caixa(texto: str) -> list[tuple[str, float]]:
    """Candidatos de UMA caixa de texto, com peso pelo tamanho do numero lido
    (4 a 8 digitos = tipico de patrimonio; 3 = fraco; >8 = provavelmente varias coisas coladas)."""
    limpo = re.sub(r"[\s\-]", "", texto.upper())
    achados: list[tuple[str, float]] = []
    for m in re.finditer(r"CPBE[0-9]{3}([0-9]{3,6})", limpo):
        achados.append((m.group(1).lstrip("0"), 1.0))
    for m in re.finditer(r"[0-9]{3,}", limpo):
        n = len(m.group(0))
        achados.append((m.group(0).lstrip("0"), 0.6 if n == 3 else 1.0 if n <= 8 else 0.5))
    return [(c, w) for c, w in achados if len(c) >= 3]


def ler(conteudo: bytes) -> tuple[str, list[str]]:
    """Retorna (texto_bruto, candidatos ordenados por confianca). ValueError se nao for imagem."""
    try:
        img = Image.open(io.BytesIO(conteudo))
        img.load()
    except Exception as e:
        raise ValueError("Imagem invalida") from e
    textos: list[str] = []
    pontos: dict[str, float] = {}
    for v in variantes(img):
        caixas = motor(v)
        textos.extend(t for t, _ in caixas)
        for t, conf in caixas:
            for c, peso in _candidatos_da_caixa(t):
                pontos[c] = max(pontos.get(c, 0.0), conf * peso)
        # numero quebrado em varias caixas (ex.: "CPBE 001 000333"): regra antiga sobre o texto junto
        for c in extrair_candidatos(" ".join(t for t, _ in caixas)):
            pontos.setdefault(c, 0.2)
        if pontos and max(pontos.values()) >= CONFIANCA_PARA_PARAR:
            break
    ordenados = sorted(pontos, key=lambda k: -pontos[k])
    return " | ".join(textos), ordenados


def habilitado() -> bool:
    return config.OCR_HABILITADO
