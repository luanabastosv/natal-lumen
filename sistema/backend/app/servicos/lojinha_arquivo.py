"""Guarda as vendas da lojinha do Shopify no banco, para a analise do ano seguinte.

A loja e desativada depois da campanha, e o Shopify so deixa o app ler os
pedidos dos ULTIMOS 60 DIAS. Este servico copia para models/lojinha.py:

  pedidos   todos os pedidos que a loja ainda entrega (de qualquer status),
            com os itens e o JSON inteiro em `bruto`. Rodar de novo atualiza
            o que mudou (estorno, cancelamento) e nunca apaga o que ja saiu da
            janela de 60 dias: o que esta guardado fica.
  resumo    o relatorio de vendas por dia, produto e variante (ShopifyQL), que
            alcanca todo o historico da loja. E o que sobra da campanha de 2025,
            cujos pedidos um a um o Shopify ja nao entrega.

Roda pelo `guardar_lojinha.py`, a mao. Pode rodar quantas vezes quiser ate a
loja ser desativada: a ultima rodada, depois da ultima venda, e a que vale.
"""

import json
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import LojinhaItem, LojinhaPedido, LojinhaResumoDiario
from app.servicos import shopify
from app.servicos.lojinha import (
    ESPERA_S,
    FUSO,
    TENTATIVAS,
    _conta_como_recebido,
    _pediu_para_esperar,
    ano_da_campanha,
)

POR_PAGINA = 20
ITENS_POR_PEDIDO = 50

# A loja comecou a vender em 2025; antes disso nao ha nada.
INICIO_DO_RESUMO = date(2025, 1, 1)
# Linhas por consulta do ShopifyQL. Se um periodo enche, ele e dividido.
LIMITE_RESUMO = 1000

_DINHEIRO = "shopMoney { amount currencyCode }"

CONSULTA_PEDIDOS = """
query Pedidos($depois: String) {
  orders(first: %d, after: $depois, sortKey: CREATED_AT) {
    pageInfo { hasNextPage endCursor }
    nodes {
      id name createdAt processedAt updatedAt cancelledAt cancelReason test
      displayFinancialStatus displayFulfillmentStatus sourceName
      email phone discountCodes paymentGatewayNames tags note currencyCode
      billingAddress { name city provinceCode phone }
      shippingAddress { name city provinceCode phone }
      shippingLine { title }
      subtotalPriceSet { %s }
      totalDiscountsSet { %s }
      totalShippingPriceSet { %s }
      totalRefundedSet { %s }
      totalPriceSet { %s }
      currentTotalPriceSet { %s }
      lineItems(first: %d) {
        pageInfo { hasNextPage }
        nodes {
          id title variantTitle sku quantity currentQuantity
          product { id productType }
          variant { id }
          originalUnitPriceSet { %s }
          totalDiscountSet { %s }
          discountedTotalSet { %s }
        }
      }
    }
  }
}
""" % ((POR_PAGINA,) + (_DINHEIRO,) * 6 + (ITENS_POR_PEDIDO,) + (_DINHEIRO,) * 3)

CONSULTA_RESUMO = (
    "FROM sales SHOW orders, gross_sales, discounts, returns, net_sales, "
    "net_items_sold GROUP BY day, product_title, product_variant_title "
    "SINCE {inicio} UNTIL {fim} LIMIT {limite}"
)


@dataclass
class Resultado:
    pedidos_novos: int = 0
    pedidos_atualizados: int = 0
    itens: int = 0
    vendas: int = 0
    linhas_resumo: int = 0
    primeiro_pedido: str | None = None
    ultimo_pedido: str | None = None
    avisos: list[str] = field(default_factory=list)


# --- Conversoes ----------------------------------------------------------------


def _dinheiro(conjunto: dict | None) -> Decimal | None:
    valor = ((conjunto or {}).get("shopMoney") or {}).get("amount")
    if valor in (None, ""):
        return None
    try:
        return Decimal(str(valor)).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None


def _numero(texto: Any) -> Decimal:
    try:
        return Decimal(str(texto or 0)).quantize(Decimal("0.01"))
    except InvalidOperation:
        return Decimal("0.00")


def _momento(texto: str | None) -> datetime | None:
    if not texto:
        return None
    return datetime.fromisoformat(texto.replace("Z", "+00:00"))


def _corta(texto: Any, tamanho: int) -> str | None:
    if texto in (None, ""):
        return None
    texto = str(texto).strip()
    return texto[:tamanho] or None


