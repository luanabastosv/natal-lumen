"""Testa o arquivo da lojinha: as vendas do Shopify guardadas no banco.

Nao fala com o Shopify de verdade: pedidos e resumo vem de uma loja de
mentira. Usa o banco local, com ids de teste, e apaga tudo no fim.

O que precisa ficar provado: todo pedido entra com os itens, mas so o pago e de
verdade conta como venda; rodar de novo atualiza (estorno) sem duplicar; o
pedido que saiu da janela de 60 dias continua guardado; o resumo do ShopifyQL
entra por dia, produto e variante e se atualiza; e um periodo cheio se divide.

Rodar com:  python -m tests.test_lojinha_arquivo
"""

from copy import deepcopy
from datetime import date

from sqlalchemy import delete, select

from app.database import SessionLocal
from app.models import LojinhaItem, LojinhaPedido, LojinhaResumoDiario
from app.servicos import lojinha_arquivo, shopify

MARCA = "ZZ_ARQUIVO"
PRODUTO_RESUMO = f"{MARCA} Blusa"

ok = 0
falhas: list[str] = []


def verifica(d: str, c: bool, extra: str = "") -> None:
    global ok
    if c:
        ok += 1
        print(f"  ok    {d}")
    else:
        falhas.append(d)
        print(f"  FALHA {d} {extra}")


def dinheiro(v):
    return {"shopMoney": {"amount": v, "currencyCode": "BRL"}}


def pedido(n, criado, total, status="PAID", test=False, cancelado=None, itens=1):
    return {
        "id": f"gid://shopify/Order/{MARCA}{n}",
        "name": f"#{n}",
        "createdAt": criado,
        "updatedAt": criado,
        "cancelledAt": cancelado,
        "cancelReason": "CUSTOMER" if cancelado else None,
        "test": test,
        "displayFinancialStatus": status,
        "displayFulfillmentStatus": "FULFILLED",
        "sourceName": "web",
        "email": "compradora@example.com",
        "phone": None,
        "discountCodes": ["NATAL10"],
        "paymentGatewayNames": ["Mercado Pago Checkout Pro"],
        "tags": ["Fortaleza"],
        "note": None,
        "currencyCode": "BRL",
        "billingAddress": {"name": "Maria Compradora", "city": "Fortaleza",
                           "provinceCode": "CE", "phone": "+5585999990000"},
        "shippingAddress": None,
        "shippingLine": None,
        "subtotalPriceSet": dinheiro(total),
        "totalDiscountsSet": dinheiro("0.0"),
        "totalShippingPriceSet": dinheiro("0.0"),
        "totalRefundedSet": dinheiro("0.0"),
        "totalPriceSet": dinheiro(total),
        "currentTotalPriceSet": dinheiro(total),
        "lineItems": {"pageInfo": {"hasNextPage": False}, "nodes": [
            {
                "id": f"gid://shopify/LineItem/{MARCA}{n}-{i}",
                "title": "Blusa NL26", "variantTitle": "Branco / M", "sku": "BLA-B-M",
                "quantity": 1, "currentQuantity": 1,
                "product": {"id": "p", "productType": "Blusas"}, "variant": {"id": "v"},
                "originalUnitPriceSet": dinheiro("45.0"),
                "totalDiscountSet": dinheiro("0.0"),
                "discountedTotalSet": dinheiro("45.0"),
            } for i in range(itens)
        ]},
    }


def linha_resumo(dia, variante, liquido, unidades=1):
    return {"day": dia, "product_title": PRODUTO_RESUMO, "product_variant_title": variante,
            "orders": "1", "gross_sales": liquido, "discounts": "0", "returns": "0",
            "net_sales": liquido, "net_items_sold": str(unidades)}


class Loja:
    """Faz o papel de shopify.consultar."""

    def __init__(self):
        self.pedidos: list[dict] = []
        self.resumo: list[dict] = []
        self.consultas_resumo = 0

    def consultar(self, documento, variaveis=None, *, limite=None):
        if "shopifyqlQuery" in documento:
            self.consultas_resumo += 1
            q = variaveis["q"]
            inicio = q.split("SINCE ")[1].split(" ")[0]
            fim = q.split("UNTIL ")[1].split(" ")[0]
            linhas = [r for r in self.resumo if inicio <= r["day"] <= fim]
            return {"data": {"shopifyqlQuery": {
                "tableData": {"rows": linhas[:lojinha_arquivo.LIMITE_RESUMO]},
                "parseErrors": [],
            }}}
        inicio = int(variaveis.get("depois") or 0)
        pagina = self.pedidos[inicio:inicio + 2]
        fim = inicio + len(pagina)
        return {"data": {"orders": {
            "pageInfo": {"hasNextPage": fim < len(self.pedidos), "endCursor": str(fim)},
            "nodes": deepcopy(pagina),
        }}}


def limpar(db) -> None:
    db.execute(delete(LojinhaPedido).where(LojinhaPedido.shopify_id.like(f"%{MARCA}%")))
    db.execute(delete(LojinhaResumoDiario).where(LojinhaResumoDiario.produto == PRODUTO_RESUMO))
    db.commit()


