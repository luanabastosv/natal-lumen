"""evento finalizado: so o painel para a equipe, feedback e o apadrinhamento online

Revision ID: a7d3e9c41f25
Revises: e2c7f4a9b318
Create Date: 2026-12-07 20:00:00.000000

O evento de Fortaleza acabou em 06/12/2026, mas a festa continua sendo
apadrinhada online.

  1. `edicoes` ganha `finalizada_em` e `finalizada_por`: a administracao geral
     finaliza a edicao, e a equipe passa a ver so o painel (o corte e feito em
     seguranca/contexto.py, nas permissoes de cada vinculo).
  2. Nasce `feedbacks_evento`: o que funcionou bem e onde podemos melhorar,
     uma resposta por pessoa da equipe.
  3. Nasce o perfil "Apadrinhamento online", com as permissoes do comissario.
     Ele nao perde o acesso quando a edicao e finalizada, e e entre as pessoas
     dele que as criancas que faltam se dividem.

O seed nao roda no deploy, entao o perfil vem por aqui.
"""
import sqlalchemy as sa
from alembic import op

revision = "a7d3e9c41f25"
down_revision = "e2c7f4a9b318"
branch_labels = None
depends_on = None

PERFIL = "Apadrinhamento online"
DESCRICAO_PERFIL = (
    "Capta padrinhos online, inclusive depois do evento, das criancas atribuidas a ele"
)
# As do comissario (COMISSARIADO no seed), escritas aqui porque a migracao nao
# importa o seed.
DO_PERFIL = (
    "ver_painel",
    "ver_criancas",
    "ver_padrinhos",
    "editar_padrinhos",
    "registrar_pagamentos_padrinho",
    "enviar_cartoes",
)


def upgrade() -> None:
    op.add_column("edicoes", sa.Column("finalizada_em", sa.DateTime(timezone=True), nullable=True))
    op.add_column("edicoes", sa.Column("finalizada_por", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "edicoes_finalizada_por_fkey", "edicoes", "usuarios",
        ["finalizada_por"], ["id"], ondelete="SET NULL",
    )

    op.create_table(
        "feedbacks_evento",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "edicao_id", sa.Integer(),
            sa.ForeignKey("edicoes.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column(
            "usuario_id", sa.Integer(),
            sa.ForeignKey("usuarios.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("perfil", sa.String(80), nullable=False),
        sa.Column("gostou", sa.Text(), nullable=True),
        sa.Column("melhorar", sa.Text(), nullable=True),
        sa.Column(
            "criado_em", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.UniqueConstraint("edicao_id", "usuario_id", name="uq_feedbacks_evento_edicao_usuario"),
        sa.CheckConstraint(
            "gostou IS NOT NULL OR melhorar IS NOT NULL", name="ck_feedbacks_alguma_resposta"
        ),
    )
    op.create_index("ix_feedbacks_evento_edicao_id", "feedbacks_evento", ["edicao_id"])

    op.execute(
        f"INSERT INTO perfis (nome, descricao) VALUES ('{PERFIL}', '{DESCRICAO_PERFIL}') "
        "ON CONFLICT (nome) DO NOTHING"
    )
    lista = ", ".join(f"'{p}'" for p in DO_PERFIL)
    op.execute(
        f"""
        INSERT INTO perfil_permissoes (perfil_id, permissao_id)
        SELECT pf.id, pm.id FROM perfis pf, permissoes pm
        WHERE pf.nome = '{PERFIL}' AND pm.codigo IN ({lista})
        ON CONFLICT DO NOTHING
        """
    )


def downgrade() -> None:
    op.execute(
        f"DELETE FROM perfil_permissoes WHERE perfil_id = (SELECT id FROM perfis WHERE nome = '{PERFIL}')"
    )
    op.execute(
        f"""
        DELETE FROM perfis WHERE nome = '{PERFIL}'
        AND NOT EXISTS (SELECT 1 FROM usuario_edicao WHERE perfil_id = perfis.id)
        """
    )
    # As views da Estrelinha (recriadas a cada upgrade) dependem das colunas.
    op.execute("drop view if exists estrelinha.feedbacks_evento")
    op.execute("drop view if exists estrelinha.edicoes")
    op.drop_index("ix_feedbacks_evento_edicao_id", table_name="feedbacks_evento")
    op.drop_table("feedbacks_evento")
    op.drop_constraint("edicoes_finalizada_por_fkey", "edicoes", type_="foreignkey")
    op.drop_column("edicoes", "finalizada_por")
    op.drop_column("edicoes", "finalizada_em")
