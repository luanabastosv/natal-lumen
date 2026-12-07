"""Testa o evento finalizado, o feedback e o apadrinhamento online.

  1. so a administracao geral finaliza (a coordenacao leva 403);
  2. finalizada, a equipe fica so com o painel: o comissario e o monitor nao
     veem mais criancas, padrinhos nem a programacao, e o /auth/eu diz
     `depois_do_evento`; o painel deles fica so com o agradecimento;
  3. a coordenacao geral e o apadrinhamento online continuam com tudo;
  4. as criancas que faltam (cesta ou festa, sem padrinho nenhum, sem as
     desistentes) se dividem em rodizio entre o apadrinhamento online; a parte
     que ja tem padrinho fica com quem estava; promessa conta como tendo;
  5. o feedback: a janela aparece para a equipe (nao para a coordenacao),
     uma resposta por pessoa, e so a coordenacao geral le;
  6. reabrir devolve o acesso a equipe.

Rodar com:  python -m tests.test_finalizacao
"""

from sqlalchemy import delete, func, select
from fastapi.testclient import TestClient

from app.config import config
from app.database import SessionLocal
from app.main import app
from app.models import (
    Apadrinhamento,
    Cidade,
    Crianca,
    Edicao,
    FeedbackEvento,
    Instituicao,
    LogAtividade,
    Padrinho,
    Perfil,
    TokenAcesso,
    Usuario,
    UsuarioEdicao,
    UsuarioInstituicao,
)
from app.seguranca.senhas import gerar_hash

MARCA = "ZZ_FIM"
SENHA = "senha-de-teste-123"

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


def limpar(db, log_inicial: int = 0) -> None:
    db.rollback()
    db.execute(delete(LogAtividade).where(LogAtividade.id > log_inicial))
    ids = [u.id for u in db.scalars(select(Usuario).where(Usuario.nome.ilike(f"{MARCA}%"))).all()]
    if ids:
        db.execute(delete(LogAtividade).where(LogAtividade.usuario_id.in_(ids)))
        db.execute(delete(TokenAcesso).where(TokenAcesso.usuario_id.in_(ids)))
    cids = [c.id for c in db.scalars(select(Cidade).where(Cidade.nome.ilike(f"{MARCA}%"))).all()]
    if cids:
        eds = list(db.scalars(select(Edicao.id).where(Edicao.cidade_id.in_(cids))).all())
        if eds:
            db.execute(delete(FeedbackEvento).where(FeedbackEvento.edicao_id.in_(eds)))
            cris = select(Crianca.id).where(Crianca.edicao_id.in_(eds))
            db.execute(delete(Apadrinhamento).where(Apadrinhamento.crianca_id.in_(cris)))
            from app.models import Pagamento
            pads = select(Padrinho.id).where(Padrinho.edicao_id.in_(eds))
            db.execute(delete(Pagamento).where(Pagamento.padrinho_id.in_(pads)))
            db.execute(delete(Padrinho).where(Padrinho.edicao_id.in_(eds)))
            db.execute(delete(Crianca).where(Crianca.edicao_id.in_(eds)))
            vs = list(db.scalars(select(UsuarioEdicao.id).where(UsuarioEdicao.edicao_id.in_(eds))).all())
            if vs:
                db.execute(delete(UsuarioInstituicao).where(UsuarioInstituicao.usuario_edicao_id.in_(vs)))
                db.execute(delete(UsuarioEdicao).where(UsuarioEdicao.id.in_(vs)))
            db.execute(delete(Edicao).where(Edicao.id.in_(eds)))
        db.execute(delete(Instituicao).where(Instituicao.cidade_id.in_(cids)))
        db.execute(delete(Cidade).where(Cidade.id.in_(cids)))
    if ids:
        db.execute(delete(Usuario).where(Usuario.id.in_(ids)))
    db.commit()


def entrar(email: str) -> TestClient:
    cliente = TestClient(app)
    r = cliente.post("/auth/login", json={"email": email, "senha": SENHA})
    assert r.status_code == 200, r.text
    for nome in (config.cookie_nome, config.cookie_csrf):
        valor = next((ck.value for ck in cliente.cookies.jar if ck.name == nome), None)
        if valor:
            cliente.cookies.set(nome, valor, path="/")
    cliente.headers["X-CSRF-Token"] = next(
        ck.value for ck in cliente.cookies.jar if ck.name == config.cookie_csrf
    )
    return cliente


