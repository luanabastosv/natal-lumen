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
from PIL import Image, ImageDraw, ImageFilter, ImageFont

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


def _sem_linha(rgb: np.ndarray, alfa: np.ndarray) -> np.ndarray:
    """Apaga a linha do meio do termometro: no trecho reto entra o papel ao
    lado; nas duas pontas, os arcos sao redesenhados acompanhando a curva."""
    alto, largo = alfa.shape
    meio = largo // 2
    faixa = range(meio - 48, meio + 48)
    peso = np.clip((48 - np.abs(np.arange(largo) - meio)) / 12, 0, 1)[None, :, None]
    saida = rgb * (1 - peso) + np.roll(rgb, -100, axis=1) * peso

    def arco(x, de_baixo):   # linha onde comeca o arco de dentro, na coluna x
        escuro = np.where((rgb[:, x].mean(1) < 150) & (alfa[:, x] > 200))[0]
        riscos = np.split(escuro, np.where(np.diff(escuro) > 3)[0] + 1)
        return riscos[-2].mean() if de_baixo else riscos[1].mean()

    vizinhas = [x for d in range(60, 160, 10) for x in (meio - d, meio + d)]
    ref = meio - 60
    for de_baixo in (False, True):
        curva = np.polyfit(vizinhas, [arco(x, de_baixo) for x in vizinhas], 2)
        # a ponta inteira (os dois arcos), da borda ate um pouco depois do arco de dentro
        fim = int(arco(ref, de_baixo))
        linhas = np.arange(fim - 45, alto) if de_baixo else np.arange(0, fim + 45)
        for x in faixa:
            desvio = np.polyval(curva, x) - np.polyval(curva, ref)
            nova = np.stack([np.interp(linhas - desvio, np.arange(alto), rgb[:, ref, c]) for c in range(3)], 1)
            w = peso[0, x, 0]
            saida[linhas, x] = rgb[linhas, x] * (1 - w) + nova * w
    return saida


def _termometro(base: Image.Image, festa: int, f: float) -> float:
    """Cola o termometro do outro sorrisometro, sem a linha do meio, cheio de
    amarelo do mesmo jeito. Devolve o nivel, em coordenadas da arte."""
    arr = np.array(Image.open(f"{sorrisometro.ASSETS}/barra.png").convert("RGBA")).astype(np.float32)
    rgb = arr[..., :3].copy()
    alto, largo = arr.shape[:2]

    rgb = _sem_linha(rgb, arr[..., 3])

    # miolo: as duas faixas do outro, emendadas por cima de onde era a linha
    m = np.maximum(*(sorrisometro.mascara(f"{sorrisometro.ASSETS}/faixa_{n}.png") for n in ("festa", "cesta")))
    junta = Image.fromarray((m * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(41)).filter(ImageFilter.MinFilter(41))
    ponte = np.abs(np.arange(largo) - largo // 2) < 60
    m[:, ponte] = np.array(junta).astype(np.float32)[:, ponte] / 255

    y = sorrisometro.nivel(m, festa, TOTAL)
    if festa > 0:
        sorrisometro.preencher_amarelo(rgb, m, y, 1.0)
    arr[..., :3] = rgb

    x0, y0, x1, y1 = CAIXA_TERMOMETRO
    barra = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGBA")
    barra = barra.resize((round((x1 - x0) * f), round((y1 - y0) * f)), Image.LANCZOS)
    base.paste(barra, (round(x0 * f), round(y0 * f)), barra)
    return y0 + y * (y1 - y0) / alto


# A etiqueta sobe com a barra e muda de jeito para nao cobrir o mapa nem o
# titulo da lista. Alturas na arte (o nivel sobe quando o numero cresce):
NIVEL_ESTRELAS = 3665   # dai para cima, a etiqueta larga cobriria Joao Pessoa e Natal
NIVEL_DIREITA = 3375    # dai para cima, o lado direito ja esta livre do titulo


def _etiqueta(img: Image.Image, festa: int, nivel: float, f: float) -> None:
    """O papel com o numero e o traco no nivel.

    Embaixo fica a esquerda. Quando chega na altura das estrelas, encolhe para
    caber entre elas e o termometro; passando o titulo da lista, vai para o
    lado direito (espelhado).
    """
    p = lambda v: round(v * f)
    direita = nivel <= NIVEL_DIREITA
    estreita = not direita and nivel <= NIVEL_ESTRELAS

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

    etq = etq.resize((p(dir_ - esq), p(alto)), Image.LANCZOS)
    img.alpha_composite(etq, (p(esq), p(nivel - 15 - alto / 2)))
    d = ImageDraw.Draw(img)
    d.line([(p(traco[0]), p(nivel)), (p(traco[1]), p(nivel))], fill=NAVY, width=p(30))
    for x in traco:
        d.ellipse([p(x - 15), p(nivel - 15), p(x + 15), p(nivel + 15)], fill=NAVY)
    # a fonte e o negrito (contorno da mesma cor) do outro sorrisometro
    fonte = ImageFont.truetype(NUMERO, p(tamanho))
    d.text((p(numero_x), p(nivel - 8)), str(festa), font=fonte, fill=NAVY, anchor="mm",
           stroke_width=max(1, round(p(tamanho) * 0.015)), stroke_fill=NAVY)


def desenhar(festa: int, linhas: list[dict], largura: int = 2160) -> Image.Image:
    """A arte pronta, na proporcao do Canva. `largura` em pixels."""
    base = Image.open(f"{ASSETS}/base.jpg").convert("RGB")
    f = base.width / LARGURA_ARTE
    p = lambda v: round(v * f)

    # termometro: por cima do desenhado na arte, no mesmo lugar
    nivel = _termometro(base, festa, f)
    img = base.convert("RGBA")

    _etiqueta(img, festa, nivel, f)

    d = ImageDraw.Draw(img)
    # lista das cidades
    negrito = ImageFont.truetype(LISTA_NUMERO, p(82))
    regular = ImageFont.truetype(LISTA_PALAVRA, p(82))
    for i, (linha, (_, _, recorte)) in enumerate(zip(linhas, CIDADES)):
        topo = LISTA_TOPO + i * LISTA_PASSO
        nome = Image.open(f"{ASSETS}/linha-{recorte}.png").convert("RGBA")
        img.alpha_composite(nome.resize((p(nome.width), p(nome.height)), Image.LANCZOS), (p(2420), p(topo - 12)))
        d.rectangle([p(3166), p(topo), p(3750), p(topo + 115)], fill=CAIXA_AZUL)
        x = p(3194)
        numero, _, palavra = texto_da_linha(linha["faltam"]).partition(" ")
        if not numero.isdigit():                    # "em breve", "completo!"
            numero, palavra = "", texto_da_linha(linha["faltam"])
        for trecho, fonte in ((numero and numero + " ", negrito), (palavra, regular)):
            d.text((x, p(topo + 86)), trecho, font=fonte, fill=(255, 255, 255, 255), anchor="ls")
            x += d.textlength(trecho, font=fonte)

    img = img.convert("RGB")
    if largura != img.width:
        img = img.resize((largura, round(img.height * largura / img.width)), Image.LANCZOS)
    return img
