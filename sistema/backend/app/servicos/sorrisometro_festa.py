"""Sorrisometro da festa: o apadrinhamento da festa de TODAS as edicoes do ano.

Diferente do sorrisometro de sorrisometro.py (um por edicao), este soma o ano:
o termometro mostra quantas festas ja foram apadrinhadas, de 3000, e a lista
mostra quantas criancas de cada cidade ainda esperam a festa. Fortaleza e uma
linha so (a geral mais os adolescentes).

A arte e a do Canva, recortada por scripts/sorrisometro/preparar_festa.py. O
termometro e o do sorrisometro de cada edicao, so com o amarelo e sem a linha do
meio; aqui entram tambem a etiqueta com o numero e o texto das caixas.
Coordenadas "da arte" sao as do PNG do Canva (3969 x 5613 px).
"""

import os
import unicodedata

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from app.servicos import sorrisometro

AQUI = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(AQUI, "..", "recursos", "sorrisometro_festa")
NUMERO = os.path.join(sorrisometro.ASSETS, "GochiHand-Regular.ttf")   # a etiqueta
FONTES = os.path.join(AQUI, "..", "recursos", "fontes")
LISTA_NUMERO = os.path.join(FONTES, "Typold-Bold.otf")       # na lista, so o numero em negrito
LISTA_PALAVRA = os.path.join(FONTES, "Typold-Regular.otf")

TOTAL = 3000                    # o numero grande do titulo, desenhado na arte
LARGURA_ARTE = 3969
NAVY = (36, 35, 178, 255)
CAIXA_TERMOMETRO = (1624, 1716, 2280, 4624)   # onde ele esta na arte

# (linha da lista, palavras que identificam a cidade no cadastro, recorte do nome)
CIDADES = (
    ("Fortaleza", ("fortaleza",), "fortaleza"),
    ("Sobral", ("sobral",), "sobral"),
    ("Cascavel", ("cascavel",), "cascavel"),
    ("Iguatu", ("iguatu",), "iguatu"),
    ("Natal", ("natal",), "natal"),
    ("João Pessoa", ("joao pessoa",), "joao-pessoa"),
    ("Salvador", ("salvador",), "salvador"),
    ("Brasília", ("brasilia",), "brasilia"),
    ("África", ("africa", "guine", "bissau"), "africa"),
)
# Criancas previstas em cada cidade (lista da coordenacao, 12/2026). Valem
# enquanto a cidade nao tiver nenhuma crianca no sistema; depois, o sistema.
# Fortaleza (geral e adolescentes) vem sempre do sistema.
PREVISTAS = {
    "Sobral": 130, "Cascavel": 50, "Iguatu": 100, "Natal": 183, "João Pessoa": 130,
    "Salvador": 296, "Brasília": 120, "África": 400,
}
LISTA_TOPO, LISTA_PASSO = 3960, 166     # a primeira caixa e o passo entre as linhas
CAIXA_AZUL = (38, 132, 229, 255)


def _simples(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto.lower())
                   if not unicodedata.combining(c)).strip()


def por_linha(cidades: list[dict]) -> tuple[list[dict], list[str]]:
    """Junta as contagens por cidade do cadastro nas linhas da arte.

    `cidades`: [{cidade, criancas, faltam}]. Devolve as linhas, na ordem da
    arte (cidade sem criancas cadastradas fica com o numero de PREVISTAS;
    sem previsao, faltam=None), e os
    nomes de cidades do cadastro que nao tem linha na arte.
    """
    linhas = [{"cidade": nome, "criancas": 0, "faltam": None} for nome, _, _ in CIDADES]
    fora = []
    for c in cidades:
        nome = _simples(str(c["cidade"]))
        # igualdade ou prefixo: "Guine-Bissau" e Africa, mas nada de achar
        # "natal" no meio de outro nome
        i = next((i for i, (_, chaves, _) in enumerate(CIDADES)
                  if any(nome == k or nome.startswith(k) for k in chaves)), None)
        if i is None:
            fora.append(str(c["cidade"]))
        elif int(c["criancas"]) > 0:
            linhas[i]["criancas"] += int(c["criancas"])
            linhas[i]["faltam"] = (linhas[i]["faltam"] or 0) + int(c["faltam"])
    for linha in linhas:
        if linha["faltam"] is None:
            linha["faltam"] = PREVISTAS.get(linha["cidade"])
            linha["previsto"] = linha["faltam"] is not None
    return linhas, fora


