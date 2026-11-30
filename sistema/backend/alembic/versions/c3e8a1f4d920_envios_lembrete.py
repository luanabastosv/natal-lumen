"""envios do convite do evento

Revision ID: c3e8a1f4d920
Revises: b7d4e19a2c58
Create Date: 2026-11-30 19:30:00.000000

O convite da semana do evento ("Convite - Padrinhos") sai pelo BotConversa,
um por padrinho e por dia. Cada tentativa fica registrada, a que falhou
tambem, para a tela saber quem ja recebeu e quem precisa de outra tentativa.
"""
import sqlalchemy as sa
from alembic import op

revision = "c3e8a1f4d920"
down_revision = "b7d4e19a2c58"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "envios_lembrete",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("padrinho_id", sa.Integer(), nullable=False),
        sa.Column("dia_evento_id", sa.Integer(), nullable=False),
        sa.Column("telefone", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("erro", sa.Text(), nullable=True),
        sa.Column("contato_id", sa.String(length=40), nullable=True),
        sa.Column("teste", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "criado_em", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("enviado_por", sa.Integer(), nullable=True),
        sa.CheckConstraint("status IN ('enviado', 'falhou')", name="ck_envios_lembrete_status"),
        sa.ForeignKeyConstraint(["padrinho_id"], ["padrinhos.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["dia_evento_id"], ["dias_evento.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["enviado_por"], ["usuarios.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_envios_lembrete_padrinho_id", "envios_lembrete", ["padrinho_id"])
    op.create_index("ix_envios_lembrete_dia_evento_id", "envios_lembrete", ["dia_evento_id"])


def downgrade() -> None:
    op.drop_index("ix_envios_lembrete_dia_evento_id", table_name="envios_lembrete")
    op.drop_index("ix_envios_lembrete_padrinho_id", table_name="envios_lembrete")
    op.drop_table("envios_lembrete")
