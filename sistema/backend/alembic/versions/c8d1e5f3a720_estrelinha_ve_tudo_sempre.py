"""a estrelinha ve tudo o que esta no sistema, e sempre

Revision ID: c8d1e5f3a720
Revises: b7e4c2d9a15f
Create Date: 2026-12-05 21:00:00.000000

Decisao da coordenacao (05/12/2026): a Estrelinha deve saber tudo o que esta
no sistema. A lista de tabelas era escrita a mao e tinha ficado para tras (o
credenciamento, os lembretes, os lotes, colunas novas como a saida das
criancas). Agora toda tabela vira view, menos as de credencial, e o
`alembic/env.py` refaz as views ao fim de cada upgrade. Ver
`app/servicos/estrelinha_views.py`.
"""
from alembic import op

from app.servicos.estrelinha_views import recriar

revision = "c8d1e5f3a720"
down_revision = "b7e4c2d9a15f"
branch_labels = None
depends_on = None


def upgrade() -> None:
    recriar(op.get_bind())


def downgrade() -> None:
    # As views da lista antiga, escrita a mao.
    import importlib.util
    from pathlib import Path

    caminho = Path(__file__).with_name("a3f9d27c6e18_estrelinha_ve_tudo.py")
    spec = importlib.util.spec_from_file_location("anterior", caminho)
    anterior = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(anterior)
    anterior.recriar()