def fechar_em_total(festa: int, linhas: list[dict]) -> tuple[list[dict], int]:
    """Faz a arte somar TOTAL: as festas pagas mais a lista. A sobra (ou o
    excesso) vai para Fortaleza, so na arte. Devolve as linhas da arte e quanto
    foi somado a Fortaleza.

    So vale quando todas as cidades ja tem criancas cadastradas: com alguma "em
    breve", Fortaleza levaria o numero da cidade inteira.
    """
    if any(linha["faltam"] is None for linha in linhas):
        return linhas, 0
    fortaleza, outras = linhas[0], linhas[1:]
    novo = max(0, TOTAL - festa - sum(linha["faltam"] for linha in outras))
    return [{**fortaleza, "faltam": novo}, *outras], novo - fortaleza["faltam"]


def texto_da_linha(faltam: int | None) -> str:
    if faltam is None:
        return "em breve"
    if faltam == 0:
        return "completo!"
    return "1 criança" if faltam == 1 else f"{faltam} crianças"


def _termometro(base: Image.Image, festa: int, t: "Tela") -> float:
    """Cola o termometro do outro sorrisometro, sem a linha do meio, cheio de
    amarelo do mesmo jeito. Devolve o nivel, em coordenadas do feed."""
    # a barra ja sem a linha e o miolo vem prontos do preparar_festa.py: fazer
    # isso a cada pedido levava mais de 30 s e derrubava o worker da API (502)
    arr = np.array(Image.open(f"{ASSETS}/termometro.png").convert("RGBA")).astype(np.float32)
    rgb = arr[..., :3].copy()
    alto = arr.shape[0]
    m = np.array(Image.open(f"{ASSETS}/miolo.png").convert("L")).astype(np.float32) / 255

    y = sorrisometro.nivel(m, festa, TOTAL)
    if festa > 0:
        sorrisometro.preencher_amarelo(rgb, m, y, 1.0)
    arr[..., :3] = rgb

    x0, y0, x1, y1 = CAIXA_TERMOMETRO
    barra = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGBA")
    barra = barra.resize((t.p(x1 - x0), t.p(y1 - y0)), Image.LANCZOS)
    base.paste(barra, (t.x(x0), t.y(y0)), barra)
    return y0 + y * (y1 - y0) / alto


# A etiqueta sobe com a barra e muda de jeito para nao cobrir o mapa nem o
# titulo da lista. Alturas no feed (o nivel sobe quando o numero cresce).
NIVEL_ESTRELAS = 3665   # feed: dai para cima, a etiqueta larga cobriria Joao Pessoa e Natal
NIVEL_DIREITA = 3375    # feed: dai para cima, o lado direito ja esta livre do titulo
NIVEL_DIREITA_STORIES = 3320   # stories: a lista fica embaixo, vai direto para a direita


def _etiqueta(img: Image.Image, festa: int, nivel: float, t: "Tela", stories: bool) -> None:
    """O papel com o numero e o traco no nivel.

    Embaixo fica a esquerda; na altura das estrelas vai para o lado direito
    (espelhado). No feed, enquanto o titulo da lista ocupa a direita, antes
    disso ela encolhe para caber entre as estrelas e o termometro.
    """
    direita = nivel <= (NIVEL_DIREITA_STORIES if stories else NIVEL_DIREITA)
    estreita = not stories and not direita and nivel <= NIVEL_ESTRELAS

    etq = Image.open(f"{ASSETS}/etiqueta.png").convert("RGBA")
    # um pouco maior que o papel da arte, para o numero respirar
    esq, dir_, alto = (1380, 1905, etq.height * 1.05) if estreita else (1078, 1845, etq.height * 1.18)
    traco = [1865, 2150] if estreita else [1720, 2150]
    numero_x, tamanho = (1625, 190) if estreita else (1420, 225)
    if direita:                      # espelha tudo no meio do termometro
        espelho = CAIXA_TERMOMETRO[0] + CAIXA_TERMOMETRO[2]
        etq = etq.transpose(Image.FLIP_LEFT_RIGHT)
        esq, dir_ = espelho - dir_, espelho - esq
        traco = [espelho - traco[1], espelho - traco[0]]
        numero_x = espelho - numero_x

    etq = etq.resize((t.p(dir_ - esq), t.p(alto)), Image.LANCZOS)
    img.alpha_composite(etq, (t.x(esq), t.y(nivel - 15 - alto / 2)))
    d = ImageDraw.Draw(img)
    d.line([(t.x(traco[0]), t.y(nivel)), (t.x(traco[1]), t.y(nivel))], fill=NAVY, width=t.p(30))
    for x in traco:
        d.ellipse([t.x(x - 15), t.y(nivel - 15), t.x(x + 15), t.y(nivel + 15)], fill=NAVY)
    # a fonte e o negrito (contorno da mesma cor) do outro sorrisometro
    fonte = ImageFont.truetype(NUMERO, t.p(tamanho))
    d.text((t.x(numero_x), t.y(nivel - 8)), str(festa), font=fonte, fill=NAVY, anchor="mm",
           stroke_width=max(1, round(t.p(tamanho) * 0.015)), stroke_fill=NAVY)


