"""Estrelinha: o conector do Claude responde, nao ve credenciais e nao altera nada.

Precisa da usuaria `estrelinha` criada (docs/ESTRELINHA.md) e de
ESTRELINHA_DATABASE_URL e ESTRELINHA_TOKEN no .env.

Rodar com:  python -m tests.test_estrelinha
"""

import base64
import json
from datetime import date, datetime, timezone
from io import BytesIO

from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import delete, select

from app.config import config
from app.database import SessionLocal
from app.main import app
from app.routers import estrelinha
from app.models import Apadrinhamento, Cidade, Crianca, DiaEvento, Edicao, Instituicao, Padrinho, Pagamento

MARCA = "ZZ_ESTRELA"
URL = "/estrelinha/mcp"

ok = 0
falhas: list[str] = []


def confere(d: str, c: bool, extra: str = "") -> None:
    global ok
    if c:
        ok += 1
        print(f"  ok     {d}")
    else:
        falhas.append(d)
        print(f"  FALHOU {d} {extra}")


def limpar(db) -> None:
    db.rollback()
    cids = list(db.scalars(select(Cidade.id).where(Cidade.nome.ilike(f"{MARCA}%"))).all())
    if cids:
        db.execute(delete(Edicao).where(Edicao.cidade_id.in_(cids)))
        db.execute(delete(Instituicao).where(Instituicao.cidade_id.in_(cids)))
        db.execute(delete(Cidade).where(Cidade.id.in_(cids)))
    db.commit()


def rpc(cliente, metodo, params=None, ident=1, token=None):
    corpo = {"jsonrpc": "2.0", "id": ident, "method": metodo, "params": params or {}}
    return cliente.post(f"{URL}?key={token or config.estrelinha_token}", json=corpo)


def ferramenta(cliente, nome, argumentos=None):
    r = rpc(cliente, "tools/call", {"name": nome, "arguments": argumentos or {}})
    resultado = r.json()["result"]
    return resultado["isError"], json.loads(resultado["content"][0]["text"])


