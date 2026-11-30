"""A imagem do convite: os cartoes das criancas de um padrinho num dia, juntos.

O padrinho toca em "Abrir meu cartao!" e recebe UMA imagem, com todos os
cartoes que as criancas dele escreveram para aquele dia (um, dois, tres...).
Uma so porque o fluxo do BotConversa manda um arquivo por toque.

A imagem sai por um link publico (o BotConversa precisa baixa-la), entao o
link leva uma assinatura: so quem tem o link abre, e ninguem chega na imagem
de outro padrinho trocando um numero na URL. A assinatura e um HMAC com o
segredo do servidor, sem nada gravado na base: a imagem e montada na hora,
com os cartoes que estiverem subidos naquele momento.
"""

import hashlib
import hmac

import cv2
import numpy as np

from app.config import config

# Altura de cada cartao na montagem. A foto original tem uns 2000 px; o
# WhatsApp recomprime tudo, e 1400 ainda deixa a letra da crianca legivel no
# celular com zoom.
ALTURA = 1400
MARGEM = 40
FUNDO = (245, 240, 236)  # creme claro, em BGR: o papel do cartao destaca nele


def assinatura(padrinho_id: int, dia_id: int) -> str:
    mensagem = f"convite:{padrinho_id}:{dia_id}".encode()
    return hmac.new(config.jwt_secret.encode(), mensagem, hashlib.sha256).hexdigest()[:32]


def nome_do_arquivo(padrinho_id: int, dia_id: int) -> str:
    """O fim do link. Termina em .jpg porque o BotConversa so baixa link que
    termina na extensao do arquivo."""
    return f"{padrinho_id}-{dia_id}-{assinatura(padrinho_id, dia_id)}.jpg"


def ler_nome(nome: str) -> tuple[int, int] | None:
    """(padrinho_id, dia_id) de um nome de arquivo valido; None se nao e."""
    if not nome.endswith(".jpg"):
        return None
    partes = nome[: -len(".jpg")].split("-")
    if len(partes) != 3 or not partes[0].isdigit() or not partes[1].isdigit():
        return None
    padrinho_id, dia_id = int(partes[0]), int(partes[1])
    if not hmac.compare_digest(partes[2], assinatura(padrinho_id, dia_id)):
        return None
    return padrinho_id, dia_id


def _na_altura(imagem: np.ndarray) -> np.ndarray:
    largura = max(1, int(imagem.shape[1] * ALTURA / imagem.shape[0]))
    return cv2.resize(imagem, (largura, ALTURA), interpolation=cv2.INTER_AREA)


def montar(caminhos: list[str]) -> bytes:
    """JPEG com os cartoes lado a lado, dois por linha.

    Dois por linha, e nao todos numa fileira: tres cartoes em pe numa linha
    so ficariam miudos na tela do celular. Arquivo ilegivel fica de fora em vez
    de derrubar a imagem inteira; se nenhum der para ler, ValueError.
    """
    imagens = []
    for caminho in caminhos:
        imagem = cv2.imread(caminho)
        if imagem is not None:
            imagens.append(_na_altura(imagem))
    if not imagens:
        raise ValueError("Nenhum cartao legivel.")

    colunas = 1 if len(imagens) == 1 else 2
    linhas = [imagens[i : i + colunas] for i in range(0, len(imagens), colunas)]
    largura_linha = max(sum(im.shape[1] for im in linha) for linha in linhas)
    largura = largura_linha + MARGEM * (colunas + 1)
    altura = ALTURA * len(linhas) + MARGEM * (len(linhas) + 1)

    tela = np.full((altura, largura, 3), FUNDO, dtype=np.uint8)
    y = MARGEM
    for linha in linhas:
        # Linha com um cartao so (o ultimo de um numero impar) fica centrada.
        ocupado = sum(im.shape[1] for im in linha) + MARGEM * (len(linha) - 1)
        x = (largura - ocupado) // 2
        for im in linha:
            tela[y : y + ALTURA, x : x + im.shape[1]] = im
            x += im.shape[1] + MARGEM
        y += ALTURA + MARGEM

    # Teto de largura: o WhatsApp aceita ate 5 MB, e uma montagem de quatro
    # cartoes a 1400 px passaria disso.
    if tela.shape[1] > 2400:
        escala = 2400 / tela.shape[1]
        tela = cv2.resize(
            tela, (2400, int(tela.shape[0] * escala)), interpolation=cv2.INTER_AREA
        )

    ok, buffer = cv2.imencode(".jpg", tela, [cv2.IMWRITE_JPEG_QUALITY, 85])
    if not ok:
        raise ValueError("Nao consegui gerar a imagem.")
    return buffer.tobytes()
