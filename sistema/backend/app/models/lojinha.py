"""Arquivo da lojinha do Shopify: as vendas guardadas aqui para sempre.

A loja vai ser desativada depois de cada campanha, e o Shopify so deixa o app
ler os pedidos dos ultimos 60 dias. Para a analise do ano seguinte (o que
vendeu, que tamanho, em que dia, que cidade), as vendas sao copiadas para tres
tabelas pelo `guardar_lojinha.py` (servicos/lojinha_arquivo.py):

    lojinha_pedidos         um pedido da loja, de qualquer status (pago,
                            expirado, cancelado, teste), com o JSON inteiro
                            que o Shopify devolveu em `bruto`
    lojinha_itens           os produtos de cada pedido
    lojinha_resumo_diario   o relatorio de vendas do Shopify por dia, produto e
                            variante. E o que sobra das campanhas cujos pedidos
                            ja sairam da janela de 60 dias (a de 2025)

E diferente de `recebimentos` com categoria 'lojinha': la entra so o total
pago de cada pedido, para o caixa da edicao. Aqui fica o detalhe para analise.
"""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.tipos import CriadoEm, Dinheiro


class LojinhaPedido(Base):
    """Um pedido da lojinha, como o Shopify mostrava.

    `e_venda` diz se ele conta como venda: pago (ou pago e estornado em
    parte), nao e de teste e nao foi cancelado. E a mesma regra da copia para
    os recebimentos. `total` e o que o cliente pagou no fim, ja sem estorno.
    """

    __tablename__ = "lojinha_pedidos"

    id: Mapped[int] = mapped_column(primary_key=True)
    shopify_id: Mapped[str] = mapped_column(String(60), nullable=False, unique=True)
    numero: Mapped[str | None] = mapped_column(String(30))  # "#1549"
    criado_em_loja: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    cancelado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    motivo_cancelamento: Mapped[str | None] = mapped_column(String(40))
    teste: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status_pagamento: Mapped[str | None] = mapped_column(String(40))
    status_entrega: Mapped[str | None] = mapped_column(String(40))
    e_venda: Mapped[bool] = mapped_column(Boolean, nullable=False, index=True)
    # Ano da campanha: vai de julho a junho (pedido de janeiro e do ano anterior).
    ano_campanha: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    canal: Mapped[str | None] = mapped_column(String(60))
    forma_pagamento: Mapped[str | None] = mapped_column(String(120))
    comprador: Mapped[str | None] = mapped_column(String(180))
    email: Mapped[str | None] = mapped_column(String(180))
    telefone: Mapped[str | None] = mapped_column(String(40))
    cidade: Mapped[str | None] = mapped_column(String(120))
    uf: Mapped[str | None] = mapped_column(String(10))
    cupons: Mapped[str | None] = mapped_column(String(255))
    tags: Mapped[str | None] = mapped_column(Text)
    observacao: Mapped[str | None] = mapped_column(Text)
    subtotal: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    descontos: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    frete: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    estornado: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    total_original: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    total: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    bruto: Mapped[dict] = mapped_column(JSONB, nullable=False)
    guardado_em: Mapped[CriadoEm]
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class LojinhaItem(Base):
    """Um produto de um pedido. `quantidade_final` ja desconta o que foi
    devolvido ou tirado do pedido; `quantidade` e o que foi pedido."""

    __tablename__ = "lojinha_itens"

    id: Mapped[int] = mapped_column(primary_key=True)
    pedido_id: Mapped[int] = mapped_column(
        ForeignKey("lojinha_pedidos.id", ondelete="CASCADE"), nullable=False, index=True
    )
    shopify_id: Mapped[str] = mapped_column(String(60), nullable=False, unique=True)
    produto: Mapped[str] = mapped_column(String(255), nullable=False)
    variante: Mapped[str | None] = mapped_column(String(255))
    sku: Mapped[str | None] = mapped_column(String(80))
    tipo_produto: Mapped[str | None] = mapped_column(String(120))
    quantidade: Mapped[int] = mapped_column(Integer, nullable=False)
    quantidade_final: Mapped[int] = mapped_column(Integer, nullable=False)
    preco_unitario: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    desconto: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    total: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))


class LojinhaResumoDiario(Base):
    """Uma linha do relatorio de vendas do Shopify: um dia, um produto, uma
    variante. Mesmos numeros da tela de Analises da loja (vendas liquidas ja
    sem descontos e devolucoes). Variante vazia vira ''."""

    __tablename__ = "lojinha_resumo_diario"
    __table_args__ = (
        UniqueConstraint("dia", "produto", "variante", name="uq_lojinha_resumo_diario"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    dia: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    ano_campanha: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    produto: Mapped[str] = mapped_column(String(255), nullable=False)
    variante: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    pedidos: Mapped[int] = mapped_column(Integer, nullable=False)
    unidades: Mapped[int] = mapped_column(Integer, nullable=False)
    vendas_brutas: Mapped[Dinheiro]
    descontos: Mapped[Dinheiro]
    devolucoes: Mapped[Dinheiro]
    vendas_liquidas: Mapped[Dinheiro]
