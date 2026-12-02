"""cartao: conferido, e nao enviar ao padrinho

Revision ID: e7a4c2d9b315
Revises: d5a9e3c71f20
Create Date: 2026-12-02 15:00:00.000000

A coordenacao da monitoria confere os cartoes subidos e sinaliza os que nao
podem ir ao padrinho (a crianca pediu algo, o desenho nao tem sentido...). O
padrinho de um cartao sinalizado nao recebe o convite do evento.

  1. Em `cartoes`: conferido (quando e por quem) e nao enviar (quando, por
     quem e por que, opcional). Sinalizar "nao enviar" tambem conta como
     conferido.
  2. A permissao `conferir_cartoes`, para a coordenacao da cidade e a
     coordenacao da monitoria. O monitor nao: a decisao e de quem coordena.

O seed nao roda no deploy, entao a permissao vem por aqui.
"""
import sqlalchemy as sa
from alembic import op

revision = "e7a4c2d9b315"
down_revision = "d5a9e3c71f20"
branch_labels = None
depends_on = None

CODIGO = "conferir_cartoes"
DESCRICAO = "Conferir os cartoes e sinalizar os que nao devem ir ao padrinho"
PERFIS = ("Coordenacao", "Monitoria - coordenacao")


def upgrade() -> None:
    op.add_column("cartoes", sa.Column("conferido_em", sa.DateTime(timezone=True), nullable=True))
    op.add_column("cartoes", sa.Column("conferido_por", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_cartoes_conferido_por", "cartoes", "usuarios", ["conferido_por"], ["id"],
        ondelete="SET NULL",
    )
    op.add_column("cartoes", sa.Column("nao_enviar_em", sa.DateTime(timezone=True), nullable=True))
    op.add_column("cartoes", sa.Column("nao_enviar_por", sa.Integer(), nullable=True))
    op.add_column("cartoes", sa.Column("nao_enviar_motivo", sa.Text(), nullable=True))
    op.create_foreign_key(
        "fk_cartoes_nao_enviar_por", "cartoes", "usuarios", ["nao_enviar_por"], ["id"],
        ondelete="SET NULL",
    )

    op.execute(
        f"INSERT INTO permissoes (codigo, descricao) VALUES ('{CODIGO}', '{DESCRICAO}') "
        "ON CONFLICT (codigo) DO NOTHING"
    )
    lista = ", ".join(f"'{p}'" for p in PERFIS)
    op.execute(
        f"""
        INSERT INTO perfil_permissoes (perfil_id, permissao_id)
        SELECT pf.id, pm.id FROM perfis pf, permissoes pm
        WHERE pf.nome IN ({lista}) AND pm.codigo = '{CODIGO}'
        ON CONFLICT DO NOTHING
        """
    )


def downgrade() -> None:
    op.execute(
        f"DELETE FROM perfil_permissoes WHERE permissao_id IN "
        f"(SELECT id FROM permissoes WHERE codigo = '{CODIGO}')"
    )
    op.execute(f"DELETE FROM permissoes WHERE codigo = '{CODIGO}'")
    op.drop_constraint("fk_cartoes_nao_enviar_por", "cartoes", type_="foreignkey")
    op.drop_column("cartoes", "nao_enviar_motivo")
    op.drop_column("cartoes", "nao_enviar_por")
    op.drop_column("cartoes", "nao_enviar_em")
    op.drop_constraint("fk_cartoes_conferido_por", "cartoes", type_="foreignkey")
    op.drop_column("cartoes", "conferido_por")
    op.drop_column("cartoes", "conferido_em")