def main() -> None:
    db = SessionLocal()
    log_inicial = db.scalar(select(func.max(LogAtividade.id))) or 0
    limpar(db)
    perfis = {p.nome: p for p in db.scalars(select(Perfil)).all()}
    if "Apadrinhamento online" not in perfis:
        print("  FALHA o perfil Apadrinhamento online nao existe (rode a migration)")
        raise SystemExit(1)

    cidade = Cidade(nome=f"{MARCA} Cidade", uf="CE"); db.add(cidade); db.flush()
    edicao = Edicao(cidade_id=cidade.id, ano=2026, nome=f"{MARCA} Natal Lumen 2026",
                    valor_cesta=120, valor_festa=60); db.add(edicao); db.flush()
    # Como em Fortaleza: a campanha da festa ja estava ligada no fim do evento.
    from datetime import UTC, datetime
    edicao.festa_liberada_em = datetime.now(UTC)
    inst = Instituicao(cidade_id=cidade.id, nome=f"{MARCA} Escola", sigla="ZF"); db.add(inst); db.flush()

    def usuario(sufixo, perfil=None, instituicoes=(), admin=False):
        u = Usuario(nome=f"{MARCA} {sufixo}", email=f"{MARCA.lower()}.{sufixo.lower()}@exemplo.org",
                    senha_hash=gerar_hash(SENHA), admin_geral=admin)
        db.add(u); db.flush()
        if perfil:
            v = UsuarioEdicao(usuario_id=u.id, edicao_id=edicao.id, perfil_id=perfis[perfil].id)
            db.add(v); db.flush()
            for i in instituicoes:
                db.add(UsuarioInstituicao(usuario_edicao_id=v.id, instituicao_id=i))
        return u

    admin = usuario("Admin", admin=True)
    coord = usuario("Coord", "Coordenacao")
    comissario = usuario("Comissario", "Comissarios - comissario", [inst.id])
    monitor = usuario("Monitor", "Monitoria - monitores", [inst.id])
    online_a = usuario("OnlineA", "Apadrinhamento online")
    online_b = usuario("OnlineB", "Apadrinhamento online")
    coord_ed = usuario("CoordEd", "Coordenacao da edicao")

    # 7 criancas, todas do comissario:
    #   Z0 cesta e festa pagas (completa: nao entra na divisao)
    #   Z1 so cesta paga (falta festa)
    #   Z2 cesta prometida, sem festa (falta so festa: a promessa conta)
    #   Z3, Z4, Z5 nada
    #   Z6 desistiu (fora)
    cs = [Crianca(edicao_id=edicao.id, instituicao_id=inst.id, codigo=f"ZF{i}",
                  nome=f"Crianca Z{i} Sobrenome", idade=8, sexo="F", comissario_id=comissario.id)
          for i in range(7)]
    db.add_all(cs); db.flush()
    from datetime import UTC, datetime
    cs[6].desistiu_em = datetime.now(UTC)
    pad = Padrinho(edicao_id=edicao.id, nome=f"{MARCA} Padrinho"); db.add(pad); db.flush()
    from datetime import date
    from app.models import Pagamento
    pag = Pagamento(padrinho_id=pad.id, valor=300, data=date.today(), forma="pix")
    db.add(pag); db.flush()

    def apad(c, tipo, pago):
        db.add(Apadrinhamento(crianca_id=c.id, padrinho_id=pad.id, tipo=tipo, valor=120,
                              pagamento_id=(pag.id if pago else None),
                              comissario_id=comissario.id))
    apad(cs[0], "cesta", True); apad(cs[0], "festa", True)
    apad(cs[1], "cesta", True)
    apad(cs[2], "cesta", False)
    db.commit()

    try:
        ca, cc, ck, cm = entrar(admin.email), entrar(coord.email), entrar(comissario.email), entrar(monitor.email)
        coa, cob = entrar(online_a.email), entrar(online_b.email)
        cce = entrar(coord_ed.email)

        print("\nAntes de finalizar")
        r = ck.get("/criancas", params={"edicao_id": edicao.id})
        verifica("o comissario ve as criancas dele", r.status_code == 200 and r.json()["total"] == 7, r.text[:200])
        r = coa.get("/criancas", params={"edicao_id": edicao.id})
        verifica("o online ainda nao tem nenhuma", r.status_code == 200 and r.json()["total"] == 0, r.text[:200])
        r = ck.get(f"/feedback/{edicao.id}/meu")
        verifica("sem janela de feedback antes do fim", r.json() == {"pedir": False, "respondido": False}, r.text)
        r = ca.get(f"/edicoes/{edicao.id}/finalizacao")
        verifica("a previa mostra 5 faltando e os dois do online",
                 r.json().get("criancas") == 5 and len(r.json().get("equipe", [])) == 2, r.text)

        print("\nSo a administracao geral finaliza")
        r = cc.put(f"/edicoes/{edicao.id}/finalizacao", json={"finalizada": True})
        verifica("a coordenacao leva 403", r.status_code == 403, str(r.status_code))
        r = ca.put(f"/edicoes/{edicao.id}/finalizacao", json={"finalizada": True})
        verifica("a administracao finaliza", r.status_code == 200 and r.json()["edicao"]["finalizada"], r.text[:300])
        d = r.json().get("distribuicao") or {}
        por = {p["nome"]: p["criancas"] for p in d.get("equipe", [])}
        verifica("as 5 que faltam se dividem 3 + 2", d.get("distribuidas") == 5
                 and sorted(por.values()) == [2, 3], str(d))

        db.expire_all()
        c = {x.codigo: x for x in db.scalars(select(Crianca).where(Crianca.edicao_id == edicao.id))}
        verifica("a completa fica com o comissario", c["ZF0"].comissario_id == comissario.id
                 and c["ZF0"].comissario_festa_id is None)
        verifica("a cesta paga fica com o comissario, a festa vai para o online",
                 c["ZF1"].comissario_id == comissario.id
                 and c["ZF1"].comissario_festa_id in (online_a.id, online_b.id))
        verifica("a cesta prometida fica com o comissario (a promessa conta)",
                 c["ZF2"].comissario_id == comissario.id
                 and c["ZF2"].comissario_festa_id in (online_a.id, online_b.id))
        verifica("sem nada: cesta e festa para a MESMA pessoa do online",
                 all(c[k].comissario_id in (online_a.id, online_b.id)
                     and c[k].comissario_festa_id == c[k].comissario_id for k in ("ZF3", "ZF4", "ZF5")))
        verifica("a desistente nao entra", c["ZF6"].comissario_id == comissario.id
                 and c["ZF6"].comissario_festa_id is None)

        print("\nA equipe fica so com o painel")
        for nome, cli in (("comissario", ck), ("monitor", cm)):
            r = cli.get("/criancas", params={"edicao_id": edicao.id})
            verifica(f"o {nome} nao ve mais criancas", r.status_code == 403
                     or (r.status_code == 200 and r.json()["total"] == 0), f"{r.status_code} {r.text[:120]}")
            r = cli.get(f"/programacao/{edicao.id}")
            verifica(f"nem a programacao ({nome})", r.status_code == 403, str(r.status_code))
            r = cli.get("/auth/eu")
            v = r.json()["vinculos"][0]
            verifica(f"o /auth/eu diz depois_do_evento ({nome})", v["depois_do_evento"] is True, str(v))
        r = ck.get("/padrinhos", params={"edicao_id": edicao.id})
        verifica("o comissario nao ve padrinhos", r.status_code == 403
                 or (r.status_code == 200 and r.json().get("total") == 0), f"{r.status_code} {r.text[:120]}")
        r = ck.get(f"/painel/{edicao.id}")
        verifica("nem os numeros do painel do comissario (403)", r.status_code == 403, f"{r.status_code} {r.text[:200]}")
        r = cm.get(f"/monitoria/{edicao.id}/painel")
        verifica("nem o painel do monitor (403)", r.status_code == 403, f"{r.status_code} {r.text[:200]}")
        v = ck.get("/auth/eu").json()["vinculos"][0]
        verifica("o vinculo fica sem permissao nenhuma", v.get("permissoes") in ([], None), str(v)[:300])

        print("\nA coordenacao e o online continuam")
        r = cce.get("/criancas", params={"edicao_id": edicao.id})
        verifica("a coordenacao da edicao tambem ve as 7", r.status_code == 200 and r.json()["total"] == 7, r.text[:200])
        r = cce.get(f"/feedback/{edicao.id}/meu")
        verifica("e nao recebe o pedido de feedback", r.json()["pedir"] is False, r.text)
        r = cce.get(f"/feedback/{edicao.id}")
        verifica("e le o feedback da equipe", r.status_code == 200, str(r.status_code))
        r = cc.get("/criancas", params={"edicao_id": edicao.id})
        verifica("a coordenacao ve as 7", r.status_code == 200 and r.json()["total"] == 7, r.text[:200])
        r = cc.get(f"/programacao/{edicao.id}")
        verifica("e a programacao", r.status_code == 200, str(r.status_code))
        tot = 0
        for cli in (coa, cob):
            r = cli.get("/criancas", params={"edicao_id": edicao.id})
            verifica("o online ve as criancas dele", r.status_code == 200 and r.json()["total"] > 0, r.text[:200])
            tot += r.json()["total"]
            verifica("e o /auth/eu nao diz depois_do_evento",
                     cli.get("/auth/eu").json()["vinculos"][0]["depois_do_evento"] is False)
        verifica("os dois juntos veem as 5 da divisao", tot == 5, str(tot))
        r = coa.get(f"/programacao/{edicao.id}")
        verifica("mas o online nao ve a programacao (era do dia do evento)",
                 r.status_code == 403, str(r.status_code))
        r = cc.get(f"/criancas/comissarios", params={"edicao_id": edicao.id})
        if r.status_code == 200:
            nomes = [m["nome"] for m in r.json()]
            verifica("o online aparece entre os responsaveis",
                     online_a.nome in nomes and online_b.nome in nomes, str(nomes))

        print("\nO feedback")
        r = ck.get(f"/feedback/{edicao.id}/meu")
        verifica("a janela aparece para o comissario", r.json() == {"pedir": True, "respondido": False}, r.text)
        r = cc.get(f"/feedback/{edicao.id}/meu")
        verifica("e nao para a coordenacao", r.json()["pedir"] is False, r.text)
        r = coa.get(f"/feedback/{edicao.id}/meu")
        verifica("nem para o apadrinhamento online (segue trabalhando)", r.json()["pedir"] is False, r.text)
        r = coa.post(f"/feedback/{edicao.id}", json={"gostou": "x"})
        verifica("e o online nao responde (403)", r.status_code == 403, str(r.status_code))
        resposta = {"gostou": "  A alegria  ", "melhorar": ""}
        r = ck.post(f"/feedback/{edicao.id}", json={"gostou": " ", "melhorar": ""})
        verifica("sem nenhuma das duas respostas: 422", r.status_code == 422, str(r.status_code))
        r = ck.post(f"/feedback/{edicao.id}", json=resposta)
        verifica("o comissario responde", r.status_code == 201, r.text[:200])
        r = ck.post(f"/feedback/{edicao.id}", json=resposta)
        verifica("uma resposta por pessoa (409)", r.status_code == 409, str(r.status_code))
        r = ck.get(f"/feedback/{edicao.id}/meu")
        verifica("e a janela nao volta", r.json() == {"pedir": False, "respondido": True}, r.text)
        r = cm.post(f"/feedback/{edicao.id}", json={"melhorar": "Mais tempo para os cartoes"})
        verifica("o monitor responde so o que melhorar", r.status_code == 201, r.text[:200])
        r = cc.post(f"/feedback/{edicao.id}", json=resposta)
        verifica("a coordenacao nao responde (403)", r.status_code == 403, str(r.status_code))
        for nome, cli in (("comissario", ck), ("online", coa)):
            r = cli.get(f"/feedback/{edicao.id}")
            verifica(f"o {nome} nao le as respostas (403)", r.status_code == 403, str(r.status_code))
        r = cc.get(f"/feedback/{edicao.id}")
        j = r.json()
        verifica("a coordenacao le as duas, com o perfil, de uma equipe de 2",
                 r.status_code == 200 and len(j["respostas"]) == 2 and j["equipe"] == 2
                 and {x["perfil"] for x in j["respostas"]} == {"Comissarios - comissario", "Monitoria - monitores"},
                 r.text[:300])
        verifica("o texto vem limpo", any(x["gostou"] == "A alegria" and x["melhorar"] is None
                                          for x in j["respostas"]), r.text[:300])
        verifica("a administracao tambem le", ca.get(f"/feedback/{edicao.id}").status_code == 200)

        print("\nO que a coordenacao ainda nao leu")
        nl = lambda cli: cli.get(f"/feedback/{edicao.id}/nao-lidos")
        verifica("duas novas para a coordenacao", nl(cc).json() == {"nao_lidos": 2}, nl(cc).text)
        verifica("e duas para a administracao", nl(ca).json() == {"nao_lidos": 2}, nl(ca).text)
        verifica("o comissario nao ve o contador (403)", nl(ck).status_code == 403, str(nl(ck).status_code))
        primeira = j["respostas"][0]["id"]
        verifica("tudo chega como nao lido", all(x["lido"] is False for x in j["respostas"]), r.text[:200])
        r = cc.post(f"/feedback/{edicao.id}/lidos", json={"ids": [primeira, 999999]})
        verifica("abrir uma desconta uma (e o id de fora e ignorado)",
                 r.status_code == 200 and r.json() == {"nao_lidos": 1}, r.text)
        r = cc.post(f"/feedback/{edicao.id}/lidos", json={"ids": [primeira]})
        verifica("abrir de novo nao muda nada", r.json() == {"nao_lidos": 1}, r.text)
        lidas = {x["id"]: x["lido"] for x in cc.get(f"/feedback/{edicao.id}").json()["respostas"]}
        verifica("a lista diz qual ja foi lida", lidas[primeira] is True and list(lidas.values()).count(True) == 1, str(lidas))
        verifica("a leitura e de cada um: a administracao ainda tem duas", nl(ca).json() == {"nao_lidos": 2}, nl(ca).text)
        r = ck.post(f"/feedback/{edicao.id}/lidos", json={"ids": [primeira]})
        verifica("o comissario nao marca nada (403)", r.status_code == 403, str(r.status_code))

        print("\nQuem pode ficar com uma crianca depois do fim")
        r = cc.get("/criancas/comissarios", params={"edicao_id": edicao.id})
        nomes = {m["id"] for m in r.json()} if r.status_code == 200 else set()
        verifica("o seletor tem a coordenacao, o online e a administracao",
                 {coord.id, online_a.id, online_b.id, admin.id} <= nomes, r.text[:300])
        verifica("e nao tem mais comissario", comissario.id not in nomes, r.text[:300])
        r = ca.post("/criancas/lote", json={"criancas": [cs[5].id], "comissario_festa_id": admin.id})
        verifica("a administracao pega a festa de uma crianca para si", r.status_code == 200, r.text[:200])
        db.expire_all()
        verifica("e a festa fica no nome dela", db.get(Crianca, cs[5].id).comissario_festa_id == admin.id)
        r = cc.post("/criancas/lote", json={"criancas": [cs[5].id], "comissario_festa_id": coord.id})
        verifica("a coordenacao tambem", r.status_code == 200, r.text[:200])
        r = cc.post("/criancas/lote", json={"criancas": [cs[5].id], "comissario_festa_id": comissario.id})
        verifica("mas a festa nao vai mais para um comissario (422)", r.status_code == 422, r.text[:200])

        print("\nUm comissario que vira apadrinhamento online")
        vk = db.scalar(select(UsuarioEdicao).where(UsuarioEdicao.usuario_id == comissario.id))
        antes = db.scalar(select(func.count()).select_from(Crianca).where(Crianca.comissario_id == comissario.id))
        r = ca.patch(f"/usuarios/{comissario.id}/vinculos/{vk.id}",
                     json={"perfil_id": perfis["Apadrinhamento online"].id})
        db.expire_all()
        depois = db.scalar(select(func.count()).select_from(Crianca).where(Crianca.comissario_id == comissario.id))
        verifica("a troca de perfil passa", r.status_code == 200, f"{r.status_code} {r.text[:200]}")
        verifica("e as criancas continuam no nome dele", antes == depois and antes > 0, f"{antes} -> {depois}")
        r = entrar(comissario.email).get("/criancas", params={"edicao_id": edicao.id})
        verifica("e ele volta a ver as dele, mesmo com o evento finalizado",
                 r.status_code == 200 and r.json()["total"] == depois, r.text[:200])
        r = ca.patch(f"/usuarios/{comissario.id}/vinculos/{vk.id}",
                     json={"perfil_id": perfis["Comissarios - comissario"].id})
        verifica("e volta a comissario para o resto do teste", r.status_code == 200, r.text[:200])

        print("\nRedividir e reabrir")
        r = cc.post(f"/edicoes/{edicao.id}/apadrinhamento-online")
        verifica("redividir e so da administracao (403)", r.status_code == 403, str(r.status_code))
        r = ca.post(f"/edicoes/{edicao.id}/apadrinhamento-online")
        verifica("a administracao redivide", r.status_code == 200 and r.json()["distribuidas"] == 5, r.text[:200])
        r = ca.put(f"/edicoes/{edicao.id}/finalizacao", json={"finalizada": False})
        verifica("a administracao reabre", r.status_code == 200 and not r.json()["edicao"]["finalizada"], r.text[:200])
        r = ck.get("/criancas", params={"edicao_id": edicao.id})
        verifica("o comissario volta a ver as dele (as que ficaram com ele)",
                 r.status_code == 200 and r.json()["total"] == 4, r.text[:200])
        r = ca.post(f"/edicoes/{edicao.id}/apadrinhamento-online")
        verifica("sem finalizar, nao redivide (409)", r.status_code == 409, str(r.status_code))
    finally:
        limpar(db, log_inicial)
        db.close()

    print(f"\n{ok} verificacoes ok, {len(falhas)} falha(s)")
    if falhas:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
