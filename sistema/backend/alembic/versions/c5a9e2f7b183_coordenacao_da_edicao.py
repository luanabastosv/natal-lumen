"""coordenacao geral em tudo, e a coordenacao da edicao

Revision ID: c5a9e2f7b183
Revises: b3f6a8d2c574
Create Date: 2026-12-07 23:50:00.000000

A coordenacao passa a ter dois niveis:

  1. A coordenacao GERAL (perfil "Coordenacao", que nao muda de nome no banco)
     alcanca todas as edicoes de todas as cidades. Cada vinculo ativo dela
     ganha um igual em toda edicao ativa onde ainda nao estava.
  2. Nasce o perfil "Coordenacao da edicao": tudo o que a geral ve, so numa
     edicao (inclusive as instituicoes e os dias do evento).

O seed nao roda no deploy, entao o perfil e as permissoes vem por aqui.
"""
from alembic import op

revision = "c5a9e2f7b183"
down_revision = "b3f6a8d2c574"
branch_labels = None
depends_on = None

PERFIL = "Coordenacao da edicao"
DESCRICAO = "Coordena uma edicao: tudo o que a coordenacao geral ve, so nesta edicao"
DESCRICAO_GERAL = "Coordenacao geral: todas as permissoes, em todas as edicoes de todas as cidades"
DESCRICAO_GERAL_ANTES = "Coordenacao da cidade: todas as permissoes, em todas as edicoes dela"


def upgrade() -> None:
    op.execute(f"UPDATE perfis SET descricao = '{DESCRICAO_GERAL}' WHERE nome = 'Coordenacao'")
    op.execute(
        f"INSERT INTO perfis (nome, descricao) VALUES ('{PERFIL}', '{DESCRICAO}') "
        "ON CONFLICT (nome) DO NOTHING"
    )
    # As mesmas permissoes da geral.
    op.execute(
        f"""
        INSERT INTO perfil_permissoes (perfil_id, permissao_id)
        SELECT novo.id, pp.permissao_id
        FROM perfis novo, perfis geral
        JOIN perfil_permissoes pp ON pp.perfil_id = geral.id
        JOIN permissoes pm ON pm.id = pp.permissao_id
        WHERE novo.nome = '{PERFIL}' AND geral.nome = 'Coordenacao'
        ON CONFLICT DO NOTHING
        """
    )
    # A coordenacao geral em toda edicao ativa. Quem ja tem vinculo numa
    # edicao (com outro perfil) nao e tocado: a pessoa diz depois na tela.
    op.execute(
        """
        INSERT INTO usuario_edicao (usuario_id, edicao_id, perfil_id, ativo)
        SELECT DISTINCT ue.usuario_id, e.id, ue.perfil_id, true
        FROM usuario_edicao ue
        JOIN perfis p ON p.id = ue.perfil_id AND p.nome = 'Coordenacao'
        JOIN edicoes e ON e.ativa
        WHERE ue.ativo
          AND NOT EXISTS (
            SELECT 1 FROM usuario_edicao x
            WHERE x.usuario_id = ue.usuario_id AND x.edicao_id = e.id
          )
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
    op.execute(f"UPDATE perfis SET descricao = '{DESCRICAO_GERAL_ANTES}' WHERE nome = 'Coordenacao'")
