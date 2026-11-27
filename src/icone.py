"""
src/icone.py
============================================================
Identidade visual do app: "Cubo auditado".

Um ativo (cubo isometrico) dentro de um visor de leitura (os quatro cantos),
com o visto de auditoria atravessando a aresta do cubo. Uma unica definicao
geometrica gera o SVG (PWA/web) e os PNGs (PWA, Android, iOS).

Sem dependencia de Streamlit: pode ser rodado como script
(`python -m src.icone`) para regerar os arquivos em assets/ e mobile/assets/icon/.
"""
from pathlib import Path

from PIL import Image, ImageDraw

# ---------------- paleta ----------------
FUNDO = "#0F172A"      # azul-marinho profundo
VISOR = "#E2E8F0"      # cantos do visor
FACE_TOPO = "#7DD3FC"  # luz
FACE_ESQ = "#2563EB"   # base
FACE_DIR = "#1E40AF"   # sombra
VISTO = "#34D399"      # auditado

# ---------------- geometria (grade 512) ----------------
CANTOS = [  # (x, y, direcao_x, direcao_y)
    (104, 104, 1, 1), (408, 104, -1, 1), (104, 408, 1, -1), (408, 408, -1, -1),
]
BRACO = 62
TOPO = [(256, 146), (354, 202), (256, 258), (158, 202)]
ESQ = [(158, 202), (256, 258), (256, 376), (158, 320)]
DIR = [(354, 202), (256, 258), (256, 376), (354, 320)]
VISTO_PTS = [(206, 270), (244, 308), (312, 228)]

ICONE_SVG = f"""
<svg viewBox="0 0 512 512" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Auditoria de Ativos">
  <rect width="512" height="512" rx="112" fill="{FUNDO}"/>
  <g fill="none" stroke="{VISOR}" stroke-width="20" stroke-linecap="round" stroke-linejoin="round">
    {"".join(f'<path d="M{x + dx * BRACO} {y} L{x} {y} L{x} {y + dy * BRACO}"/>' for x, y, dx, dy in CANTOS)}
  </g>
  <polygon points="{" ".join(f"{x},{y}" for x, y in TOPO)}" fill="{FACE_TOPO}"/>
  <polygon points="{" ".join(f"{x},{y}" for x, y in ESQ)}" fill="{FACE_ESQ}"/>
  <polygon points="{" ".join(f"{x},{y}" for x, y in DIR)}" fill="{FACE_DIR}"/>
  <polyline points="{" ".join(f"{x},{y}" for x, y in VISTO_PTS)}" fill="none" stroke="{FUNDO}" stroke-width="46" stroke-linecap="round" stroke-linejoin="round"/>
  <polyline points="{" ".join(f"{x},{y}" for x, y in VISTO_PTS)}" fill="none" stroke="{VISTO}" stroke-width="26" stroke-linecap="round" stroke-linejoin="round"/>
</svg>
"""


def _linha_redonda(d, pontos, largura, cor):
    d.line(pontos, fill=cor, width=largura, joint="curve")
    r = largura / 2
    for x, y in pontos:
        d.ellipse([x - r, y - r, x + r, y + r], fill=cor)


def desenhar(tamanho: int, com_fundo: bool = True, escala: float = 1.0) -> Image.Image:
    """Renderiza o icone em `tamanho` px (4x supersampling para bordas suaves).
    com_fundo=False + escala<1 gera a camada de frente do icone adaptativo do Android."""
    ss = 4
    N = tamanho * ss
    img = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    k = N / 512.0

    def t(p):  # grade 512 -> pixels, com escala em torno do centro
        return ((256 + (p[0] - 256) * escala) * k, (256 + (p[1] - 256) * escala) * k)

    if com_fundo:
        d.rounded_rectangle([0, 0, N - 1, N - 1], radius=int(112 * k), fill=FUNDO)

    for x, y, dx, dy in CANTOS:
        _linha_redonda(d, [t((x + dx * BRACO, y)), t((x, y)), t((x, y + dy * BRACO))], max(2, int(20 * escala * k)), VISOR)

    d.polygon([t(p) for p in TOPO], fill=FACE_TOPO)
    d.polygon([t(p) for p in ESQ], fill=FACE_ESQ)
    d.polygon([t(p) for p in DIR], fill=FACE_DIR)

    pts = [t(p) for p in VISTO_PTS]
    _linha_redonda(d, pts, int(46 * escala * k), FUNDO)   # "recorte" que separa o visto das faces
    _linha_redonda(d, pts, int(26 * escala * k), VISTO)

    return img.resize((tamanho, tamanho), Image.LANCZOS)


def gerar_arquivos(raiz: Path) -> list[Path]:
    saidas = []
    web = raiz / "assets"
    mob = raiz / "mobile" / "assets" / "icon"
    web.mkdir(parents=True, exist_ok=True)
    mob.mkdir(parents=True, exist_ok=True)

    (web / "icone.svg").write_text(ICONE_SVG.strip() + "\n", encoding="utf-8")
    saidas.append(web / "icone.svg")
    for n in (192, 512):
        p = web / f"icone-{n}.png"
        desenhar(n).save(p)
        saidas.append(p)

    p = mob / "icon.png"            # iOS / legado (1024, sem transparencia nos cantos externos)
    desenhar(1024).save(p)
    saidas.append(p)
    p = mob / "icon_512.png"        # logo dentro do app (login/splash)
    desenhar(512).save(p)
    saidas.append(p)
    p = mob / "icon_foreground.png"  # Android adaptativo: so o desenho, na zona segura (~62%)
    desenhar(1024, com_fundo=False, escala=0.62).save(p)
    saidas.append(p)
    return saidas


if __name__ == "__main__":
    for arq in gerar_arquivos(Path(__file__).resolve().parent.parent):
        print(arq)
