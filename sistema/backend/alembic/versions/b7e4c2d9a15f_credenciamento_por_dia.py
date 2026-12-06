"""credenciamento por dia: sabado e domingo separados

Revision ID: b7e4c2d9a15f
Revises: f4b8d2a6c913
Create Date: 2026-12-05 20:00:00.000000

O QR Code da entrada e um so para os dois dias, e o credenciamento guardava
uma linha por pessoa: quem voltasse no domingo apagava o check-in do sabado.
Nasce `visitante_dias`, uma linha por pessoa por dia.

Quem ja fez o check-in ate aqui vai para o PRIMEIRO dia do evento da edicao
(em 2026, o sabado 05/12): foi o pedido da coordenacao, e este deploy e feito
no sabado, antes do domingo. Edicao sem dia cadastrado usa a data do check-in.
"""
import sqlalchemy as sa
from alembic import op

revision = "b7e4c2d9a15f"
down_revision = "f4b8d2a6c913"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "visitante_dias",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "visitante_id",
            sa.Integer(),
            sa.ForeignKey("visitantes.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("data", sa.Date(), nullable=False),
        sa.Column("checkin_em", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("visitante_id", "data", name="uq_visitante_dias"),
    )
    op.create_index("ix_visitante_dias_visitante_id", "visitante_dias", ["visitante_id"])
    op.execute(
        """
        INSERT INTO visitante_dias (visitante_id, data, checkin_em)
        SELECT v.id,
               COALESCE(
                 (SELECT min(d.data) FROM dias_evento d WHERE d.edicao_id = v.edicao_id),
                 (COALESCE(v.checkin_em, v.criado_em) AT TIME ZONE 'America/Fortaleza')::date
               ),
               COALESCE(v.checkin_em, v.criado_em)
        FROM visitantes v
        """
    )


def downgrade() -> None:
    op.drop_index("ix_visitante_dias_visitante_id", table_name="visitante_dias")
    op.drop_table("visitante_dias")
