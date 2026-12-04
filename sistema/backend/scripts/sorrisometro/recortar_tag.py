"""Recorta a tag "1500! alcancamos todos os apadrinhamentos de cesta" (rodar uma vez).

Entrada: a arte do design com a tag (qualquer tamanho na proporcao da arte do
Canva, 4563 x 6454), passada como argumento. Saida: tag_cesta.png e as
coordenadas dela (na arte original) impressas, para TAG_CESTA em
app/servicos/sorrisometro.py.

A tag e o papel amarelo rasgado com as duas estrelinhas. O papel fica por cima
da borda direita do termometro: ali o recorte e pelo amarelo; no resto, pelo
que nao e o fundo azul (como em extrair_camadas.py).

Uso: python scripts/sorrisometro/recortar_tag.py arte.png saida/
"""
import sys

import numpy as np
from PIL import Image, ImageFilter
from scipy import ndimage

BG = np.array([43, 43, 182], np.float32)
X0, Y0, X1, Y1 = 2400, 1300, 4500, 3500     # janela da tag, na arte original
BARRA_DIR = 2800                            # a direita disto ja nao ha termometro

ref = Image.open(sys.argv[1]).convert("RGB").resize((4563, 6454), Image.LANCZOS)
a = np.array(ref.crop((X0, Y0, X1, Y1))).astype(np.float32)
H, W, _ = a.shape
yy, xx = np.mgrid[0:H, 0:W]
X, Y = xx + X0, yy + Y0

dist = np.sqrt(((a - BG) ** 2).sum(2))
amarelo = (a[..., 0] - a[..., 2]) > 70
fora_da_barra = X > BARRA_DIR
# o "1500" do titulo invade o canto de cima a esquerda da janela
sem_titulo = (X > 3000) | (Y > 1950)

duro = (amarelo | (fora_da_barra & (dist > 75))) & sem_titulo
lab, n = ndimage.label(duro)
tam = ndimage.sum(np.ones_like(dist), lab, index=np.arange(1, n + 1))
ok = np.zeros(n + 1, bool)
ok[1:] = tam > 5000
duro = ndimage.binary_fill_holes(ok[lab])   # letras brancas e o branco das estrelas

# borda suave: sobre o azul, pela distancia ao azul; sobre a barra, pelo amarelo
borda = ndimage.binary_dilation(duro, iterations=3) & ~ndimage.binary_erosion(duro, iterations=3)
alfa = duro.astype(np.float32)
suave = np.where(fora_da_barra, np.clip((dist - 25) / 110, 0, 1),
                 np.clip((a[..., 0] - a[..., 2] - 20) / 80, 0, 1))
alfa[borda] = suave[borda]
alfa = np.array(Image.fromarray((alfa * 255).astype(np.uint8))
                .filter(ImageFilter.MinFilter(5)).filter(ImageFilter.GaussianBlur(0.8))).astype(np.float32) / 255
al = np.maximum(alfa, 1e-3)[..., None]
cor = np.where(fora_da_barra[..., None], np.clip((a - (1 - al) * BG) / al, 0, 255), a)

img = Image.fromarray(np.dstack([cor, alfa * 255]).astype(np.uint8), "RGBA")
ys, xs = np.where(alfa > 0.03)
caixa = (xs.min(), ys.min(), xs.max() + 1, ys.max() + 1)
img.crop(caixa).save(f"{sys.argv[2].rstrip('/')}/tag_cesta.png", optimize=True)
print("TAG_CESTA =", (int(X0 + caixa[0]), int(Y0 + caixa[1])))
