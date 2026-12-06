"""Credenciamento do evento: quem leu o QR Code da entrada e fez o check-in."""

from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.tipos import CriadoEm


class Visitante(Base):
    """Uma pessoa que fez o check-in no evento pelo QR Code da entrada.

    A tabela guarda os dois grupos do credenciamento: VOLUNTARIOS (quem disse
    que e membro ativo da Obra Lumen) e VISITANTES (quem disse que nao). O
    nome da tabela ficou "visitantes" porque nasceu antes, com o QR das fotos.

    E da edicao, e nao do dia: o QR Code da entrada e um so para os dois dias.
    Um WhatsApp e uma pessoa por edicao; quem faz o check-in de novo (no outro
    dia, ou porque errou um dado) atualiza a linha, e `checkin_em` passa a ser
    o ultimo check-in. `criado_em` continua o primeiro. Os DIAS em que a
    pessoa veio ficam em `VisitanteDia`, uma linha por dia.

    `nascimento`, `voluntario` e `consentimento_em` sao nulos so nas linhas
    antigas, de quando o QR das fotos pedia nome e celular.
    """

    __tablename__ = "visitantes"
    __table_args__ = (
        UniqueConstraint("edicao_id", "celular", name="uq_visitantes_edicao_celular"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    edicao_id: Mapped[int] = mapped_column(
        ForeignKey("edicoes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    nome: Mapped[str] = mapped_column(String(160), nullable=False)
    # O WhatsApp, so os digitos, com DDD: "85988887777".
    celular: Mapped[str] = mapped_column(String(11), nullable=False)
    nascimento: Mapped[date | None] = mapped_column(Date)
    # Membro ativo da Obra Lumen: True = voluntario, False = visitante.
    voluntario: Mapped[bool | None] = mapped_column(Boolean)
    # Quando a pessoa marcou o aceite da LGPD (no ultimo check-in).
    consentimento_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    checkin_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    criado_em: Mapped[CriadoEm]


class VisitanteDia(Base):
    """Um dia em que a pessoa fez o check-in: e o que separa sabado e domingo.

    Quem vem nos dois dias le o mesmo QR Code duas vezes: continua uma pessoa
    so (uma linha em `visitantes`) e ganha duas linhas aqui. Ler de novo no
    mesmo dia nao cria outra. `data` e o dia no fuso do evento; `checkin_em`
    e o primeiro check-in daquele dia.
    """

    __tablename__ = "visitante_dias"
    __table_args__ = (UniqueConstraint("visitante_id", "data", name="uq_visitante_dias"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    visitante_id: Mapped[int] = mapped_column(
        ForeignKey("visitantes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    data: Mapped[date] = mapped_column(Date, nullable=False)
    checkin_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
