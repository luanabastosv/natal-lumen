"""A pagina Ser Feliz: os padrinhos e a retirada do cartao no evento."""

from datetime import datetime

from pydantic import BaseModel


class CriancaDoPadrinho(BaseModel):
    crianca_id: int
    codigo: str
    nome: str
    instituicao: str
    tipo: str  # cesta | festa


class PadrinhoSerFeliz(BaseModel):
    padrinho_id: int
    nome: str
    whatsapp: str | None
    criancas: list[CriancaDoPadrinho]
    cartao_retirado_em: datetime | None
    cartao_retirado_por_nome: str | None


class RetiradaIn(BaseModel):
    edicao_id: int


class ResumoSerFeliz(BaseModel):
    padrinhos: int
    retiraram: int