def _dados_do_pedido(pedido: dict) -> dict:
    cobranca = pedido.get("billingAddress") or {}
    entrega = pedido.get("shippingAddress") or {}
    criado = _momento(pedido["createdAt"])
    return {
        "numero": _corta(pedido.get("name"), 30),
        "criado_em_loja": criado,
        "cancelado_em": _momento(pedido.get("cancelledAt")),
        "motivo_cancelamento": _corta(pedido.get("cancelReason"), 40),
        "teste": bool(pedido.get("test")),
        "status_pagamento": _corta(pedido.get("displayFinancialStatus"), 40),
        "status_entrega": _corta(pedido.get("displayFulfillmentStatus"), 40),
        "e_venda": _conta_como_recebido(pedido),
        "ano_campanha": ano_da_campanha(criado.astimezone(FUSO).date()),
        "canal": _corta(pedido.get("sourceName"), 60),
        "forma_pagamento": _corta(", ".join(pedido.get("paymentGatewayNames") or []), 120),
        "comprador": _corta(cobranca.get("name") or entrega.get("name"), 180),
        "email": _corta(pedido.get("email"), 180),
        "telefone": _corta(
            pedido.get("phone") or cobranca.get("phone") or entrega.get("phone"), 40
        ),
        "cidade": _corta(cobranca.get("city") or entrega.get("city"), 120),
        "uf": _corta(cobranca.get("provinceCode") or entrega.get("provinceCode"), 10),
        "cupons": _corta(", ".join(pedido.get("discountCodes") or []), 255),
        "tags": _corta(", ".join(pedido.get("tags") or []), 10_000),
        "observacao": _corta(pedido.get("note"), 10_000),
        "subtotal": _dinheiro(pedido.get("subtotalPriceSet")),
        "descontos": _dinheiro(pedido.get("totalDiscountsSet")),
        "frete": _dinheiro(pedido.get("totalShippingPriceSet")),
        "estornado": _dinheiro(pedido.get("totalRefundedSet")),
        "total_original": _dinheiro(pedido.get("totalPriceSet")),
        "total": _dinheiro(pedido.get("currentTotalPriceSet")),
        "bruto": pedido,
    }


def _dados_do_item(item: dict) -> dict:
    return {
        "shopify_id": item["id"],
        "produto": _corta(item.get("title"), 255) or "Produto",
        "variante": _corta(item.get("variantTitle"), 255),
        "sku": _corta(item.get("sku"), 80),
        "tipo_produto": _corta((item.get("product") or {}).get("productType"), 120),
        "quantidade": int(item.get("quantity") or 0),
        "quantidade_final": int(item.get("currentQuantity") or 0),
        "preco_unitario": _dinheiro(item.get("originalUnitPriceSet")),
        "desconto": _dinheiro(item.get("totalDiscountSet")),
        "total": _dinheiro(item.get("discountedTotalSet")),
    }


# --- Leitura do Shopify -----------------------------------------------------------


def _consultar(documento: str, variaveis: dict | None = None) -> dict:
    """Uma consulta, esperando quando o Shopify pede (limite de pontos)."""
    for tentativa in range(1, TENTATIVAS + 1):
        resposta = shopify.consultar(documento, variaveis, limite=None)
        erros = resposta.get("errors")
        if not erros:
            return resposta["data"]
        if not _pediu_para_esperar(erros) or tentativa == TENTATIVAS:
            break
        time.sleep(ESPERA_S)
    mensagem = "; ".join(e.get("message", "") for e in erros)
    raise shopify.ErroShopify(f"O Shopify recusou a consulta: {mensagem}")


def ler_pedidos() -> list[dict]:
    pedidos: list[dict] = []
    depois = None
    while True:
        pagina = _consultar(CONSULTA_PEDIDOS, {"depois": depois})["orders"]
        pedidos += pagina["nodes"]
        if not pagina["pageInfo"]["hasNextPage"]:
            return pedidos
        depois = pagina["pageInfo"]["endCursor"]


def _resumo_do_periodo(inicio: date, fim: date) -> list[dict]:
    consulta = CONSULTA_RESUMO.format(
        inicio=inicio.isoformat(), fim=fim.isoformat(), limite=LIMITE_RESUMO
    )
    dados = _consultar(
        "query Resumo($q: String!) { shopifyqlQuery(query: $q) { "
        "tableData { rows } parseErrors } }",
        {"q": consulta},
    )["shopifyqlQuery"]
    if dados.get("parseErrors"):
        raise shopify.ErroShopify(f"ShopifyQL recusou o resumo: {dados['parseErrors']}")
    linhas = (dados.get("tableData") or {}).get("rows") or []
    if len(linhas) < LIMITE_RESUMO:
        return linhas
    if inicio == fim:
        raise shopify.ErroShopify(f"O resumo de {inicio} passou de {LIMITE_RESUMO} linhas.")
    meio = inicio + (fim - inicio) // 2
    return _resumo_do_periodo(inicio, meio) + _resumo_do_periodo(
        meio + timedelta(days=1), fim
    )


