#!/usr/bin/env python
"""Guarda no banco as vendas da lojinha do Shopify, antes de a loja ser desativada.

O Shopify so entrega os pedidos dos ultimos 60 dias. Rode depois da ultima
venda e antes de desativar a loja (pode rodar mais de uma vez: atualiza o que
mudou e nunca apaga o que ja foi guardado). Detalhes em
app/servicos/lojinha_arquivo.py.

    ./.venv/bin/python guardar_lojinha.py
"""

import sys

from sqlalchemy import func, select

from app.database import SessionLocal
from app.models import LojinhaItem, LojinhaPedido, LojinhaResumoDiario
from app.servicos import lojinha_arquivo, shopify


def main() -> int:
    with SessionLocal() as db:
        try:
            r = lojinha_arquivo.guardar(db)
        except shopify.ErroShopify as erro:
            print(f"ERRO: {erro}")
            return 1
        print(
            f"Pedidos lidos da loja: {r.pedidos_novos} novos, {r.pedidos_atualizados} "
            f"atualizados ({r.primeiro_pedido} a {r.ultimo_pedido}); "
            f"{r.vendas} contam como venda; {r.itens} itens."
        )
        print(f"Resumo por dia e produto: {r.linhas_resumo} linhas.")
        for aviso in r.avisos:
            print(f"AVISO: {aviso}")

        print("\nO que esta guardado, por campanha:")
        por_ano = db.execute(
            select(
                LojinhaPedido.ano_campanha,
                func.count(),
                func.coalesce(func.sum(LojinhaPedido.total), 0),
            )
            .where(LojinhaPedido.e_venda)
            .group_by(LojinhaPedido.ano_campanha)
            .order_by(LojinhaPedido.ano_campanha)
        ).all()
        for ano, pedidos, total in por_ano:
            print(f"  pedidos {ano}: {pedidos} vendas, R$ {total}")
        resumo = db.execute(
            select(
                LojinhaResumoDiario.ano_campanha,
                func.sum(LojinhaResumoDiario.unidades),
                func.sum(LojinhaResumoDiario.vendas_liquidas),
            )
            .group_by(LojinhaResumoDiario.ano_campanha)
            .order_by(LojinhaResumoDiario.ano_campanha)
        ).all()
        for ano, unidades, total in resumo:
            print(f"  resumo {ano}: {unidades} unidades, R$ {total} em vendas liquidas")
        print(f"  itens guardados: {db.scalar(select(func.count()).select_from(LojinhaItem))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
