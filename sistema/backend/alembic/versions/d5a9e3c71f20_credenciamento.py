"""credenciamento

Revision ID: d5a9e3c71f20
Revises: c3e8a1f4d920
Create Date: 2026-11-30 12:00:00.000000

O QR Code do evento virou dois: o da ENTRADA (credenciamento) pede nome,
nascimento, WhatsApp, se a pessoa e membro ativo da Obra Lumen e o aceite da
LGPD; o das FOTOS so agradece e entrega o link. Os dados do credenciamento
moram na tabela que ja existia, a dos visitantes.
"""
import sqlalchemy as sa
from alembic import op

revision = "d5a9e3c71f20"
down_revision = "c3e8a1f4d920"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("visitantes", sa.Column("nascimento", sa.Date(), nullable=True))
    op.add_column("visitantes", sa.Column("voluntario", sa.Boolean(), nullable=True))
    op.add_column(
        "visitantes", sa.Column("consentimento_em", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("visitantes", sa.Column("checkin_em", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("visitantes", "checkin_em")
    op.drop_column("visitantes", "consentimento_em")
    op.drop_column("visitantes", "voluntario")
    op.drop_column("visitantes", "nascimento")
