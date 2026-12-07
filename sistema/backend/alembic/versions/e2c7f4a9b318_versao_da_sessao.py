"""trocar a senha derruba as sessoes abertas

Revision ID: e2c7f4a9b318
Revises: d4f7a2b8c613
Create Date: 2026-12-07 15:00:00.000000

Achado da auditoria de 07/12/2026: definir uma senha nova nao encerrava as
sessoes ja abertas. Um cookie copiado continuava entrando depois da troca, e a
renovacao automatica o mantinha vivo indefinidamente. Agora cada token leva a
`versao_sessao` do usuario, e definir a senha soma 1 — os tokens antigos
deixam de bater.

Os tokens que ja existem nao tem a versao; sao lidos como 0, o mesmo valor
que todo usuario recebe aqui. Ninguem e deslogado pela publicacao.
"""
import sqlalchemy as sa
from alembic import op

revision = "e2c7f4a9b318"
down_revision = "d4f7a2b8c613"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "usuarios",
        sa.Column("versao_sessao", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )


def downgrade() -> None:
    # A view da Estrelinha (recriada a cada upgrade) depende das colunas.
    op.execute("drop view if exists estrelinha.usuarios")
    op.drop_column("usuarios", "versao_sessao")
