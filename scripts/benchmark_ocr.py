"""Compara a leitura de OCR com o codigo esperado, foto a foto.

Cada imagem da pasta deve se chamar  <codigo_esperado>_<qualquer coisa>.jpg|png
(ex.: 00000333_inox_lateral.jpg). Acerto = o codigo esperado (normalizado, sem
zeros a esquerda) esta entre os candidatos; 'top1' = e o primeiro candidato.

Compara dois metodos com o MESMO motor (EasyOCR):
  legado  - como o app Streamlit: 1 passada, imagem original ampliada 2x, sem rotacao
  novo    - api/ocr.py: rotacoes (90/180/270) + sem reflexo + invertida, ranqueado por confianca

Uso: python scripts/benchmark_ocr.py <pasta> [--saida relatorio.md] [--minimo 0.8]
Sai com codigo 1 se a taxa do metodo novo ficar abaixo de --minimo.
"""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image  # noqa: E402

from api import ocr  # noqa: E402


def _legado(img: Image.Image) -> list[str]:
    """Reproduz src/extract.executar_ocr: 1 passada, 2x, so digitos, conf >= 0.3, sem rotacao."""
    grande = img.convert("RGB").resize((img.width * 2, img.height * 2), Image.LANCZOS)
    return [t for t, _ in ocr._motor_easyocr(grande, rotacoes=False)]


def _candidatos_legado(conteudo: bytes) -> list[str]:
    img = Image.open(__import__("io").BytesIO(conteudo)); img.load()
    return ocr.extrair_candidatos(" ".join(_legado(img)))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("pasta")
    ap.add_argument("--saida", default="")
    ap.add_argument("--minimo", type=float, default=0.0)
    a = ap.parse_args()

    arquivos = sorted(p for p in Path(a.pasta).iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png"))
    if not arquivos:
        print("Nenhuma imagem encontrada em", a.pasta); return 2

    linhas, ok_l, ok_n, top_n = [], 0, 0, 0
    t0 = time.time()
    for p in arquivos:
        esperado = p.stem.split("_")[0].split("-")[0].lstrip("0")
        dados = p.read_bytes()
        cand_l = _candidatos_legado(dados)
        _, cand_n = ocr.ler(dados)
        l, n = esperado in cand_l, esperado in cand_n
        ok_l += l; ok_n += n; top_n += bool(cand_n and cand_n[0] == esperado)
        linhas.append(f"| {p.name} | {esperado} | {'OK' if l else 'falhou'} | {'OK' if n else 'falhou'} | "
                      f"{', '.join(cand_n[:3]) or '-'} |")
    total = len(arquivos)
    rel = [
        "# Benchmark de OCR (EasyOCR)", "",
        f"Imagens: {total} | tempo total: {time.time() - t0:.0f}s", "",
        "| metodo | acerto | taxa |", "|---|---|---|",
        f"| legado (Streamlit) | {ok_l}/{total} | {ok_l / total:.0%} |",
        f"| novo (api/ocr.py) | {ok_n}/{total} | {ok_n / total:.0%} |",
        f"| novo, 1o candidato certo | {top_n}/{total} | {top_n / total:.0%} |", "",
        "| arquivo | esperado | legado | novo | candidatos (novo) |", "|---|---|---|---|---|",
        *linhas,
    ]
    texto = "\n".join(rel)
    print(texto)
    if a.saida:
        Path(a.saida).write_text(texto + "\n", encoding="utf-8")
    return 1 if ok_n / total < a.minimo else 0


if __name__ == "__main__":
    sys.exit(main())