def main() -> None:
    db = SessionLocal()
    loja = Loja()
    antes = (shopify.configurado, shopify.consultar, lojinha_arquivo.INICIO_DO_RESUMO,
             lojinha_arquivo.LIMITE_RESUMO)
    shopify.configurado = lambda: True
    shopify.consultar = loja.consultar
    lojinha_arquivo.INICIO_DO_RESUMO = date(2025, 11, 1)
    limpar(db)
    try:
        def guardados():
            return {p.numero: p for p in db.scalars(
                select(LojinhaPedido).where(LojinhaPedido.shopify_id.like(f"%{MARCA}%"))
                .execution_options(populate_existing=True)
            ).all()}

        def itens(p):
            return db.scalars(select(LojinhaItem).where(LojinhaItem.pedido_id == p.id)).all()

        print("primeira rodada")
        loja.pedidos = [
            pedido(1, "2026-11-09T13:00:00Z", "90.0", itens=2),
            pedido(2, "2026-11-10T13:00:00Z", "10.0", status="EXPIRED"),
            pedido(3, "2026-11-11T13:00:00Z", "45.0", test=True),
            pedido(4, "2026-11-12T13:00:00Z", "45.0", cancelado="2026-11-12T15:00:00Z"),
            pedido(5, "2027-01-05T13:00:00Z", "45.0"),
        ]
        loja.resumo = [
            linha_resumo("2025-11-16", "Bege / M / Fortaleza", "600", 15),
            linha_resumo("2025-11-16", None, "40"),
            linha_resumo("2026-11-09", "Branco / M", "90", 2),
        ]
        r = lojinha_arquivo.guardar(db, hoje=date(2027, 1, 10))
        g = guardados()
        verifica("guarda todo pedido, de qualquer status", set(g) == {f"#{i}" for i in range(1, 6)}, str(r))
        verifica("so o pago e de verdade conta como venda",
                 {n for n, p in g.items() if p.e_venda} == {"#1", "#5"})
        verifica("guarda os itens", len(itens(g["#1"])) == 2 and r.itens == 6, str(r))
        verifica("valores, cidade, cupom e o JSON inteiro",
                 str(g["#1"].total) == "90.00" and g["#1"].cidade == "Fortaleza"
                 and g["#1"].cupons == "NATAL10" and g["#1"].bruto["name"] == "#1")
        verifica("janeiro conta para a campanha do ano anterior",
                 g["#5"].ano_campanha == 2026 and g["#1"].ano_campanha == 2026)
        verifica("resumo entra por dia, produto e variante (variante vazia vira '')",
                 r.linhas_resumo == 3, str(r))

        print("\nsegunda rodada: estorno, e o pedido 1 saiu da janela de 60 dias")
        estornado = deepcopy(loja.pedidos[4])
        estornado["displayFinancialStatus"] = "PARTIALLY_REFUNDED"
        estornado["currentTotalPriceSet"] = dinheiro("30.0")
        estornado["totalRefundedSet"] = dinheiro("15.0")
        loja.pedidos = loja.pedidos[1:4] + [estornado]
        loja.resumo[0] = linha_resumo("2025-11-16", "Bege / M / Fortaleza", "640", 16)
        r = lojinha_arquivo.guardar(db, hoje=date(2027, 1, 10))
        g = guardados()
        verifica("nao duplica", len(g) == 5 and r.pedidos_novos == 0, str(r))
        verifica("o estorno chega", str(g["#5"].total) == "30.00" and str(g["#5"].estornado) == "15.00"
                 and r.pedidos_atualizados == 1, str(r))
        verifica("o pedido fora da janela continua guardado, com itens",
                 "#1" in g and len(itens(g["#1"])) == 2)
        verifica("os itens nao duplicam", len(itens(g["#5"])) == 1)
        res = db.scalars(select(LojinhaResumoDiario).where(
            LojinhaResumoDiario.produto == PRODUTO_RESUMO)
            .execution_options(populate_existing=True)).all()
        bege = [x for x in res if x.variante == "Bege / M / Fortaleza"]
        verifica("o resumo atualiza em vez de duplicar",
                 len(res) == 3 and str(bege[0].vendas_liquidas) == "640.00"
                 and bege[0].unidades == 16 and bege[0].ano_campanha == 2025)

        print("\nperiodo com mais linhas que o limite")
        lojinha_arquivo.LIMITE_RESUMO = 3
        loja.resumo.append(linha_resumo("2025-11-20", "Azul / P", "40"))
        loja.consultas_resumo = 0
        linhas = lojinha_arquivo.ler_resumo(date(2025, 11, 1), date(2025, 11, 30))
        verifica("divide o periodo e traz tudo", len(linhas) == 3 and loja.consultas_resumo > 2,
                 f"{len(linhas)} linhas, {loja.consultas_resumo} consultas")

        print("\nsem credenciais")
        shopify.configurado = lambda: False
        try:
            lojinha_arquivo.guardar(db)
            verifica("recusa com mensagem", False)
        except shopify.ErroShopify:
            verifica("recusa com mensagem", True)
    finally:
        (shopify.configurado, shopify.consultar, lojinha_arquivo.INICIO_DO_RESUMO,
         lojinha_arquivo.LIMITE_RESUMO) = antes
        db.rollback()
        limpar(db)
        db.close()

    print(f"\n{ok} ok, {len(falhas)} falha(s)")
    if falhas:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