def ler_resumo(inicio: date, fim: date) -> list[dict]:
    linhas: list[dict] = []
    mes = inicio
    while mes <= fim:
        proximo = (mes.replace(day=1) + timedelta(days=32)).replace(day=1)
        linhas += _resumo_do_periodo(mes, min(proximo - timedelta(days=1), fim))
        mes = proximo
    return linhas


# --- Gravacao -------------------------------------------------------------------


def guardar_pedidos(db: Session, pedidos: list[dict], resultado: Resultado) -> None:
    agora = datetime.now(timezone.utc)
    ja = {
        p.shopify_id: p
        for p in db.scalars(
            select(LojinhaPedido).where(
                LojinhaPedido.shopify_id.in_([p["id"] for p in pedidos])
            )
        ).all()
    } if pedidos else {}

    for pedido in pedidos:
        if pedido.get("currencyCode") not in (None, "BRL"):
            resultado.avisos.append(
                f"Pedido {pedido.get('name')} em {pedido.get('currencyCode')}: guardado, "
                "mas os valores nao estao em reais."
            )
        dados = _dados_do_pedido(pedido)
        linha = ja.get(pedido["id"])
        if linha is None:
            linha = LojinhaPedido(shopify_id=pedido["id"], atualizado_em=agora, **dados)
            db.add(linha)
            db.flush()
            resultado.pedidos_novos += 1
        else:
            if json.dumps(linha.bruto, sort_keys=True) != json.dumps(pedido, sort_keys=True):
                for campo, valor in dados.items():
                    setattr(linha, campo, valor)
                linha.atualizado_em = agora
                resultado.pedidos_atualizados += 1
            db.execute(delete(LojinhaItem).where(LojinhaItem.pedido_id == linha.id))

        itens = pedido.get("lineItems") or {}
        if (itens.get("pageInfo") or {}).get("hasNextPage"):
            resultado.avisos.append(
                f"Pedido {pedido.get('name')} tem mais de {ITENS_POR_PEDIDO} itens: "
                "so os primeiros foram guardados na tabela de itens."
            )
        for item in itens.get("nodes") or []:
            db.add(LojinhaItem(pedido_id=linha.id, **_dados_do_item(item)))
            resultado.itens += 1
        if dados["e_venda"]:
            resultado.vendas += 1

    if pedidos:
        resultado.primeiro_pedido = pedidos[0].get("name")
        resultado.ultimo_pedido = pedidos[-1].get("name")


def guardar_resumo(db: Session, linhas: list[dict], resultado: Resultado) -> None:
    for linha in linhas:
        dia = date.fromisoformat(str(linha["day"])[:10])
        valores = {
            "dia": dia,
            "ano_campanha": ano_da_campanha(dia),
            "produto": (linha.get("product_title") or "(sem produto)")[:255],
            "variante": (linha.get("product_variant_title") or "")[:255],
            "pedidos": int(Decimal(str(linha.get("orders") or 0))),
            "unidades": int(Decimal(str(linha.get("net_items_sold") or 0))),
            "vendas_brutas": _numero(linha.get("gross_sales")),
            "descontos": _numero(linha.get("discounts")),
            "devolucoes": _numero(linha.get("returns")),
            "vendas_liquidas": _numero(linha.get("net_sales")),
        }
        atualizar = {k: v for k, v in valores.items() if k not in ("dia", "produto", "variante")}
        db.execute(
            insert(LojinhaResumoDiario)
            .values(**valores)
            .on_conflict_do_update(constraint="uq_lojinha_resumo_diario", set_=atualizar)
        )
        resultado.linhas_resumo += 1


def guardar(db: Session, *, hoje: date | None = None) -> Resultado:
    """Le a loja e guarda tudo numa transacao so: ou entra tudo, ou nada."""
    if not shopify.configurado():
        raise shopify.ErroShopify(
            "A loja do Shopify nao esta ligada: faltam SHOPIFY_LOJA, "
            "SHOPIFY_CLIENT_ID e SHOPIFY_CLIENT_SECRET no .env."
        )
    hoje = hoje or datetime.now(FUSO).date()
    resultado = Resultado()
    pedidos = ler_pedidos()
    resumo = ler_resumo(INICIO_DO_RESUMO, hoje)
    guardar_pedidos(db, pedidos, resultado)
    guardar_resumo(db, resumo, resultado)
    db.commit()
    return resultado
