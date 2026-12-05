"""Saida da tela de envio de cartoes: o lembrete do evento, por dia."""

from datetime import date, datetime

from typing import Literal

from pydantic import BaseModel


class CartaoDoLembrete(BaseModel):
    """Uma crianca apadrinhada, e o cartao que ela escreveu para ESTE padrinho.

    Uma linha por apadrinhamento, e nao por crianca: quem deu cesta e festa da
    mesma crianca recebe os dois cartoes, porque ela escreve um para cada.
    """

    apadrinhamento_id: int
    crianca_id: int
    crianca_codigo: str
    crianca_nome: str
    instituicao_id: int
    instituicao: str
    tipo: str
    # Nulo = o cartao ainda nao subiu. E o que deixa o padrinho em progresso.
    cartao_id: int | None = None
    # A coordenacao da monitoria ja conferiu este cartao (ok ou nao enviar).
    conferido: bool = False
    # A coordenacao da monitoria sinalizou este cartao na conferencia.
    nao_enviar: bool = False
    nao_enviar_motivo: str | None = None


class LembretePadrinho(BaseModel):
    """O lembrete de UM padrinho para UM dia do evento."""

    padrinho_id: int
    padrinho_nome: str
    whatsapp: str | None = None
    # O numero cadastrado tem cara de telefone. Sem isto o lembrete nao tem
    # para onde ir, mesmo com todos os cartoes na mao.
    whatsapp_valido: bool
    cartoes: list[CartaoDoLembrete]
    faltam: int
    # pronto        todos os cartoes subiram e ha WhatsApp: pode sair
    # sem_whatsapp  os cartoes estao todos aqui, falta o numero
    # em_progresso  ainda falta cartao subir
    # numero_repetido  outro padrinho da edicao tem o mesmo WhatsApp: nao sai
    #               ate sobrar um cadastro so no numero (ver mesmo_numero)
    # a_conferir    os cartoes subiram, mas algum ainda nao foi conferido
    # nao_enviar    algum cartao foi sinalizado na conferencia: nao sai
    situacao: str
    # Em quantos OUTROS dias este padrinho tambem tem lembrete. E o que a tela
    # usa para avisar que ele vai receber mais de uma mensagem.
    outros_dias: int = 0
    # Os OUTROS padrinhos da edicao com o mesmo WhatsApp.
    mesmo_numero: list[str] = []
    # Quando o convite deste dia saiu para o padrinho (o teste nao conta).
    # Preenchido = nao sai de novo pelo envio em lote.
    enviado_em: datetime | None = None
    # Por onde o convite saiu: "botconversa" ou "manychat".
    enviado_por: str | None = None
    # O erro da ultima tentativa, quando ela falhou e nenhuma deu certo.
    erro_envio: str | None = None


class DiaLembretes(BaseModel):
    # Nulos no grupo das criancas cuja instituicao ainda nao tem dia: o
    # lembrete delas nao tem o que dizer, e nao sai ate o dia ser definido.
    dia_id: int | None = None
    data: date | None = None
    descricao: str | None = None
    padrinhos: list[LembretePadrinho]
    # O BotConversa esta configurado no servidor: o botao de envio funciona.
    disparo_ligado: bool = False
    # Os canais configurados no servidor, na ordem em que a tela os oferece.
    canais: list[str] = []
    # O envio em lote aos padrinhos de verdade. So na producao: no computador
    # de testes a base e uma copia com os telefones reais, e um clique ali
    # mandaria o convite a todo mundo. O teste para o proprio numero vale em
    # qualquer lugar.
    envio_em_lote: bool = False


class PedidoEnvio(BaseModel):
    edicao_id: int
    dia_id: int
    # Os padrinhos deste pedido. A tela manda em pedacos pequenos, para mostrar
    # o andamento e nao estourar o tempo de uma requisicao so.
    padrinho_ids: list[int]
    # Por onde a leva sai. O ManyChat e o segundo numero, com cota propria.
    canal: Literal["botconversa", "manychat"] = "botconversa"


class FalhaEnvio(BaseModel):
    padrinho_id: int
    padrinho_nome: str
    erro: str


class ResultadoEnvio(BaseModel):
    enviados: list[int]
    falhas: list[FalhaEnvio]
    # Ja tinham recebido, ou deixaram de estar prontos desde que a tela
    # carregou (um cartao trocado, o numero apagado).
    pulados: list[int]


class PedidoTeste(BaseModel):
    edicao_id: int
    dia_id: int
    padrinho_id: int
    # O numero de quem testa. O convite vai para ELE, com o nome, o dia e os
    # cartoes deste padrinho; o padrinho nao recebe nada.
    telefone: str
    canal: Literal["botconversa", "manychat"] = "botconversa"
