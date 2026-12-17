"""arquivo da lojinha: as vendas do Shopify guardadas para sempre

Revision ID: e4a8c1f6b392
Revises: d7b3f1a9e246
Create Date: 2026-12-16 12:00:00.000000

A lojinha vai ser desativada, e o Shopify so deixa ler os pedidos dos ultimos
60 dias. Tres tabelas novas guardam as vendas para a analise do ano seguinte
(models/lojinha.py). Nascem vazias: quem as enche e o guardar_lojinha.py.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "e4a8c1f6b392"
down_revision = "d7b3f1a9e246"
branch_labels = None
depends_on = None


def _dinheiro(nome: str, nulo: bool = True) -> sa.Column:
    return sa.Column(nome, sa.Numeric(10, 2), nullable=nulo)


def upgrade() -> None:
    op.create_table(
        "lojinha_pedidos",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("shopify_id", sa.String(60), nullable=False, unique=True),
        sa.Column("numero", sa.String(30)),
        sa.Column("criado_em_loja", sa.DateTime(timezone=True), nullable=False),
        sa.Column("cancelado_em", sa.DateTime(timezone=True)),
        sa.Column("motivo_cancelamento", sa.String(40)),
        sa.Column("teste", sa.Boolean(), nullable=False),
        sa.Column("status_pagamento", sa.String(40)),
        sa.Column("status_entrega", sa.String(40)),
        sa.Column("e_venda", sa.Boolean(), nullable=False, index=True),
        sa.Column("ano_campanha", sa.Integer(), nullable=False, index=True),
        sa.Column("canal", sa.String(60)),
        sa.Column("forma_pagamento", sa.String(120)),
        sa.Column("comprador", sa.String(180)),
        sa.Column("email", sa.String(180)),
        sa.Column("telefone", sa.String(40)),
        sa.Column("cidade", sa.String(120)),
        sa.Column("uf", sa.String(10)),
        sa.Column("cupons", sa.String(255)),
        sa.Column("tags", sa.Text()),
        sa.Column("observacao", sa.Text()),
        _dinheiro("subtotal"),
        _dinheiro("descontos"),
        _dinheiro("frete"),
        _dinheiro("estornado"),
        _dinheiro("total_original"),
        _dinheiro("total"),
        sa.Column("bruto", JSONB(), nullable=False),
        sa.Column(
            "guardado_em", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.Column("atualizado_em", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "lojinha_itens",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "pedido_id", sa.Integer(),
            sa.ForeignKey("lojinha_pedidos.id", ondelete="CASCADE"),
            nullable=False, index=True,
        ),
        sa.Column("shopify_id", sa.String(60), nullable=False, unique=True),
        sa.Column("produto", sa.String(255), nullable=False),
        sa.Column("variante", sa.String(255)),
        sa.Column("sku", sa.String(80)),
        sa.Column("tipo_produto", sa.String(120)),
        sa.Column("quantidade", sa.Integer(), nullable=False),
        sa.Column("quantidade_final", sa.Integer(), nullable=False),
        _dinheiro("preco_unitario"),
        _dinheiro("desconto"),
        _dinheiro("total"),
    )
    op.create_table(
        "lojinha_resumo_diario",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("dia", sa.Date(), nullable=False, index=True),
        sa.Column("ano_campanha", sa.Integer(), nullable=False, index=True),
        sa.Column("produto", sa.String(255), nullable=False),
        sa.Column("variante", sa.String(255), nullable=False),
        sa.Column("pedidos", sa.Integer(), nullable=False),
        sa.Column("unidades", sa.Integer(), nullable=False),
        _dinheiro("vendas_brutas", False),
        _dinheiro("descontos", False),
        _dinheiro("devolucoes", False),
        _dinheiro("vendas_liquidas", False),
        sa.UniqueConstraint("dia", "produto", "variante", name="uq_lojinha_resumo_diario"),
    )


def downgrade() -> None:
    op.drop_table("lojinha_resumo_diario")
    op.drop_table("lojinha_itens")
    op.drop_table("lojinha_pedidos")
