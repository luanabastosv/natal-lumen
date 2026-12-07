"""feedback lido: o que a coordenacao ainda nao abriu

Revision ID: b3f6a8d2c574
Revises: a7d3e9c41f25
Create Date: 2026-12-07 23:00:00.000000

Cada leitor (coordenacao geral, administracao) marca a resposta como lida ao
abri-la na tela Feedback da equipe. As que faltam viram o numero ao lado do
item no menu.
"""
import sqlalchemy as sa
from alembic import op

revision = "b3f6a8d2c574"
down_revision = "a7d3e9c41f25"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "feedbacks_lidos",
        sa.Column(
            "feedback_id", sa.Integer(),
            sa.ForeignKey("feedbacks_evento.id", ondelete="CASCADE"), primary_key=True,
        ),
        sa.Column(
            "usuario_id", sa.Integer(),
            sa.ForeignKey("usuarios.id", ondelete="CASCADE"), primary_key=True,
        ),
        sa.Column(
            "lido_em", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
    )


def downgrade() -> None:
    # A view da Estrelinha (recriada a cada upgrade) depende da tabela.
    op.execute("drop view if exists estrelinha.feedbacks_lidos")
    op.drop_table("feedbacks_lidos")
