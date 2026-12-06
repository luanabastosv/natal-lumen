"""o motivo da falta no check-in

Revision ID: d4f7a2b8c613
Revises: c8d1e5f3a720
Create Date: 2026-12-05 22:00:00.000000

Pedido da coordenacao (05/12/2026): marcar que a crianca faltou passa a pedir
o motivo, e a estrutura ve o motivo na lista dos kits, junto da etiqueta
"Faltou". As faltas ja marcadas ficam sem motivo.
"""
import sqlalchemy as sa
from alembic import op

revision = "d4f7a2b8c613"
down_revision = "c8d1e5f3a720"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("criancas", sa.Column("falta_motivo", sa.Text(), nullable=True))


def downgrade() -> None:
    # A view da Estrelinha depende da coluna.
    op.execute("drop view if exists estrelinha.criancas")
    op.drop_column("criancas", "falta_motivo")
