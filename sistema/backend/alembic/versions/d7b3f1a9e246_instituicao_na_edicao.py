"""instituicao na edicao: cada edicao com as suas instituicoes

Revision ID: d7b3f1a9e246
Revises: c5a9e2f7b183
Create Date: 2026-12-08 00:30:00.000000

O cadastro da instituicao continua da cidade. Nasce edicao_instituicoes, que
diz em quais edicoes ela entra: a lista do Natal Lumen dos adolescentes deixa
de mostrar as instituicoes do Natal Lumen de Fortaleza zeradas, e elas
aparecem como sugestao ao cadastrar.

Ja entram as que tem crianca, dia marcado ou monitor/comissario atribuido em
cada edicao.
"""
import sqlalchemy as sa
from alembic import op

revision = "d7b3f1a9e246"
down_revision = "c5a9e2f7b183"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "edicao_instituicoes",
        sa.Column(
            "edicao_id", sa.Integer(),
            sa.ForeignKey("edicoes.id", ondelete="CASCADE"), primary_key=True,
        ),
        sa.Column(
            "instituicao_id", sa.Integer(),
            sa.ForeignKey("instituicoes.id", ondelete="CASCADE"), primary_key=True,
        ),
        sa.Column(
            "criado_em", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
    )
    op.create_index(
        "ix_edicao_instituicoes_instituicao_id", "edicao_instituicoes", ["instituicao_id"]
    )
    op.execute(
        """
        INSERT INTO edicao_instituicoes (edicao_id, instituicao_id)
        SELECT edicao_id, instituicao_id FROM criancas
        UNION
        SELECT edicao_id, instituicao_id FROM instituicao_dia
        UNION
        SELECT ue.edicao_id, ui.instituicao_id
        FROM usuario_instituicao ui
        JOIN usuario_edicao ue ON ue.id = ui.usuario_edicao_id
        WHERE ui.ativo
        ON CONFLICT DO NOTHING
        """
    )


def downgrade() -> None:
    op.execute("drop view if exists estrelinha.edicao_instituicoes")
    op.drop_index("ix_edicao_instituicoes_instituicao_id", table_name="edicao_instituicoes")
    op.drop_table("edicao_instituicoes")
