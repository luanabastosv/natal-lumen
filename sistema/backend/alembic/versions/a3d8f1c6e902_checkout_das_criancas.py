"""checkout: a crianca foi para casa

Revision ID: a3d8f1c6e902
Revises: e7a4c2d9b315
Create Date: 2026-12-05 03:00:00.000000

Na volta do evento a monitoria confere, uma a uma, que cada crianca que fez
check-in esta indo para casa. Fica em `criancas`: quando e por quem.
Usa a mesma permissao do check-in (`fazer_checkin`).
"""
import sqlalchemy as sa
from alembic import op

revision = "a3d8f1c6e902"
down_revision = "e7a4c2d9b315"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("criancas", sa.Column("saida_em", sa.DateTime(timezone=True), nullable=True))
    op.add_column("criancas", sa.Column("saida_por", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "criancas_saida_por_fkey", "criancas", "usuarios", ["saida_por"], ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("criancas_saida_por_fkey", "criancas", type_="foreignkey")
    op.drop_column("criancas", "saida_por")
    op.drop_column("criancas", "saida_em")