def _lista(img: Image.Image, linhas: list[dict], t: "Tela", caixas: list[tuple]) -> None:
    """As linhas "estrela, cidade, caixa". `caixas`: canto de cada caixa azul,
    nas coordenadas de `t`; o resto da linha e medido a partir dele."""
    d = ImageDraw.Draw(img)
    negrito = ImageFont.truetype(LISTA_NUMERO, t.p(82))
    regular = ImageFont.truetype(LISTA_PALAVRA, t.p(82))
    for linha, (_, _, recorte), (cx, topo) in zip(linhas, CIDADES, caixas):
        nome = Image.open(f"{ASSETS}/linha-{recorte}.png").convert("RGBA")
        img.alpha_composite(nome.resize((t.p(nome.width), t.p(nome.height)), Image.LANCZOS),
                            (t.x(cx - 746), t.y(topo - 12)))
        d.rectangle([t.x(cx), t.y(topo), t.x(cx + 584), t.y(topo + 115)], fill=CAIXA_AZUL)
        x = t.x(cx + 28)
        numero, _, palavra = texto_da_linha(linha["faltam"]).partition(" ")
        if not numero.isdigit():                    # "em breve", "completo!"
            numero, palavra = "", texto_da_linha(linha["faltam"])
        for trecho, fonte in ((numero and numero + " ", negrito), (palavra, regular)):
            d.text((x, t.y(topo + 86)), trecho, font=fonte, fill=(255, 255, 255, 255), anchor="ls")
            x += d.textlength(trecho, font=fonte)


class Tela:
    """Leva coordenadas do feed para pixels: escala e deslocamento."""

    def __init__(self, k: float, dx: float = 0, dy: float = 0):
        self.k, self.dx, self.dy = k, dx, dy

    def p(self, v: float) -> int:
        return round(v * self.k)

    def x(self, v: float) -> int:
        return round(v * self.k + self.dx)

    def y(self, v: float) -> int:
        return round(v * self.k + self.dy)


def desenhar(festa: int, linhas: list[dict], formato: str = "feed") -> Image.Image:
    """A arte pronta: feed (2160 x 3055, a proporcao do Canva) ou stories
    (2160 x 3840)."""
    stories = formato == "stories"
    base = Image.open(f"{ASSETS}/base-stories.jpg" if stories else f"{ASSETS}/base.jpg").convert("RGB")
    if stories:
        # a arte do stories tem 2700 de largura. O termometro dela e o do feed
        # menor e mais para cima; a lista fica embaixo, em duas colunas
        f = base.width / 2700
        k, ex, ey = 0.783, 1073, 1440        # onde comeca o termometro no stories
        mapa = Tela(k * f, (ex - CAIXA_TERMOMETRO[0] * k) * f, (ey - CAIXA_TERMOMETRO[1] * k) * f)
        lista = Tela(0.8206 * f)
        caixas = [(x / 0.8206, (4082 + i * 126) / 0.8206)
                  for x, n in ((800, 5), (2043, 4)) for i in range(n)]
    else:
        mapa = lista = Tela(base.width / LARGURA_ARTE)
        caixas = [(3166, LISTA_TOPO + i * LISTA_PASSO) for i in range(len(CIDADES))]

    # termometro: por cima do desenhado na arte, no mesmo lugar
    nivel = _termometro(base, festa, mapa)
    img = base.convert("RGBA")
    _etiqueta(img, festa, nivel, mapa, stories)
    _lista(img, linhas, lista, caixas)
    return img.convert("RGB")