def main() -> None:
    if not config.estrelinha_token or not config.estrelinha_database_url:
        raise SystemExit("Configure ESTRELINHA_TOKEN e ESTRELINHA_DATABASE_URL no .env")

    db = SessionLocal()
    limpar(db)
    cidade = Cidade(nome=f"{MARCA} Cidade", uf="CE")
    db.add(cidade)
    db.flush()
    edicao = Edicao(cidade_id=cidade.id, ano=2026, nome=f"{MARCA} 2026", valor_cesta=120, valor_festa=60)
    inst = Instituicao(cidade_id=cidade.id, nome=f"{MARCA} Escola")
    db.add_all([edicao, inst])
    db.flush()
    dia = DiaEvento(edicao_id=edicao.id, data=date(2026, 12, 5))
    db.add(dia)
    db.flush()
    criancas = [
        Crianca(edicao_id=edicao.id, instituicao_id=inst.id, dia_evento_id=dia.id,
                codigo=f"C{i}", nome=f"{MARCA} Nome Secreto {i}", idade=idade, sexo="F")
        for i, idade in enumerate([10, 10, 16])
    ]
    padrinho = Padrinho(edicao_id=edicao.id, nome=f"{MARCA} Padrinho", whatsapp="85999990000",
                        email="segredo@exemplo.com")
    db.add_all([*criancas, padrinho])
    db.flush()
    db.add(Apadrinhamento(crianca_id=criancas[0].id, padrinho_id=padrinho.id, tipo="cesta", valor=120))
    db.commit()
    ed = edicao.id

    cliente = TestClient(app)
    try:
        print("Acesso")
        confere("sem token: 401", cliente.post(URL, json={}).status_code == 401)
        confere("token errado: 401", rpc(cliente, "ping", token="errado").status_code == 401)
        confere("GET (stream) responde 405", cliente.get(f"{URL}?key={config.estrelinha_token}").status_code == 405)

        print("Protocolo MCP")
        r = rpc(cliente, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                        "clientInfo": {"name": "teste", "version": "1"}})
        ini = r.json()["result"]
        confere("initialize devolve a versao e as instrucoes",
                ini["protocolVersion"] == "2025-06-18" and "Estrelinha" in ini["instructions"])
        notif = cliente.post(f"{URL}?key={config.estrelinha_token}",
                             json={"jsonrpc": "2.0", "method": "notifications/initialized"})
        confere("notificacao recebe 202 sem corpo", notif.status_code == 202)
        nomes = [t["name"] for t in rpc(cliente, "tools/list").json()["result"]["tools"]]
        confere("tools/list tem ver_estrutura, consultar e so o sorrisometro da festa",
                nomes == ["ver_estrutura", "consultar", "gerar_sorrisometro_festa"], str(nomes))

        print("Respostas")
        erro, estrutura = ferramenta(cliente, "ver_estrutura")
        colunas = {(l["view"], l["coluna"]) for l in estrutura}
        confere("ver_estrutura lista as views", not erro and ("criancas", "idade") in colunas)
        confere("nome da crianca aparece", ("criancas", "nome") in colunas)
        confere("contato do padrinho aparece", ("padrinhos", "whatsapp") in colunas)
        confere("hash da senha nao aparece", ("usuarios", "senha_hash") not in colunas)
        confere("tokens de acesso nao aparecem",
                not any(v in ("tokens_acesso", "sessoes_revogadas") for v, _ in colunas))

        erro, linhas = ferramenta(cliente, "consultar", {"sql":
            f"select count(*) as n from criancas where edicao_id = {ed} and idade = 10"})
        confere("conta criancas de 10 anos", not erro and linhas == [{"n": 2}], str(linhas))
        erro, linhas = ferramenta(cliente, "consultar", {"sql": f"""
            select count(distinct a.padrinho_id) as n from apadrinhamentos a
            join criancas c on c.id = a.crianca_id where c.edicao_id = {ed} and c.idade = 10"""})
        confere("padrinhos de criancas de 10 anos", not erro and linhas == [{"n": 1}], str(linhas))
        erro, linhas = ferramenta(cliente, "consultar", {"sql": f"""
            select count(*) as n from apadrinhamentos a join criancas c on c.id = a.crianca_id
            where c.edicao_id = {ed}
              and (a.criado_em at time zone 'America/Fortaleza')::date
                  <= (now() at time zone 'America/Fortaleza')::date
              and c.codigo like 'C%';"""})
        confere("aceita ::date, %, fuso e ; no fim", not erro and linhas == [{"n": 1}], str(linhas))

        print("Sorrisometro")
        erro, _ = ferramenta(cliente, "gerar_sorrisometro", {"edicao_id": ed, "formato": "feed", "fundo": "azul"})
        confere("o sorrisometro por edicao esta desligado", erro)
        estrelinha.SORRISOMETRO_POR_EDICAO = True     # o codigo continua testado
        # Mesma regra do painel: so conta o que foi pago, inclusive de crianca
        # que desistiu depois. cesta = C0 (paga) + C2 (paga, desistiu) = 2;
        # festa = C1 (paga) = 1; a cesta prometida de C1 nao entra.
        pag = Pagamento(padrinho_id=padrinho.id, valor=300, data=date(2026, 11, 20))
        db.add(pag)
        db.flush()
        for a in db.scalars(select(Apadrinhamento).where(Apadrinhamento.crianca_id == criancas[0].id)):
            a.pagamento_id = pag.id
        db.add_all([
            Apadrinhamento(crianca_id=criancas[1].id, padrinho_id=padrinho.id, tipo="festa", valor=60,
                           pagamento_id=pag.id),
            Apadrinhamento(crianca_id=criancas[1].id, padrinho_id=padrinho.id, tipo="cesta", valor=120),
            Apadrinhamento(crianca_id=criancas[2].id, padrinho_id=padrinho.id, tipo="cesta", valor=120,
                           pagamento_id=pag.id),
        ])
        criancas[2].desistiu_em = datetime(2026, 11, 21, tzinfo=timezone.utc)
        db.commit()
        r = rpc(cliente, "tools/call", {"name": "gerar_sorrisometro",
                                        "arguments": {"edicao_id": ed, "formato": "feed", "fundo": "azul"}})
        res = r.json()["result"]
        dados = json.loads(res["content"][0]["text"])
        confere("conta como o painel: 2 de cesta e 1 de festa",
                not res["isError"] and (dados["cesta"], dados["festa"]) == (2, 1),
                str(dados))
        confere("cesta prometida de C1 ainda falta: sem a tag", dados["cesta_completa"] is False)
        confere("uma arte e uma previa", len(dados["artes"]) == 1 and len(res["content"]) == 2
                and res["content"][1]["type"] == "image")
        prev = Image.open(BytesIO(base64.b64decode(res["content"][1]["data"])))
        confere("a imagem devolvida e a arte inteira", prev.size == (1080, 1350), str(prev.size))
        link = dados["artes"][0]["link"]
        confere("link completo, com o endereco", link.startswith("http://testserver" + config.root_path)
                or link.startswith(config.url_publica or "-"), link)
        caminho = link.split(config.root_path, 1)[-1]
        png = cliente.get(caminho)
        tam = Image.open(BytesIO(png.content)).size if png.status_code == 200 else None
        confere("link publico abre o PNG do feed em alta, sem token", png.status_code == 200 and tam == (2160, 2700),
                f"{png.status_code} {tam}")
        erro, dados = ferramenta(cliente, "gerar_sorrisometro", {"edicao_id": ed})
        confere("sem formato nem fundo pede para perguntar", erro and "Pergunte" in dados["erro"])
        erro, dados = ferramenta(cliente, "gerar_sorrisometro", {"edicao_id": ed, "formato": "todos", "fundo": "todos"})
        confere("todos e todos geram as quatro", not erro and len(dados["artes"]) == 4)
        stories = [a for a in dados["artes"] if a["formato"] == "stories"][0]["link"]
        png = cliente.get(stories.split(config.root_path, 1)[-1])
        confere("stories sai em 2160x3840 no link", Image.open(BytesIO(png.content)).size == (2160, 3840))
        erro, _ = ferramenta(cliente, "gerar_sorrisometro", {"edicao_id": ed, "formato": "quadrado", "fundo": "azul"})
        confere("formato invalido e recusado", erro)
        erro, _ = ferramenta(cliente, "gerar_sorrisometro", {"edicao_id": "1 or 1=1", "formato": "feed", "fundo": "azul"})
        confere("edicao_id que nao e numero e recusado", erro)
        for nome in ("..%2F..%2F.env", "x.png", "2026-11-23-feed-azul-AAAAAAAAAAAAAAAA.png"):
            confere(f"rota publica nao serve {nome}",
                    cliente.get(f"/estrelinha/sorrisometro/{nome}").status_code == 404)

        # paga a cesta de C1: toda crianca ativa tem cesta (C2 desistiu e nao conta)
        for a in db.scalars(select(Apadrinhamento).where(Apadrinhamento.crianca_id == criancas[1].id,
                                                         Apadrinhamento.tipo == "cesta")):
            a.pagamento_id = pag.id
        db.commit()
        erro, dados = ferramenta(cliente, "gerar_sorrisometro", {"edicao_id": ed, "formato": "feed", "fundo": "azul"})
        confere("todas com cesta: arte com a tag, numero real mantido",
                not erro and dados["cesta_completa"] is True and dados["cesta"] == 3, str(dados))

        print("Sorrisometro da festa")
        from app.servicos import sorrisometro_festa as sf
        linhas, fora = sf.por_linha([
            {"cidade": "Fortaleza", "criancas": 10, "faltam": 4},
            {"cidade": "Guiné-Bissau", "criancas": 5, "faltam": 0},
            {"cidade": "Natal", "criancas": 0, "faltam": 0},
            {"cidade": "Caucaia", "criancas": 3, "faltam": 3},
        ])
        faltam = {l["cidade"]: l["faltam"] for l in linhas}
        confere("por cidade: Fortaleza, Africa, prevista e fora da arte",
                (faltam["Fortaleza"], faltam["África"], faltam["Natal"], faltam["Sobral"], fora)
                == (4, 0, 183, 130, ["Caucaia"]),
                f"{faltam} {fora}")
        planos = [1025, 130, 50, 100, 183, 130, 296, 120, 400]
        cheias = [{"cidade": n, "criancas": f, "faltam": f} for (n, _, _), f in zip(sf.CIDADES, planos)]
        na_arte, ajuste = sf.fechar_em_total(545, cheias)
        confere("a arte fecha 3000 ajustando so Fortaleza",
                (na_arte[0]["faltam"], ajuste, cheias[0]["faltam"]) == (1046, 21, 1025)
                and 545 + sum(l["faltam"] for l in na_arte) == 3000, f"{ajuste}")
        sem = sf.por_linha([])[0]
        confere("sem Fortaleza no sistema, nada se ajusta", sf.fechar_em_total(545, sem) == (sem, 0))
        r = rpc(cliente, "tools/call", {"name": "gerar_sorrisometro_festa", "arguments": {"formato": "todos"}})
        res = r.json()["result"]
        dados = json.loads(res["content"][0]["text"])
        confere("festa: feed e stories, com previas", not res["isError"] and len(dados["artes"]) == 2
                and len(res["content"]) == 3, str(dados))
        for arte, tamanho in zip(dados.get("artes", []), ((2160, 3055), (2160, 3840))):
            png = cliente.get(arte["link"].split(config.root_path, 1)[-1])
            tam = Image.open(BytesIO(png.content)).size if png.status_code == 200 else None
            confere(f"festa: o link do {arte['formato']} abre", tam == tamanho, f"{png.status_code} {tam}")
        erro, _ = ferramenta(cliente, "gerar_sorrisometro_festa", {})
        confere("festa: sem formato pede para perguntar", erro)

        print("Ataques")
        for d, sql in [
            ("ler tabela real de usuarios", "select * from public.usuarios"),
            ("ler o hash da senha na tabela real", "select senha_hash from public.usuarios"),
            ("ler tokens de acesso", "select * from public.tokens_acesso"),
            ("insert", "insert into estrelinha.cidades (nome, uf) values ('x', 'CE')"),
            ("duas consultas", "select 1; delete from public.criancas"),
            ("delete escondido num WITH",
             "with x as (delete from public.criancas returning id) select * from x"),
            ("mudar para leitura e escrita", "select set_config('transaction_read_only', 'off', true)"),
            ("consulta lenta", "select pg_sleep(30)"),
        ]:
            erro, _ = ferramenta(cliente, "consultar", {"sql": sql})
            confere(f"barrado: {d}", erro)
        db.expire_all()
        restantes = db.scalars(select(Crianca).where(Crianca.edicao_id == ed)).all()
        confere("nenhuma crianca foi apagada", len(restantes) == 3)
    finally:
        limpar(db)
        db.close()

    print(f"\n{ok} verificacoes ok, {len(falhas)} falha(s)")
    if falhas:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
