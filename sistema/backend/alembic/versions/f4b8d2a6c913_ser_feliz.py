"""o acesso do Ser Feliz: ve tudo das criancas e marca a retirada do cartao

Revision ID: f4b8d2a6c913
Revises: a3d8f1c6e902
Create Date: 2026-12-05 12:00:00.000000

No evento o pessoal do Ser Feliz entrega ao padrinho, em maos, o cartao que a
crianca fez. Eles precisam ver a lista geral, os dados e os cartoes das
criancas, sem editar nada, e marcar quem ja retirou.

  1. `padrinhos` ganha `cartao_retirado_em` e `cartao_retirado_por`: a
     retirada e do PADRINHO (ele leva os cartoes de todas as criancas dele de
     uma vez).
  2. Nascem as permissoes `ver_cartoes` (abrir e baixar os cartoes sem poder
     subir, trocar nem apagar) e `marcar_retirada_cartao` (a pagina Ser Feliz).
  3. Nasce o perfil "Ser Feliz", com ver_criancas e as duas novas. A
     coordenacao da cidade recebe as duas, como recebe toda permissao nova.

O seed nao roda no deploy, entao tudo vem por aqui.
"""
import sqlalchemy as sa
from alembic import op

revision = "f4b8d2a6c913"
down_revision = "a3d8f1c6e902"
branch_labels = None
depends_on = None

PERFIL = "Ser Feliz"
DESCRICAO_PERFIL = "Ve as criancas e os cartoes, e marca o padrinho que retirou o cartao"
COORDENACAO = "Coordenacao"

# Escritas aqui porque a migracao nao importa o seed.
PERMISSOES = {
    "ver_cartoes": "Ver e baixar os cartoes e autorizacoes, sem subir nem editar",
    "marcar_retirada_cartao": "Marcar o padrinho que retirou o cartao presencialmente",
}
DO_PERFIL = ("ver_criancas", "ver_cartoes", "marcar_retirada_cartao")


def upgrade() -> None:
    op.add_column(
        "padrinhos", sa.Column("cartao_retirado_em", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("padrinhos", sa.Column("cartao_retirado_por", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "padrinhos_cartao_retirado_por_fkey", "padrinhos", "usuarios",
        ["cartao_retirado_por"], ["id"], ondelete="SET NULL",
    )

    for codigo, descricao in PERMISSOES.items():
        op.execute(
            f"INSERT INTO permissoes (codigo, descricao) VALUES ('{codigo}', '{descricao}') "
            "ON CONFLICT (codigo) DO NOTHING"
        )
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
    novas = ", ".join(f"'{p}'" for p in PERMISSOES)
    op.execute(
        f"""
        INSERT INTO perfil_permissoes (perfil_id, permissao_id)
        SELECT pf.id, pm.id FROM perfis pf, permissoes pm
        WHERE pf.nome = '{COORDENACAO}' AND pm.codigo IN ({novas})
        ON CONFLICT DO NOTHING
        """
    )


def downgrade() -> None:
    lista = ", ".join(f"'{p}'" for p in PERMISSOES)
    op.execute(
        f"DELETE FROM perfil_permissoes WHERE permissao_id IN "
        f"(SELECT id FROM permissoes WHERE codigo IN ({lista}))"
    )
    op.execute(
        f"DELETE FROM perfil_permissoes WHERE perfil_id = (SELECT id FROM perfis WHERE nome = '{PERFIL}')"
    )
    op.execute(
        f"""
        DELETE FROM perfis WHERE nome = '{PERFIL}'
        AND NOT EXISTS (SELECT 1 FROM usuario_edicao WHERE perfil_id = perfis.id)
        """
    )
    op.execute(f"DELETE FROM permissoes WHERE codigo IN ({lista})")
    op.drop_constraint("padrinhos_cartao_retirado_por_fkey", "padrinhos", type_="foreignkey")
    op.drop_column("padrinhos", "cartao_retirado_por")
    op.drop_column("padrinhos", "cartao_retirado_em")
