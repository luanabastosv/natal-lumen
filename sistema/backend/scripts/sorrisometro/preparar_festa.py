"""Recorta a arte do sorrisometro da festa (Canva, 3969 x 5613) com numeros de exemplo.

    python scripts/sorrisometro/preparar_festa.py arte.png

Grava em app/recursos/sorrisometro_festa/: base.jpg (arte sem os numeros e sem
a lista), linha-<cidade>.png e etiqueta.png (o papel
rasgado, sem numero). O termometro NAO vem desta arte: e o do outro
sorrisometro, colado por cima em app/servicos/sorrisometro_festa.py. As coordenadas sao as da arte de 2026.
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy import ndimage

SAIDA = Path(__file__).resolve().parents[2] / "app" / "recursos" / "sorrisometro_festa"
a = np.array(Image.open(sys.argv[1]).convert("RGB")).astype(np.float32)
assert a.shape[:2] == (5613, 3969)
orig = a.copy()
cinza = lambda r: r.mean(-1)

# 1) etiqueta "544": contorno do papel, e o numero e o traco apagados dele
pol = [(1208, 3822), (1262, 3760), (1385, 3748), (1805, 3700), (1832, 3952), (1245, 4045), (1215, 3985)]
x0, y0, x1, y1 = 1195, 3690, 1845, 4065
m = Image.new("L", (3969, 5613), 0)
ImageDraw.Draw(m).polygon(pol, fill=255)
alfa = np.array(m.crop((x0, y0, x1, y1)).filter(ImageFilter.GaussianBlur(1.2))).astype(np.float32)
rec = orig[y0:y1, x0:x1].copy()
papel_cor = (rec.max(2) - rec.min(2) < 45) & (cinza(rec) > 185)
esquerda = np.zeros_like(papel_cor); esquerda[:, :300] = True; esquerda[:60] = True     # borda rasgada: so o que e papel
alfa[esquerda & ~ndimage.binary_closing(papel_cor, iterations=4) & ((rec[..., 2] - rec[..., 0]) > 80)
     & ((rec[..., 1] - rec[..., 0]) > 40)] = 0
tinta = ((rec[..., 2] - rec[..., 0]) > 25) & (alfa > 0)
tinta[:, :90] = False
tinta[:50] = False
tinta = ndimage.binary_dilation(tinta, iterations=5)
liso = rec[(~tinta) & papel_cor & (alfa > 250)]
rng = np.random.default_rng(3)
grao = ndimage.gaussian_filter(rng.standard_normal(tinta.shape), 1.2)
grao = grao / grao.std() * 2.5
rec[tinta] = np.median(liso, 0) + grao[tinta][:, None]
Image.fromarray(np.dstack([np.clip(rec, 0, 255), alfa]).astype(np.uint8), "RGBA").save(SAIDA / "etiqueta.png")

# 2) tirar da base a etiqueta: dentro do termometro vem de 4 tracinhos acima, fora vem de baixo
def remendo(cx0, cy0, cx1, cy1, dy, borda=18):
    h, w = cy1 - cy0, cx1 - cx0
    m = np.ones((h, w), np.float32)
    for i in range(borda):
        f = (i + 1) / (borda + 1)
        m[i] = np.minimum(m[i], f); m[-1 - i] = np.minimum(m[-1 - i], f)
    a[cy0:cy1, cx0:cx1] = a[cy0:cy1, cx0:cx1] * (1 - m[..., None]) + orig[cy0 + dy:cy1 + dy, cx0:cx1] * m[..., None]

TUBO_X = 1622
remendo(1185, 3680, TUBO_X, 4070, 400)
remendo(TUBO_X, 3660, 2185, 4075, -446)

# 3) a lista: estrela e nome de cada cidade viram um recorte transparente, e o
#    painel fica liso. A lista e montada pelo servidor, com nove linhas (a arte
#    nao tem Sobral: o nome e feito com as letras de SALVADOR, FORTALEZA e BRASILIA)
TOPOS = dict(zip(("fortaleza", "cascavel", "iguatu", "natal", "joao-pessoa", "salvador", "brasilia", "africa"),
                 (3993, 4177, 4362, 4548, 4735, 4925, 5110, 5290)))
X0, X1, ALTO = 2420, 3150, 140


def recorte(topo):
    reg = orig[topo - 12:topo - 12 + ALTO, X0:X1]
    r, b = reg[..., 0], reg[..., 2]
    estrela = np.clip((r - b + 20) / 120, 0, 1) * (r > 130)
    letra = np.clip((r - 85) / 150, 0, 1)
    ambar = r - b > 20
    alfa = np.where(ambar, estrela, letra)
    cor = np.where(ambar[..., None], np.array([255, 178, 3], np.float32), 255.0)
    return Image.fromarray(np.dstack([cor, alfa * 255]).astype(np.uint8), "RGBA")


linhas = {nome: recorte(topo) for nome, topo in TOPOS.items()}
NOME_X = 150    # no recorte, daqui para a direita e so o nome


def letras(nome):
    a = np.array(linhas[nome])[:, NOME_X:, 3] > 90
    rotulos, n = ndimage.label(a.any(0))
    return [(NOME_X + c.start, NOME_X + c.stop) for (c,) in ndimage.find_objects(rotulos) if c.stop - c.start > 8]


sobral = Image.new("RGBA", (X1 - X0, ALTO))
sobral.paste(linhas["fortaleza"].crop((0, 0, NOME_X, ALTO)), (0, 0))
x = letras("fortaleza")[0][0]
vao = int(np.median([b[0] - a[1] for a, b in zip(letras("brasilia"), letras("brasilia")[1:])]))
for nome, i in (("salvador", 0), ("fortaleza", 1), ("brasilia", 0), ("brasilia", 1), ("brasilia", 2), ("salvador", 2)):
    c0, c1 = letras(nome)[i]
    sobral.alpha_composite(linhas[nome].crop((c0 - 2, 0, c1 + 2, ALTO)), (x - 2, 0))
    x += c1 - c0 + vao
linhas["sobral"] = sobral
for nome, img in linhas.items():
    img.save(SAIDA / f"linha-{nome}.png", optimize=True)

# painel liso por cima da lista da arte: ladrilho espelhado de um trecho limpo
lx0, lx1, ly0, ly1 = 2390, 3790, 3955, 5450
limpo = orig[3845:3975, lx0:lx1]
bloco = np.concatenate([limpo, limpo[::-1]])
bloco = np.tile(bloco, ((ly1 - ly0) // len(bloco) + 1, 1, 1))[: ly1 - ly0]
peso = np.ones((ly1 - ly0, lx1 - lx0), np.float32)
for i in range(30):
    f = (i + 1) / 31
    for borda in (peso[i], peso[-1 - i], peso[:, i], peso[:, -1 - i]):
        np.minimum(borda, f, out=borda)
a[ly0:ly1, lx0:lx1] = a[ly0:ly1, lx0:lx1] * (1 - peso[..., None]) + bloco * peso[..., None]

base = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
base.resize((2160, 3055), Image.LANCZOS).save(SAIDA / "base.jpg", quality=93, subsampling=0)
