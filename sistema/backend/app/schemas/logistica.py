"""Entrada e saida de kits e check-in.

As compras viraram as SAIDAS do financeiro e moram em schemas/financeiro.py.
"""

from datetime import date, datetime

from pydantic import BaseModel, Field, field_validator


class KitOut(BaseModel):
    id: int | None
    crianca_id: int
    # O que a equipe de estrutura precisa TER NA MAO para montar: o codigo e o
    # nome para achar a crianca na pilha, a instituicao para separar as caixas,
    # e idade e sexo porque e por eles que se escolhe o presente.
    crianca_codigo: str
    crianca_nome: str
    idade: int
    sexo: str
    instituicao_id: int
    instituicao: str
    dia_evento: date | None
    dia_evento_descricao: str | None = None
    status: str
    montado_em: datetime | None
    # Os nomes, e nao os ids: a coluna da lista mostra quem, e a equipe de
    # estrutura nao tem permissao de abrir a lista de usuarios.
    montado_por: str | None = None
    conferido_em: datetime | None = None
    conferido_por: str | None = None
    # Kit de quem desistiu nao deve ser montado. Vem para a lista em vez de ser
    # filtrado fora: some-lo faria a conta da equipe nao bater com a lista
    # impressa, e ninguem entenderia por que faltam tres caixas.
    desistiu_em: datetime | None
    # Se a crianca ja chegou ao evento: depois do dia, e o que diz se o kit
    # montado foi entregue ou ficou na pilha.
    checkin_em: datetime | None = None
    # Ou entao faltou: o kit dela fica na pilha.
    falta_em: datetime | None = None
    # E por que faltou, como o monitor escreveu.
    falta_motivo: str | None = None
    observacoes: str | None


class InstituicaoKits(BaseModel):
    """Uma aba da tela de kits: a instituicao e o que falta montar nela."""

    instituicao_id: int
    instituicao: str
    sigla: str | None
    total: int
    montados: int
    # Contadas a parte: elas entram no total (a lista as mostra), mas nao sao
    # trabalho — a equipe precisa saber que aquelas nao viram caixa.
    desistentes: int
    # O dia em que a instituicao vai ao evento, para a etiqueta dentro da aba.
    dia_evento: date | None = None
    dia_evento_descricao: str | None = None


class PerfilKits(BaseModel):
    """Quantas criancas de uma idade e um sexo numa instituicao: "3 F de 4 anos".

    E a conta da compra dos presentes, que se escolhem por idade e sexo.
    """

    instituicao_id: int
    instituicao: str
    idade: int
    sexo: str
    quantidade: int


class PaginaKits(BaseModel):
    total: int
    pagina: int
    por_pagina: int
    itens: list[KitOut]
    # Quantas em cada estado, para a equipe saber onde esta.
    resumo: dict[str, int]


class KitMudar(BaseModel):
    criancas: list[int] = Field(min_length=1)
    status: str = Field(pattern="^(pendente|montado)$")
    observacoes: str | None = None


class MontagemOut(BaseModel):
    """Quem montou e quem conferiu os kits de uma instituicao."""

    montado_por: str | None = None
    conferido_por: str | None = None
    # Quantas caixas a escola tem (sem as desistentes): e o que o "salvar"
    # vai marcar, e a janela diz antes.
    kits: int


class MontagemIn(BaseModel):
    edicao_id: int
    instituicao_id: int
    # Vazio = ainda nao montado / nao conferido.
    montado_por: str | None = Field(default=None, max_length=120)
    conferido_por: str | None = Field(default=None, max_length=120)


class KitConferir(BaseModel):
    criancas: list[int] = Field(min_length=1)


class CheckinIn(BaseModel):
    # O QR do cracha traz edicao e codigo; digitado, so o codigo.
    codigo: str = Field(min_length=1, max_length=40)
    edicao_id: int


class DiaCheckin(BaseModel):
    data: date
    descricao: str | None = None


class CheckinDesfazer(BaseModel):
    crianca_id: int
    edicao_id: int


class CheckinFalta(CheckinDesfazer):
    """Marcar a falta pede o motivo: a estrutura precisa saber por que o kit
    ficou na pilha. Marcar de novo so troca o motivo."""

    motivo: str = Field(max_length=500)

    @field_validator("motivo")
    @classmethod
    def _motivo(cls, v: str) -> str:
        v = " ".join(v.split())
        if len(v) < 3:
            raise ValueError("Escreva por que a crianca faltou.")
        return v


class CheckinAberto(BaseModel):
    """Se o check-in desta edicao esta aberto hoje, e quando ele abre."""

    aberto: bool
    # O dia de hoje no fuso de Sao Paulo, que e o que vale para o evento.
    hoje: date
    # Os dias do evento da edicao, para a tela dizer quando o check-in abre.
    dias: list[DiaCheckin]
    # Aberto so porque quem pergunta e a administracao geral, que entra em
    # qualquer dia (para testar e acompanhar). A tela avisa que e fora do dia.
    fora_do_dia: bool = False


class CheckinLinha(BaseModel):
    """Uma crianca na lista de check-in do monitor.

    So o que se le de relance no onibus: codigo, nome e se ja confirmou. Kit e
    padrinho nao entram — nao sao assunto da monitoria.
    """

    crianca_id: int
    codigo: str
    nome: str
    instituicao_id: int
    instituicao: str
    checkin_em: datetime | None
    # Marcada como "faltou": nao foi ao evento.
    falta_em: datetime | None = None
    falta_motivo: str | None = None
    # O dia do evento da crianca: a etiqueta do dia em cada aba.
    dia_evento: date | None = None
    dia_evento_descricao: str | None = None
    # Os cuidados que a autorizacao avisa, numa frase (nulo = nada). O monitor
    # e quem recebe a crianca no dia: e para ele que o aviso mais importa.
    cuidados: str | None = None
    # A lista nao traz mais quem desistiu (desde 05/12/2026: quem nao vem nao
    # tem presenca a conferir). O campo fica, sempre nulo, para a tela antiga.
    desistiu_em: datetime | None


class CheckoutAberto(BaseModel):
    """Se o checkout (a volta para casa) ja abriu."""

    aberto: bool
    hoje: date
    # A hora em que abre no dia do evento, "15:30".
    abre_as: str
    dias: list[DiaCheckin]
    # Aberto so porque e a administracao geral (ou o .env de teste).
    fora_do_horario: bool = False


class CheckoutLinha(BaseModel):
    """Uma crianca na lista do checkout: so quem fez check-in."""

    crianca_id: int
    codigo: str
    nome: str
    instituicao_id: int
    instituicao: str
    checkin_em: datetime | None
    # Foi para casa. Nulo = ainda nao conferida na saida.
    saida_em: datetime | None = None
    # O dia do evento da crianca: a etiqueta do dia em cada aba.
    dia_evento: date | None = None
    dia_evento_descricao: str | None = None


class ResumoDoDia(BaseModel):
    """Os numeros do dia do evento para o painel: quantas fizeram check-in
    (a caminho do evento, o check-in e feito no onibus), quantas faltaram e
    quantas ja foram para casa. No alcance de quem pergunta."""

    criancas: int
    checkin: int
    faltas: int
    saidas: int
    # O dia contado: o de hoje, ou (fora dos dias) o do ultimo check-in.
    dia_data: date | None = None
    dia_descricao: str | None = None
    hoje: bool = False


class DiaEncerrado(BaseModel):
    """O fechamento de um dia do evento que ja passou. Quem ficou sem marca
    nenhuma conta como faltante: nao foi."""

    dia_data: date
    dia_descricao: str | None = None
    criancas: int
    foram: int
    faltaram: int


class CheckinOut(BaseModel):
    crianca_id: int
    nome: str
    idade: int
    instituicao: str
    dia_evento: date | None
    dia_evento_descricao: str | None = None
    ja_tinha_checkin: bool
    checkin_em: datetime
    # Nulo = quem fez o check-in nao monta kit, e nao recebe o estado dele.
    kit_status: str | None = None
    # Avisos para quem esta na porta: dia errado, sem padrinho, etc.
    avisos: list[str]
