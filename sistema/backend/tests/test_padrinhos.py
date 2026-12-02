"""Testa padrinhos, apadrinhamentos e pagamentos (fase 6).

Rodar com:  python -m tests.test_padrinhos
"""

import json
from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select

from app.config import config
from app.database import SessionLocal
from app.main import app
from app.models import (
    Apadrinhamento,
    Cidade,
    Crianca,
    Edicao,
    EnvioCartao,
    Instituicao,
    LogAtividade,
    Padrinho,
    Pagamento,
    Perfil,
    TokenAcesso,
    Usuario,
    UsuarioEdicao,
    UsuarioInstituicao,
)
from app.seguranca.senhas import gerar_hash
from app.servicos import arquivos

MARCA = "ZZ_PAD"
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

    usuarios = db.scalars(select(Usuario).where(Usuario.nome.ilike(f"{MARCA}%"))).all()
    ids = [u.id for u in usuarios]
    if ids:
        db.execute(delete(LogAtividade).where(LogAtividade.usuario_id.in_(ids)))
        db.execute(delete(TokenAcesso).where(TokenAcesso.usuario_id.in_(ids)))

    cids = [c.id for c in db.scalars(select(Cidade).where(Cidade.nome.ilike(f"{MARCA}%"))).all()]
    if cids:
        eds = list(db.scalars(select(Edicao.id).where(Edicao.cidade_id.in_(cids))).all())
        if eds:
            pads = list(db.scalars(select(Padrinho.id).where(Padrinho.edicao_id.in_(eds))).all())
            cris = list(db.scalars(select(Crianca.id).where(Crianca.edicao_id.in_(eds))).all())
            if pads or cris:
                db.execute(delete(Apadrinhamento).where(
                    Apadrinhamento.padrinho_id.in_(pads or [0])
                    | Apadrinhamento.crianca_id.in_(cris or [0])
                ))
            if pads:
                db.execute(delete(Pagamento).where(Pagamento.padrinho_id.in_(pads)))
                db.execute(delete(Padrinho).where(Padrinho.id.in_(pads)))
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


def entrar(cliente: TestClient, email: str):
    r = cliente.post("/auth/login", json={"email": email, "senha": SENHA})
    if r.status_code == 200:
        for nome in (config.cookie_nome, config.cookie_csrf):
            valor = next((ck.value for ck in cliente.cookies.jar if ck.name == nome), None)
            if valor:
                cliente.cookies.set(nome, valor, path="/")
        cliente.headers["X-CSRF-Token"] = next(
            ck.value for ck in cliente.cookies.jar if ck.name == config.cookie_csrf
        )
    return r


def main() -> None:
    db = SessionLocal()
    log_inicial = db.scalar(select(func.max(LogAtividade.id))) or 0
    limpar(db)

    perfis = {p.nome: p for p in db.scalars(select(Perfil)).all()}

    # Duas cidades, para testar o apadrinhamento entre cidades.
    c1 = Cidade(nome=f"{MARCA} Fortaleza", uf="CE")
    c2 = Cidade(nome=f"{MARCA} Caucaia", uf="CE")
    db.add_all([c1, c2]); db.flush()
    e1 = Edicao(cidade_id=c1.id, ano=2026, nome=f"{MARCA} Fortaleza 2026", valor_cesta=120, valor_festa=60)
    e2 = Edicao(cidade_id=c2.id, ano=2026, nome=f"{MARCA} Caucaia 2026", valor_cesta=150, valor_festa=70)
    db.add_all([e1, e2]); db.flush()
    i1 = Instituicao(cidade_id=c1.id, nome=f"{MARCA} Escola A")
    i2 = Instituicao(cidade_id=c2.id, nome=f"{MARCA} Creche B")
    db.add_all([i1, i2]); db.flush()

    ana = Crianca(edicao_id=e1.id, instituicao_id=i1.id, codigo="001", nome="Ana Clara Avila", idade=8, sexo="F")
    bruno = Crianca(edicao_id=e1.id, instituicao_id=i1.id, codigo="002", nome="Bruno Lima", idade=10, sexo="M")
    carla = Crianca(edicao_id=e2.id, instituicao_id=i2.id, codigo="001", nome="Carla Souza", idade=7, sexo="F")
    # As duas ultimas sao da MESMA escola do comissario, e existem para provar
    # que a instituicao nao basta: uma e do colega, a outra nao tem responsavel.
    duda = Crianca(edicao_id=e1.id, instituicao_id=i1.id, codigo="003", nome="Duda Rocha", idade=9, sexo="F")
    elias = Crianca(edicao_id=e1.id, instituicao_id=i1.id, codigo="004", nome="Elias Pinto", idade=11, sexo="M")
    db.add_all([ana, bruno, carla, duda, elias]); db.flush()

    def usuario(sufixo, perfil, edicoes, instituicoes=()):
        u = Usuario(nome=f"{MARCA} {sufixo}", email=f"{MARCA.lower()}.{sufixo.lower()}@exemplo.org",
                    senha_hash=gerar_hash(SENHA))
        db.add(u); db.flush()
        for ed in edicoes:
            vinculo = UsuarioEdicao(usuario_id=u.id, edicao_id=ed, perfil_id=perfis[perfil].id)
            db.add(vinculo); db.flush()
            for inst in instituicoes:
                db.add(UsuarioInstituicao(usuario_edicao_id=vinculo.id, instituicao_id=inst))
        return u

    def apadrinhar(cliente, padrinho_id, *pares, data=date(2026, 11, 9), forma="pix"):
        """Apadrinhar e pagar, de uma vez — nao ha mais apadrinhar sem pagar."""
        return cliente.post(f"/padrinhos/{padrinho_id}/apadrinhar", json={
            "criancas": [{"crianca_id": c, "tipo": t} for c, t in pares],
            "data": str(data), "forma": forma,
        })

    def prometer(crianca, padrinho_id, tipo, valor, comissario_id):
        """Uma promessa (apadrinhamento sem pagamento) do jeito antigo. Nao se
        cria mais pela API, mas as que ja existem na base continuam valendo e
        sendo quitadas pela aba de pagamentos."""
        a = Apadrinhamento(crianca_id=crianca.id, padrinho_id=padrinho_id, tipo=tipo,
                           valor=valor, comissario_id=comissario_id)
        db.add(a); db.commit()
        return a.id

    coord = usuario("Coord", "Coordenacao", [e1.id, e2.id])
    admin = Usuario(nome=f"{MARCA} Admin", email=f"{MARCA.lower()}.admin@exemplo.org",
                    senha_hash=gerar_hash(SENHA), admin_geral=True)
    db.add(admin)
    comissario = usuario("Comissario", "Comissarios - comissario", [e1.id], [i1.id])
    # O colega do mesmo TIME da Escola A: alcanca a mesma instituicao, mas
    # outras criancas.
    colega = usuario("Colega", "Comissarios - comissario", [e1.id], [i1.id])
    # Quem coordena a captacao: a edicao inteira, sem instituicao atribuida.
    capcoord = usuario("CapCoord", "Comissarios - coordenacao", [e1.id])
    monitor = usuario("Monitor", "Monitoria - monitores", [e1.id])
    db.flush()

    # Quem responde por quem. Sem isto o comissario nao alcanca crianca nenhuma:
    # a instituicao e a cerca de fora, a atribuicao e a lista de dentro.
    ana.comissario_id = comissario.id
    bruno.comissario_id = comissario.id
    carla.comissario_id = coord.id
    duda.comissario_id = colega.id
    # `elias` fica sem responsavel de proposito.
    db.commit()

    try:
        cc = TestClient(app); entrar(cc, coord.email)
        ccol = TestClient(app); entrar(ccol, colega.email)
        ccap = TestClient(app); entrar(ccap, capcoord.email)
        ck = TestClient(app); entrar(ck, comissario.email)
        cm = TestClient(app); entrar(cm, monitor.email)

        print("\nPadrinhos")
        r = ck.post("/padrinhos", json={"edicao_id": e1.id, "nome": "  Jose   Doador  ", "whatsapp": "85999990000"})
        verifica("comissario capta padrinho", r.status_code == 201, r.text[:130])
        jose = r.json() if r.status_code == 201 else {}
        verifica("espacos extras do nome sao limpos", jose.get("nome") == "Jose Doador", str(jose.get("nome")))

        r = cm.post("/padrinhos", json={"edicao_id": e1.id, "nome": "Nao Deveria"})
        verifica("monitor NAO capta padrinho", r.status_code == 403, str(r.status_code))

        print("\nNome parecido com um padrinho ja cadastrado")
        r = ck.get("/padrinhos/parecidos", params={"edicao_id": e1.id, "nome": "josé  doador"})
        verifica("acha o mesmo nome com outra grafia",
                 r.status_code == 200 and [p["id"] for p in r.json()] == [jose["id"]], r.text[:160])
        r = ck.get("/padrinhos/parecidos", params={"edicao_id": e1.id, "nome": "Jose Carlos Doador"})
        verifica("e com um nome do meio a mais",
                 [p["id"] for p in r.json()] == [jose["id"]], r.text[:160])
        r = ck.get("/padrinhos/parecidos", params={"edicao_id": e1.id, "nome": "Fulano Qualquer"})
        verifica("nome diferente nao acha ninguem", r.json() == [], r.text[:160])
        r = ck.get("/padrinhos/parecidos", params={"edicao_id": e1.id, "nome": "Jose"})
        verifica("um nome so nao conta como parecido", r.json() == [], r.text[:160])
        r = ck.get("/padrinhos/parecidos", params={"edicao_id": e2.id, "nome": "Jose Doador"})
        verifica("so olha a edicao pedida", r.json() == [], r.text[:160])
        r = cm.get("/padrinhos/parecidos", params={"edicao_id": e1.id, "nome": "Jose Doador"})
        verifica("monitor NAO consulta padrinhos", r.status_code == 403, str(r.status_code))

        print("\nNao cadastra padrinho com dado igual ao de outro")
        r = ck.post("/padrinhos", json={"edicao_id": e1.id, "nome": "Jose C. Doador",
                                        "whatsapp": "(85) 99999-0000"})
        verifica("mesmo WhatsApp (com mascara) e nome parecido e recusado",
                 r.status_code == 409 and "WhatsApp" in r.text and "Jose Doador" in r.text, r.text[:160])
        r = ck.post("/padrinhos", json={"edicao_id": e1.id, "nome": "Maria Doador",
                                        "whatsapp": "(85) 99999-0000"})
        verifica("mesmo WhatsApp com outro nome tambem e recusado (desde 02/12: um numero, um padrinho)",
                 r.status_code == 409 and "WhatsApp" in r.text, r.text[:160])
        r = ck.post("/padrinhos", json={"edicao_id": e1.id, "nome": "Maria Doador",
                                        "whatsapp": "085 99999-0000"})
        verifica("e escrito com o zero na frente, tambem", r.status_code == 409, r.text[:160])
        if r.status_code == 201:
            cc.delete(f"/padrinhos/{r.json()['id']}")
        # O Herlon de 28/11: mesmo contato, mesmo primeiro nome, nome inteiro
        # pouco parecido por causa do "Lopes" e do "Filho".
        r = ck.post("/padrinhos", json={"edicao_id": e1.id, "nome": "Jose Lopes Doador Filho",
                                        "whatsapp": "85999990000"})
        verifica("mesmo WhatsApp e mesmo primeiro nome e recusado",
                 r.status_code == 409 and "Jose Doador" in r.text, r.text[:160])
        r = ck.post("/padrinhos", json={"edicao_id": e1.id, "nome": "Jose",
                                        "whatsapp": "85999990000"})
        verifica("mesmo com um nome so", r.status_code == 409, r.text[:160])
        if r.status_code == 201:
            cc.delete(f"/padrinhos/{r.json()['id']}")
        r = ck.post("/padrinhos", json={"edicao_id": e1.id, "nome": "JOSÉ  doador",
                                        "whatsapp": "85911112222"})
        verifica("mesmo nome (acento, caixa, espaco) e recusado", r.status_code == 409, r.text[:160])
        r = ck.post("/padrinhos", json={"edicao_id": e1.id, "nome": "Jose Carlos Doador",
                                        "whatsapp": "85911112222"})
        verifica("nome so parecido ainda cadastra", r.status_code == 201, r.text[:160])
        outro_id = r.json().get("id")
        r = ck.patch(f"/padrinhos/{outro_id}", json={"whatsapp": "85999990000"})
        verifica("e nao pode trocar o WhatsApp para o de outro padrinho",
                 r.status_code == 409, r.text[:160])
        r = ck.get("/padrinhos/parecidos", params={"edicao_id": e1.id, "nome": "jose doador"})
        verifica("o aviso de nome igual vem marcado como igual",
                 r.json() and r.json()[0]["igual"] is True, r.text[:160])
        r = ck.get("/padrinhos/parecidos", params={"edicao_id": e1.id, "nome": "Jose C. Doador"})
        verifica("e o so parecido, nao",
                 r.json() and all(not p["igual"] for p in r.json()), r.text[:160])
        cc.delete(f"/padrinhos/{outro_id}")

        print("\nWhatsApp ou email de um padrinho ja cadastrado")
        ck.patch(f"/padrinhos/{jose['id']}", json={"email": "Jose.Doador@Exemplo.org"})
        r = ck.get("/padrinhos/parecidos",
                   params={"edicao_id": e1.id, "whatsapp": "(85) 99999-0000"})
        verifica("acha o mesmo WhatsApp escrito de outro jeito",
                 r.status_code == 200 and [(p["id"], p["motivo"]) for p in r.json()]
                 == [(jose["id"], "whatsapp")], r.text[:160])
        r = ck.get("/padrinhos/parecidos",
                   params={"edicao_id": e1.id, "whatsapp": "+55 85 99999-0000"})
        verifica("e com o 55 do pais na frente", [p["id"] for p in r.json()] == [jose["id"]],
                 r.text[:160])
        r = ck.get("/padrinhos/parecidos",
                   params={"edicao_id": e1.id, "email": " jose.doador@exemplo.ORG "})
        verifica("acha o mesmo email, sem ligar para maiuscula e espaco",
                 [(p["id"], p["motivo"]) for p in r.json()] == [(jose["id"], "email")],
                 r.text[:160])
        r = ck.get("/padrinhos/parecidos",
                   params={"edicao_id": e1.id, "whatsapp": "85988887777", "email": "outro@x.org"})
        verifica("contato diferente nao acha ninguem", r.json() == [], r.text[:160])
        r = ck.get("/padrinhos/parecidos",
                   params={"edicao_id": e1.id, "whatsapp": "85999990000", "nome": "Jose Doador"})
        verifica("WhatsApp igual com o mesmo nome trava",
                 r.json() and r.json()[0]["igual"] is True, r.text[:160])
        r = ck.get("/padrinhos/parecidos",
                   params={"edicao_id": e1.id, "whatsapp": "85999990000", "nome": "Maria Doador"})
        verifica("WhatsApp igual com outro nome tambem trava (desde 02/12)",
                 r.json() and r.json()[0]["igual"] is True, r.text[:160])
        r = ck.get("/padrinhos/parecidos", params={"edicao_id": e1.id, "nome": "Maria Doador"})
        verifica("so o sobrenome igual nao e parecido", r.json() == [], r.text[:160])
        r = ck.get("/padrinhos/parecidos", params={"edicao_id": e1.id, "whatsapp": "8599"})
        verifica("numero incompleto nao compara", r.json() == [], r.text[:160])
        r = ck.get("/padrinhos/parecidos", params={"edicao_id": e1.id})
        verifica("sem pista nenhuma e recusado", r.status_code == 422, str(r.status_code))

        print("\nAs duas perguntas da captacao")
        # Nulo nao e "nao": e "ninguem perguntou". Quem cadastra as vezes so tem
        # o nome e o zap na mao, e um `false` ali afirmaria que a pessoa NAO e
        # membro e NAO quer contribuir — duas coisas que ninguem apurou.
        verifica("quem nao foi perguntado fica nulo, e nao falso",
                 jose.get("membro_ser_feliz") is None
                 and jose.get("interesse_mensal") is None,
                 f"{jose.get('membro_ser_feliz')} / {jose.get('interesse_mensal')}")

        r = ck.post("/padrinhos", json={
            "edicao_id": e1.id, "nome": "Clara Perguntada",
            "membro_ser_feliz": True, "interesse_mensal": "nao",
        })
        clara = r.json() if r.status_code == 201 else {}
        verifica("e as respostas dadas no cadastro sao guardadas",
                 clara.get("membro_ser_feliz") is True
                 and clara.get("interesse_mensal") == "nao",
                 f"{clara.get('membro_ser_feliz')} / {clara.get('interesse_mensal')}")

        # A resposta quase nunca vem no cadastro: o doador diz "esse ano quero
        # contribuir todo mes" semanas depois, e a ficha tem de aceitar isso.
        r = ck.patch(f"/padrinhos/{jose['id']}", json={"interesse_mensal": "ja_contribui"})
        verifica("responder depois, pela ficha, funciona",
                 r.status_code == 200 and r.json().get("interesse_mensal") == "ja_contribui",
                 r.text[:130])
        verifica("e nao contamina a outra pergunta",
                 r.json().get("membro_ser_feliz") is None,
                 str(r.json().get("membro_ser_feliz")))

        r = ck.patch(f"/padrinhos/{jose['id']}", json={"interesse_mensal": "talvez"})
        verifica("resposta fora das tres e recusada", r.status_code == 422, str(r.status_code))

        # Voltar para "nao perguntado" tem de ser possivel: quem marcou por
        # engano precisa poder desfazer, e nao so trocar sim por nao.
        r = ck.patch(f"/padrinhos/{jose['id']}", json={"interesse_mensal": None})
        verifica("da para voltar a nao perguntado",
                 r.status_code == 200 and r.json().get("interesse_mensal") is None,
                 r.text[:130])

        r = ck.post("/padrinhos", json={"edicao_id": e2.id, "nome": "Fora do alcance"})
        verifica("comissario nao capta padrinho na edicao de outra cidade", r.status_code == 403)

        print("\nApadrinhamentos")
        r = ck.post("/apadrinhamentos", json={"crianca_id": ana.id, "padrinho_id": jose["id"], "tipo": "cesta"})
        verifica("nao existe mais apadrinhar sem pagar (reservar a crianca)",
                 r.status_code in (404, 405), str(r.status_code))
        r = apadrinhar(ck, jose["id"], (ana.id, "cesta"))
        verifica("liga padrinho a crianca", r.status_code == 201, r.text[:130])
        dados = r.json() if r.status_code == 201 else {}
        verifica("e ja nasce pago", dados["apadrinhamentos"][0]["pago"] is True if dados else False,
                 str(dados.get("apadrinhamentos")))
        verifica("devolve o pagamento criado, para o comprovante subir nele",
                 bool(dados.get("ultimo_pagamento_id")), str(dados.get("ultimo_pagamento_id")))
        if dados:
            p = ck.get("/pagamentos", params={"padrinho_id": jose["id"]}).json()["itens"]
            verifica("o pagamento vale a soma do que apadrinhou",
                     len(p) == 1 and p[0]["valor"] == "120.00", str(p))
        verifica("valor vem da edicao da crianca", dados["apadrinhamentos"][0]["valor"] == "120.00",
                 str(dados["apadrinhamentos"][0]["valor"]) if dados else "")
        verifica("padrinho recebe so o primeiro nome da crianca",
                 dados["apadrinhamentos"][0]["crianca_primeiro_nome"] == "Ana",
                 str(dados["apadrinhamentos"][0]["crianca_primeiro_nome"]) if dados else "")

        r = apadrinhar(ck, jose["id"], (ana.id, "cesta"))
        verifica("recusa dois padrinhos de cesta para a mesma crianca", r.status_code == 409)

        # A festa so abre quando a coordenacao geral da a largada.
        r = apadrinhar(ck, jose["id"], (ana.id, "festa"))
        verifica("festa recusada antes de a campanha comecar", r.status_code == 409, r.text[:110])
        r = ck.get("/criancas", params={"edicao_id": e1.id})
        lista = r.json()["itens"] if r.status_code == 200 else []
        verifica("a crianca diz que a festa ainda nao foi liberada",
                 any(c["id"] == ana.id and c["festa_liberada"] is False for c in lista), r.text[:110])
        r = cc.get(f"/painel/{e1.id}")
        verifica("o painel diz que a festa ainda nao foi liberada",
                 r.status_code == 200 and r.json()["resumo"]["festa_liberada"] is False, r.text[:110])
        r = ck.put(f"/edicoes/{e1.id}/campanha-festa", json={"liberada": True})
        verifica("comissario nao comeca a campanha da festa", r.status_code == 403, str(r.status_code))
        r = cc.put(f"/edicoes/{e1.id}/campanha-festa", json={"liberada": True})
        verifica("nem a coordenacao geral liga a campanha da festa", r.status_code == 403, str(r.status_code))
        ca = TestClient(app); entrar(ca, admin.email)
        r = ca.put(f"/edicoes/{e1.id}/campanha-festa", json={"liberada": True})
        verifica("a administracao geral liga a campanha da festa",
                 r.status_code == 200 and r.json()["festa_liberada"] is True, r.text[:110])
        r = ca.put(f"/edicoes/{e1.id}/campanha-festa", json={"liberada": False})
        verifica("e desliga", r.status_code == 200 and r.json()["festa_liberada"] is False, r.text[:110])
        r = ca.put(f"/edicoes/{e1.id}/campanha-festa", json={"liberada": True})
        r = cc.get(f"/painel/{e1.id}")
        verifica("e o painel passa a dizer que ela comecou",
                 r.status_code == 200 and r.json()["resumo"]["festa_liberada"] is True, r.text[:110])

        # A festa tem responsavel proprio: comecar a campanha nao a entrega aos
        # comissarios. Fica com a coordenacao ate ela passar adiante.
        r = apadrinhar(ck, jose["id"], (ana.id, "festa"))
        verifica("comissario nao apadrinha festa que esta com a coordenacao",
                 r.status_code == 403 and "coordenacao" in r.text, r.text[:110])
        r = ck.post("/criancas/lote", json={"criancas": [ana.id], "festa_do_responsavel": True})
        verifica("comissario nao distribui a festa", r.status_code in (403, 404), str(r.status_code))
        r = cc.post("/criancas/lote", json={"criancas": [ana.id, bruno.id], "festa_do_responsavel": True})
        verifica("coordenacao passa a festa ao responsavel pela cesta",
                 r.status_code == 200 and all(c["comissario_festa_id"] == comissario.id for c in r.json()),
                 r.text[:110])
        r = ccap.post("/criancas/lote", json={"criancas": [duda.id], "comissario_festa_id": colega.id})
        verifica("coordenacao dos comissarios passa a festa a alguem",
                 r.status_code == 200 and r.json()[0]["comissario_festa"] == colega.nome, r.text[:110])
        r = cc.post("/criancas/lote", json={"criancas": [carla.id], "comissario_festa_id": comissario.id})
        verifica("a festa nao vai para quem nao atende a instituicao", r.status_code == 422, r.text[:110])
        r = cc.post("/criancas/lote", json={"criancas": [elias.id], "comissario_festa_id": comissario.id})
        verifica("a festa vai para quem nao responde pela cesta", r.status_code == 200, r.text[:110])
        lista = ck.get("/criancas", params={"edicao_id": e1.id}).json()["itens"]
        verifica("o comissario passa a ver a crianca da festa dele",
                 any(c["id"] == elias.id for c in lista), str([c["codigo"] for c in lista]))
        r = apadrinhar(ck, jose["id"], (elias.id, "cesta"))
        verifica("mas nao apadrinha a cesta dela", r.status_code == 403, r.text[:110])
        r = ca.put(f"/edicoes/{e1.id}/campanha-festa", json={"liberada": False})
        lista = ck.get("/criancas", params={"edicao_id": e1.id}).json()["itens"]
        verifica("campanha desligada: a crianca da festa some da lista dele",
                 not any(c["id"] == elias.id for c in lista), str([c["codigo"] for c in lista]))
        r = ca.put(f"/edicoes/{e1.id}/campanha-festa", json={"liberada": True})
        lista = ck.get("/criancas", params={"edicao_id": e1.id}).json()["itens"]
        verifica("e volta quando a campanha volta",
                 any(c["id"] == elias.id for c in lista), str([c["codigo"] for c in lista]))
        r = cc.post("/criancas/lote", json={"criancas": [elias.id], "comissario_festa_id": None})
        verifica("e a festa volta para a coordenacao",
                 r.status_code == 200 and r.json()[0]["comissario_festa_id"] is None, r.text[:110])
        lista = ck.get("/criancas", params={"edicao_id": e1.id}).json()["itens"]
        verifica("e a crianca sai da lista dele", not any(c["id"] == elias.id for c in lista))

        r = apadrinhar(ck, jose["id"], (ana.id, "festa"))
        verifica("a mesma crianca aceita padrinho de festa", r.status_code == 201, r.text[:110])

        r = apadrinhar(ck, jose["id"], (bruno.id, "cesta"))
        verifica("o mesmo padrinho apadrinha uma segunda crianca", r.status_code == 201, r.text[:110])

        # Tudo ou nada: uma crianca barrada no meio da lista nao deixa as
        # outras entrarem pela metade.
        antes = len(ck.get(f"/padrinhos/{jose['id']}").json()["apadrinhamentos"])
        r = apadrinhar(ck, jose["id"], (bruno.id, "festa"), (ana.id, "cesta"))
        verifica("lista com uma crianca ja apadrinhada e recusada inteira",
                 r.status_code == 409, str(r.status_code))
        depois = len(ck.get(f"/padrinhos/{jose['id']}").json()["apadrinhamentos"])
        verifica("e nada da lista foi gravado", antes == depois, f"{antes} -> {depois}")

        r = apadrinhar(ck, jose["id"], (bruno.id, "festa"), (bruno.id, "festa"))
        verifica("a mesma crianca e tipo duas vezes e recusada", r.status_code == 422, str(r.status_code))

        bruno.desistiu_em = func.now(); db.commit()
        r = apadrinhar(ck, jose["id"], (bruno.id, "festa"))
        verifica("crianca desistente nao se apadrinha", r.status_code == 409, str(r.status_code))
        bruno.desistiu_em = None; db.commit()

        r = cm.post(f"/padrinhos/{jose['id']}/apadrinhar", json={
            "criancas": [{"crianca_id": bruno.id, "tipo": "festa"}], "data": "2026-11-09",
        })
        verifica("monitor NAO apadrinha", r.status_code == 403, str(r.status_code))

        r = apadrinhar(ck, jose["id"], (carla.id, "cesta"))
        verifica("comissario de Fortaleza nao alcanca crianca de Caucaia", r.status_code == 403, str(r.status_code))

        # A lista dele, e nao a escola dele: as duas abaixo sao da Escola A, que
        # esta atribuida a ele, e as duas tem de ser recusadas.
        r = apadrinhar(ck, jose["id"], (duda.id, "cesta"))
        verifica("comissario nao apadrinha crianca da lista do colega",
                 r.status_code == 403, str(r.status_code))
        verifica("e o erro diz de quem ela e", "Colega" in r.text, r.text[:160])

        r = apadrinhar(ck, jose["id"], (elias.id, "cesta"))
        verifica("comissario nao apadrinha crianca sem responsavel",
                 r.status_code == 403, str(r.status_code))
        verifica("e o erro manda falar com a coordenacao",
                 "coordenacao" in r.text.lower(), r.text[:160])

        r = apadrinhar(cc, jose["id"], (elias.id, "cesta"))
        verifica("a coordenacao apadrinha a crianca sem responsavel", r.status_code == 201, r.text[:140])
        if r.status_code == 201:
            de_elias = [a for a in r.json()["apadrinhamentos"] if a["crianca_id"] == elias.id][0]
            verifica("a etiqueta do apadrinhamento nomeia quem o registrou",
                     de_elias["comissario_id"] == coord.id and "Coord" in (de_elias["comissario"] or ""),
                     str(de_elias.get("comissario")))
            # Desfeito aqui para as contas abaixo continuarem sendo as de
            # sempre: este apadrinhamento so existiu para provar a regra.
            r = ck.delete(f"/apadrinhamentos/{de_elias['id']}")
            verifica("o comissario NAO desfaz o que a coordenacao registrou",
                     r.status_code == 403, str(r.status_code))
            verifica("e a recusa diz que o apadrinhamento e de outra pessoa",
                     "outra pessoa" in r.text, r.text[:160])
            r = cc.delete(f"/apadrinhamentos/{de_elias['id']}")
            verifica("e o apadrinhamento de prova sai da ficha", r.status_code == 204, str(r.status_code))

        r = apadrinhar(cc, jose["id"], (carla.id, "cesta"))
        verifica("coordenacao das duas cidades faz o apadrinhamento cruzado", r.status_code == 201, r.text[:130])
        cruzado = r.json() if r.status_code == 201 else {}
        if cruzado:
            de_carla = [a for a in cruzado["apadrinhamentos"] if a["crianca_id"] == carla.id][0]
            verifica("no cruzado, o valor vem da edicao da crianca (150, nao 120)",
                     de_carla["valor"] == "150.00", str(de_carla["valor"]))
            verifica("padrinho acumula 4 apadrinhamentos", len(cruzado["apadrinhamentos"]) == 4,
                     str(len(cruzado["apadrinhamentos"])))
            verifica("total combinado soma certo (120+60+120+150)",
                     cruzado["total_combinado"] == "450.00", str(cruzado["total_combinado"]))

        # A ficha do padrinho tem de casar com a linha da planilha: sem o
        # codigo, nao da para dizer QUAL Ana Clara e esta.
        de_ana_na_ficha = cruzado["apadrinhamentos"][0]
        verifica("o apadrinhamento traz o codigo da crianca",
                 bool(de_ana_na_ficha.get("crianca_codigo")), str(de_ana_na_ficha.get("crianca_codigo")))
        verifica("e diz se a crianca desistiu, para a ficha marcar",
                 "crianca_desistiu_em" in de_ana_na_ficha, str(sorted(de_ana_na_ficha)))
        verifica("e o nome completo, nao so o primeiro",
                 " " in (de_ana_na_ficha.get("crianca_nome") or ""), str(de_ana_na_ficha.get("crianca_nome")))
        verifica("o primeiro nome continua saindo, para o cartao",
                 de_ana_na_ficha.get("crianca_primeiro_nome", "").count(" ") == 0,
                 str(de_ana_na_ficha.get("crianca_primeiro_nome")))

        # O padrinho tem criancas de duas maos: as do comissario e a que a
        # coordenacao trouxe de Caucaia. Na ficha, cada linha diz de quem veio.
        de_carla_na_ficha = [a for a in cruzado["apadrinhamentos"] if a["crianca_id"] == carla.id][0]
        das_minhas = [a for a in cruzado["apadrinhamentos"] if a["crianca_id"] == ana.id][0]
        verifica("a crianca trazida pelo comissario tem a etiqueta dele",
                 das_minhas.get("comissario_id") == comissario.id, str(das_minhas.get("comissario")))
        verifica("e a trazida pela coordenacao tem a etiqueta dela",
                 de_carla_na_ficha.get("comissario_id") == coord.id,
                 str(de_carla_na_ficha.get("comissario")))

        print("\nPagamentos")
        # Os apadrinhamentos acima ja nasceram pagos. Para provar que a aba de
        # pagamentos ainda quita as promessas que vieram de antes, duas delas
        # entram direto na base, como estavam: a do Bruno e do comissario, a do
        # Elias da coordenacao.
        ids_cesta = [
            prometer(bruno, jose["id"], "festa", 60, comissario.id),
            prometer(elias, jose["id"], "cesta", 120, coord.id),
        ]
        # O comissario registra o pagamento dos padrinhos dele — e o pagamento
        # que confirma o apadrinhamento, entao sem isto o trabalho dele so
        # entraria nos numeros quando a coordenacao passasse por ali.
        r = ck.get("/pagamentos")
        verifica("comissario VE os pagamentos dos padrinhos que alcanca",
                 r.status_code == 200, str(r.status_code))

        r = ck.post("/pagamentos", json={
            "padrinho_id": jose["id"], "valor": "120.00", "data": str(date(2026, 11, 9)),
            "forma": "pix", "apadrinhamentos": [],
        })
        verifica("e registra um pagamento", r.status_code == 201, r.text[:140])
        do_comissario = r.json() if r.status_code == 201 else {}

        # Mas a fronteira do caixa continua de pe: conferir e auditoria, apagar
        # desfaz dinheiro, e a aba Recebimentos e a edicao inteira.
        r = ck.patch(f"/pagamentos/{do_comissario.get('id')}", json={"conferido": True})
        verifica("comissario NAO confere o proprio pagamento",
                 r.status_code == 403, str(r.status_code))
        r = ck.patch(f"/pagamentos/{do_comissario.get('id')}", json={"forma": "dinheiro"})
        verifica("mas corrige os dados do que registrou",
                 r.status_code == 200, r.text[:140])
        verifica("e a forma sai sempre escrita do mesmo jeito",
                 r.json().get("forma") == "Dinheiro", r.text[:140])
        r = ck.patch(f"/pagamentos/{do_comissario.get('id')}", json={"forma": "Boleto"})
        verifica("forma que nao e Pix nem Dinheiro e recusada", r.status_code == 422, str(r.status_code))
        r = ck.delete(f"/pagamentos/{do_comissario.get('id')}")
        verifica("comissario NAO apaga pagamento", r.status_code == 403, str(r.status_code))
        r = ck.get("/recebimentos", params={"edicao_id": e1.id})
        verifica("comissario NAO alcanca o financeiro da edicao",
                 r.status_code == 403, str(r.status_code))

        r = cc.delete(f"/pagamentos/{do_comissario.get('id')}")
        verifica("a coordenacao apaga o pagamento de teste",
                 r.status_code == 204, str(r.status_code))

        r = cc.post("/pagamentos", json={
            "padrinho_id": jose["id"], "valor": "180.00", "data": str(date(2026, 11, 10)),
            "forma": "pix", "apadrinhamentos": ids_cesta,
        })
        verifica("um pagamento quita varios apadrinhamentos", r.status_code == 201, r.text[:140])
        pagamento = r.json() if r.status_code == 201 else {}
        verifica("o pagamento guarda os apadrinhamentos que quitou",
                 len(pagamento.get("apadrinhamentos", [])) == 2, str(pagamento.get("apadrinhamentos")))

        r = ck.get(f"/padrinhos/{jose['id']}")
        verifica("total pago reflete os quitados (450 de antes + 180)",
                 r.json()["total_pago"] == "630.00", r.json()["total_pago"])
        pagos = [a for a in r.json()["apadrinhamentos"] if a["pago"]]
        verifica("todos os seis aparecem como pagos", len(pagos) == 6, str(len(pagos)))

        r = cc.post("/pagamentos", json={
            "padrinho_id": jose["id"], "valor": "60.00", "data": str(date(2026, 11, 11)),
            "apadrinhamentos": ids_cesta[:1],
        })
        verifica("recusa quitar duas vezes o mesmo apadrinhamento", r.status_code == 409, str(r.status_code))

        outro = ck.post("/padrinhos", json={"edicao_id": e1.id, "nome": "Outro Doador"}).json()
        r = cc.post("/pagamentos", json={
            "padrinho_id": outro["id"], "valor": "10.00", "data": str(date(2026, 11, 12)),
            "apadrinhamentos": ids_cesta[:1],
        })
        verifica("recusa pagamento com apadrinhamento de outro padrinho", r.status_code == 422, str(r.status_code))

        r = cc.patch(
            f"/pagamentos/{pagamento['id']}",
            json={"observacoes": "Pagou no balcao, comprovante fotografado."},
        )
        verifica("guarda a observacao do pagamento",
                 r.status_code == 200
                 and r.json()["observacoes"] == "Pagou no balcao, comprovante fotografado.",
                 r.text[:140])

        r = cc.patch(f"/pagamentos/{pagamento['id']}", json={"conferido": True})
        verifica("marca o pagamento como conferido", r.status_code == 200 and r.json()["conferido"], r.text[:110])

        r = cc.get("/pagamentos", params={"conferido": "true"})
        verifica("filtra pagamentos conferidos", r.json()["total"] == 1, str(r.json()["total"]))

        # Os cinco do apadrinhar (o do Elias ficou, sem destino, quando o
        # apadrinhamento de prova foi desfeito) e este: nenhum tem comprovante.
        r = cc.get("/pagamentos", params={"comprovante": "false"})
        verifica("acha os pagamentos que ainda nao tem comprovante",
                 r.json()["total"] == 6, str(r.json()["total"]))
        r = cc.get("/pagamentos", params={"comprovante": "true"})
        verifica("e nao confunde com os que ja tem",
                 r.json()["total"] == 0, str(r.json()["total"]))

        print("\nComprovante")
        png = (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00"
            b"\x01\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
        )
        r = cc.post(
            f"/pagamentos/{pagamento['id']}/comprovante",
            files={"arquivo": ("comprovante.png", png, "image/png")},
        )
        verifica("sobe o comprovante", r.status_code == 200, r.text[:140])
        caminho_1 = r.json().get("comprovante_arquivo") if r.status_code == 200 else None
        verifica("o pagamento passa a apontar para o arquivo", bool(caminho_1), str(caminho_1))

        r = cc.get(f"/pagamentos/{pagamento['id']}/comprovante")
        verifica("baixa o comprovante de volta",
                 r.status_code == 200 and r.content == png, str(r.status_code))

        r = cc.post(
            f"/pagamentos/{pagamento['id']}/comprovante",
            files={"arquivo": ("planilha.xlsx", b"nao sou imagem", "application/vnd.ms-excel")},
        )
        verifica("recusa comprovante que nao e imagem nem PDF", r.status_code == 415, str(r.status_code))

        # Trocar o comprovante nao pode deixar o anterior orfao no disco.
        antigo = arquivos.dentro_da_pasta(caminho_1) if caminho_1 else None
        r = cc.post(
            f"/pagamentos/{pagamento['id']}/comprovante",
            files={"arquivo": ("outro.pdf", b"%PDF-1.4 nada", "application/pdf")},
        )
        verifica("troca o comprovante", r.status_code == 200, r.text[:140])
        verifica("o comprovante trocado sai do disco",
                 antigo is not None and not antigo.exists(), str(antigo))

        r = cm.post(
            f"/pagamentos/{pagamento['id']}/comprovante",
            files={"arquivo": ("c.png", png, "image/png")},
        )
        verifica("monitor NAO sobe comprovante", r.status_code == 403, str(r.status_code))
        r = cm.get(f"/pagamentos/{pagamento['id']}/comprovante")
        verifica("monitor NAO baixa comprovante", r.status_code == 403, str(r.status_code))

        print("\nComprovante no Drive Compartilhado")
        import httpx2 as httpx
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import rsa

        from app.config import config as cfg
        from app.servicos import drive

        # Desligado: o comprovante sobe do mesmo jeito, so sem link do Drive.
        cfg.drive_credenciais = ""
        cfg.drive_pasta_id = ""
        r = cc.post(
            f"/pagamentos/{pagamento['id']}/comprovante",
            files={"arquivo": ("c.png", png, "image/png")},
        )
        verifica("Drive desligado: o comprovante sobe assim mesmo", r.status_code == 200, r.text[:140])
        verifica("e nao ha link do Drive",
                 r.json().get("comprovante_drive_link") is None, str(r.json().get("comprovante_drive_link")))

        # Chave de verdade: o codigo assina RS256 e o teste exercita isso.
        chave = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        pem = chave.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        ).decode()
        cfg.drive_credenciais = json.dumps(
            {"client_email": "nl@projeto.iam.gserviceaccount.com", "private_key": pem}
        )
        cfg.drive_pasta_id = "PASTA_DO_EVENTO"
        drive.esquecer_token()

        vistos = {}

        def google_ok(req):
            if req.url.host == "oauth2.googleapis.com":
                return httpx.Response(200, json={"access_token": "TOK", "expires_in": 3600})
            vistos["params"] = dict(req.url.params)
            vistos["auth"] = req.headers.get("authorization")
            vistos["corpo"] = req.content
            return httpx.Response(
                200, json={"id": "DRIVE_1", "webViewLink": "https://drive.google.com/file/d/DRIVE_1"}
            )

        original = drive._cliente
        drive._cliente = lambda: httpx.Client(transport=httpx.MockTransport(google_ok))
        try:
            r = cc.post(
                f"/pagamentos/{pagamento['id']}/comprovante",
                files={"arquivo": ("c.png", png, "image/png")},
            )
            verifica("Drive ligado: sobe e devolve o link", r.status_code == 200, r.text[:140])
            verifica("o link do Drive volta na resposta",
                     r.json().get("comprovante_drive_link", "").endswith("DRIVE_1"),
                     str(r.json().get("comprovante_drive_link")))
            verifica("usou supportsAllDrives (senao nao enxerga Drive Compartilhado)",
                     vistos.get("params", {}).get("supportsAllDrives") == "true", str(vistos.get("params")))
            verifica("mandou o token no cabecalho", vistos.get("auth") == "Bearer TOK", str(vistos.get("auth")))
            verifica("gravou dentro da pasta configurada",
                     b"PASTA_DO_EVENTO" in vistos.get("corpo", b""), "pasta ausente no corpo")
            verifica("o nome do arquivo leva cidade e ano",
                     b"ZZ_PAD_FORTALEZA_2026" in vistos.get("corpo", b""), "nome sem cidade/ano")

            # Falha do Drive nao pode derrubar o comprovante.
            drive.esquecer_token()

            def google_sem_cota(req):
                if req.url.host == "oauth2.googleapis.com":
                    return httpx.Response(200, json={"access_token": "TOK", "expires_in": 3600})
                return httpx.Response(
                    403, json={"error": {"errors": [{"reason": "storageQuotaExceeded"}]}}
                )

            drive._cliente = lambda: httpx.Client(transport=httpx.MockTransport(google_sem_cota))
            r = cc.post(
                f"/pagamentos/{pagamento['id']}/comprovante",
                files={"arquivo": ("c.png", png, "image/png")},
            )
            verifica("Drive falhando: o comprovante AINDA sobe", r.status_code == 200, r.text[:140])
            verifica("e o link fica vazio",
                     r.json().get("comprovante_drive_link") is None, str(r.json().get("comprovante_drive_link")))
            verifica("o arquivo local continua la",
                     bool(r.json().get("comprovante_arquivo")), str(r.json().get("comprovante_arquivo")))

            caiu = db.scalar(
                select(LogAtividade).where(LogAtividade.acao == "comprovante_drive_falhou")
                .order_by(LogAtividade.id.desc())
            )
            verifica("a falha ficou registrada no log", caiu is not None)
            verifica("com a explicacao do Drive Compartilhado",
                     caiu is not None and "Drive Compartilhado" in (caiu.detalhes or {}).get("erro", ""),
                     str((caiu.detalhes or {}).get("erro") if caiu else None))
        finally:
            drive._cliente = original
            drive.esquecer_token()
            cfg.drive_credenciais = ""
            cfg.drive_pasta_id = ""

        print("\nRemocao")
        r = ck.delete(f"/apadrinhamentos/{ids_cesta[0]}")
        verifica("recusa apagar apadrinhamento ja pago", r.status_code == 409, str(r.status_code))

        r = cc.delete(f"/pagamentos/{pagamento['id']}")
        verifica("apaga o pagamento", r.status_code == 204, str(r.status_code))

        r = ck.get(f"/padrinhos/{jose['id']}")
        ids_na_ficha = {a["id"] for a in r.json()["apadrinhamentos"]}
        verifica("apagar o pagamento desfaz os apadrinhamentos que ele pagava",
                 not (set(ids_cesta) & ids_na_ficha), str(ids_na_ficha))
        verifica("e o pago do padrinho volta ao de antes",
                 r.json()["total_pago"] == "450.00", r.json()["total_pago"])

        # As criancas voltam a ficar livres: o pagamento desfeito nao deixa
        # promessa para tras. A promessa do Elias e refeita para os blocos de
        # baixo, que provam o agradecimento de quem ainda nao pagou.
        ids_cesta = [None, prometer(elias, jose["id"], "cesta", 120, coord.id)]

        print("\nVisibilidade do caso entre cidades")
        # Um comissario so de Caucaia deve enxergar o padrinho de Fortaleza que
        # apadrinhou uma crianca de Caucaia.
        so_caucaia = usuario("SoCaucaia", "Comissarios - comissario", [e2.id])
        db.commit()
        cs = TestClient(app); entrar(cs, so_caucaia.email)

        r = cs.get("/padrinhos")
        nomes = [p["nome"] for p in r.json()["itens"]]
        verifica("comissario de Caucaia ve o padrinho de Fortaleza que apadrinhou crianca dele",
                 "Jose Doador" in nomes, str(nomes))
        verifica("mas nao ve o padrinho sem ligacao com a cidade dele",
                 "Outro Doador" not in nomes, str(nomes))

        print("\nAgradecimento")
        vivos = ck.get(f"/padrinhos/{jose['id']}").json()["apadrinhamentos"]
        de_ana = [a for a in vivos if a["crianca_id"] == ana.id][0]

        # Promessa nao e apadrinhamento: o cartao AGRADECE, e nao ha o que
        # agradecer antes do dinheiro. A do Elias ficou sem pagamento quando o
        # bloco acima apagou o pagamento que a quitava. A promessa e da
        # coordenacao (o comissario nao mexe no que nao e dele), entao quem
        # pede e ela.
        promessa = ids_cesta[1]
        r = cc.get(f"/apadrinhamentos/{promessa}/agradecimento")
        verifica("promessa sem pagamento nao gera cartao", r.status_code == 409, str(r.status_code))
        verifica("e a recusa explica o que falta",
                 "pagamento" in r.text.lower(), r.text[:140])
        r = cc.post(f"/apadrinhamentos/{promessa}/agradecimento/enviar")
        verifica("nem envia pelo WhatsApp", r.status_code == 409, str(r.status_code))

        # Registrado o pagamento, a mesma promessa passa a valer.
        r = cc.post("/pagamentos", json={
            "padrinho_id": jose["id"], "valor": "120.00", "data": str(date(2026, 11, 20)),
            "apadrinhamentos": [promessa],
        })
        verifica("a coordenacao registra o pagamento da promessa",
                 r.status_code == 201, r.text[:140])
        r = cc.get(f"/apadrinhamentos/{promessa}/agradecimento")
        verifica("e a promessa paga passa a gerar o cartao", r.status_code == 200, str(r.status_code))
        r = ck.get(f"/apadrinhamentos/{promessa}/agradecimento")
        verifica("mas o comissario nao baixa o agradecimento de apadrinhamento que nao e dele",
                 r.status_code == 403, str(r.status_code))

        r = ck.get(f"/apadrinhamentos/{de_ana['id']}/agradecimento")
        verifica("gera o cartao", r.status_code == 200, r.text[:110])
        verifica("responde PNG", r.headers.get("content-type") == "image/png",
                 str(r.headers.get("content-type")))
        disposicao = r.headers.get("content-disposition", "")
        verifica("baixa como anexo", "attachment" in disposicao, disposicao)
        verifica("arquivo e CODIGO_PRIMEIRO_NOME_PAD_PRIMEIRO_NOME_DO_PADRINHO.png",
                 f'filename="{ana.codigo}_ANA_PAD_JOSE.png"' in disposicao, disposicao)
        verifica("nome do arquivo e ASCII puro, sem espaco",
                 disposicao.isascii() and " " not in disposicao.split('filename="')[-1],
                 disposicao)

        if r.status_code == 200:
            from io import BytesIO
            from PIL import Image
            img = Image.open(BytesIO(r.content))
            verifica("PNG abre e tem tamanho de arte", img.size[0] >= 800 and img.size[1] >= 800,
                     str(img.size))

        r = ck.get("/apadrinhamentos/99999999/agradecimento")
        verifica("apadrinhamento inexistente da 404", r.status_code == 404, str(r.status_code))

        # O cartao leva nome, codigo e instituicao: exige ver_criancas na
        # edicao DA CRIANCA, e nao so ver_padrinhos.
        r = cm.get(f"/apadrinhamentos/{de_ana['id']}/agradecimento")
        verifica("monitor (sem ver_padrinhos) nao baixa cartao",
                 r.status_code == 403, str(r.status_code))

        print("\nTodos os cartoes do padrinho de uma vez")
        r = ck.get(f"/padrinhos/{jose['id']}/agradecimentos")
        verifica("baixa o ZIP dos cartoes", r.status_code == 200, r.text[:140])
        if r.status_code == 200:
            import zipfile
            from io import BytesIO
            disposicao = r.headers.get("content-disposition", "")
            verifica("como AGRADECIMENTOS_NOME_DO_PADRINHO.zip",
                     'filename="AGRADECIMENTOS_' in disposicao and disposicao.endswith('.zip"'),
                     disposicao)
            nomes_zip = zipfile.ZipFile(BytesIO(r.content)).namelist()
            pagos = {a["crianca_codigo"] for a in
                     ck.get(f"/padrinhos/{jose['id']}").json()["apadrinhamentos"]
                     if a["pago"] and a["comissario_id"] == comissario.id}
            verifica("um cartao por crianca paga, so as pagas e so as do comissario",
                     sorted(n.split("_")[0] for n in nomes_zip) == sorted(pagos),
                     f"{nomes_zip} x {pagos}")

        r = cm.get(f"/padrinhos/{jose['id']}/agradecimentos")
        verifica("monitor (sem ver_padrinhos) nao baixa o ZIP",
                 r.status_code == 403, str(r.status_code))
        r = ck.get("/padrinhos/99999999/agradecimentos")
        verifica("padrinho inexistente da 404", r.status_code == 404, str(r.status_code))

        print("\nEnvio pelo WhatsApp (Cloud API)")
        import httpx2 as httpx
        from app.config import config as cfg
        from app.servicos import whatsapp as ws

        verifica("numero brasileiro ganha o 55",
                 ws.telefone_e164("(27) 99999-8888") == "5527999998888",
                 str(ws.telefone_e164("(27) 99999-8888")))
        verifica("numero que ja tem 55 passa intacto",
                 ws.telefone_e164("5527999998888") == "5527999998888")
        verifica("numero curto demais e recusado", ws.telefone_e164("99998888") is None)

        # Desligado: a rota avisa em vez de estourar.
        cfg.whatsapp_token = ""
        cfg.whatsapp_phone_number_id = ""
        r = ck.post(f"/apadrinhamentos/{de_ana['id']}/agradecimento/enviar")
        verifica("sem credenciais, responde 503 e explica", r.status_code == 503, r.text[:120])

        cfg.whatsapp_token = "TOKEN_DE_TESTE"
        cfg.whatsapp_phone_number_id = "999"

        # A Meta nunca e chamada de verdade: trocamos o transporte.
        chamadas = []

        def meta_ok(req):
            chamadas.append(req.url.path)
            if req.url.path.endswith("/media"):
                return httpx.Response(200, json={"id": "MEDIA_1"})
            return httpx.Response(200, json={"messages": [{"id": "wamid.TESTE"}]})

        original = ws._cliente
        ws._cliente = lambda: httpx.Client(transport=httpx.MockTransport(meta_ok))
        try:
            r = ck.post(f"/apadrinhamentos/{de_ana['id']}/agradecimento/enviar")
            verifica("envia o cartao", r.status_code == 200, r.text[:130])
            if r.status_code == 200:
                verifica("devolve o id da mensagem",
                         r.json()["mensagem_id"] == "wamid.TESTE", r.text[:110])
                verifica("status enviado", r.json()["status"] == "enviado")
            verifica("subiu a imagem antes de mandar o template",
                     len(chamadas) == 2 and chamadas[0].endswith("/media")
                     and chamadas[1].endswith("/messages"), str(chamadas))

            r = ck.get(f"/padrinhos/{jose['id']}")
            do_cartao = [a for a in r.json()["apadrinhamentos"] if a["id"] == de_ana["id"]][0]
            verifica("a tela passa a mostrar que o cartao foi enviado",
                     do_cartao["cartao_status"] == "enviado", str(do_cartao["cartao_status"]))
        finally:
            ws._cliente = original

        # Falha da Meta: o erro e traduzido e a tentativa fica gravada.
        def meta_falha(req):
            if req.url.path.endswith("/media"):
                return httpx.Response(200, json={"id": "MEDIA_2"})
            return httpx.Response(400, json={"error": {"code": 131026,
                                                       "message": "Receiver incapable"}})

        ws._cliente = lambda: httpx.Client(transport=httpx.MockTransport(meta_falha))
        try:
            r = ck.post(f"/apadrinhamentos/{de_ana['id']}/agradecimento/enviar")
            verifica("falha da Meta vira 502", r.status_code == 502, str(r.status_code))
            verifica("erro traduzido para portugues",
                     "nao tem WhatsApp" in r.json().get("detail", ""), r.text[:130])

            envios = db.scalars(
                select(EnvioCartao).where(EnvioCartao.apadrinhamento_id == de_ana["id"])
            ).all()
            verifica("as duas tentativas ficaram gravadas", len(envios) == 2, str(len(envios)))
            verifica("uma enviada e uma falhada",
                     sorted(e.status for e in envios) == ["enviado", "falhou"],
                     str([e.status for e in envios]))
        finally:
            ws._cliente = original
            cfg.whatsapp_token = ""
            cfg.whatsapp_phone_number_id = ""

        print("\nPermissoes")
        r = cm.get("/padrinhos")
        verifica("monitor NAO ve padrinhos", r.status_code == 403, str(r.status_code))
        r = cm.get("/pagamentos")
        verifica("monitor NAO ve pagamentos", r.status_code == 403, str(r.status_code))

        print("\nDesfazer engano de captacao (so a coordenacao)")
        # Um apadrinhamento pago, ligado por engano. Quem capta nao desfaz: o
        # dinheiro ja entrou, e isso deixou de ser correcao de digitacao.
        # Tem de ser um apadrinhamento DELE: num do colega quem barraria seria
        # a regra de dono, e o que esta sob prova aqui e a do pagamento.
        dele = [
            a for a in ck.get(f"/padrinhos/{jose['id']}").json()["apadrinhamentos"]
            if a["comissario_id"] == comissario.id
        ]
        verifica("ha apadrinhamento do proprio comissario para a prova", bool(dele), "nenhum")
        alvo = dele[0]["id"]
        verifica("o apadrinhamento errado ja nasceu pago", dele[0]["pago"] is True, str(dele[0]))

        r = ck.delete(f"/apadrinhamentos/{alvo}")
        verifica("comissario NAO desfaz apadrinhamento pago",
                 r.status_code == 409, str(r.status_code))
        verifica("e a recusa manda procurar a coordenacao",
                 "coordenacao" in r.text.lower(), r.text[:140])

        antes = len(cc.get("/pagamentos", params={"padrinho_id": jose["id"]}).json()["itens"])
        r = cc.delete(f"/apadrinhamentos/{alvo}")
        verifica("a coordenacao desfaz", r.status_code == 204, str(r.status_code))

        # O PAGAMENTO fica: o dinheiro entrou de verdade, o que foi engano e a
        # crianca a que ele foi ligado. Apagar junto sumiria com uma entrada
        # real do caixa.
        depois = cc.get("/pagamentos", params={"padrinho_id": jose["id"]}).json()["itens"]
        verifica("e o pagamento continua no caixa", len(depois) == antes, f"{antes} -> {len(depois)}")
        verifica("so que sem destino", all(alvo not in p["apadrinhamentos"] for p in depois),
                 str([p["apadrinhamentos"] for p in depois]))

        print("\nApagar o cadastro do padrinho")
        r = ck.get(f"/padrinhos/{jose['id']}/dependencias")
        verifica("comissario NAO ve o que cai junto", r.status_code == 403, str(r.status_code))

        r = cc.get(f"/padrinhos/{jose['id']}/dependencias")
        verifica("a coordenacao ve a conta antes", r.status_code == 200, r.text[:140])
        conta = {i["chave"]: i["quantidade"] for i in r.json()["itens"]}
        verifica("e a conta inclui apadrinhamentos e pagamentos",
                 conta.get("apadrinhamentos", 0) > 0 and conta.get("pagamentos", 0) > 0,
                 str(conta))
        # A crianca NAO cai: ela volta a poder ser apadrinhada, que e o ponto.
        verifica("e NAO leva crianca nenhuma", conta.get("criancas", 0) == 0, str(conta))

        r = ck.delete(f"/padrinhos/{jose['id']}")
        verifica("comissario NAO apaga padrinho", r.status_code == 403, str(r.status_code))

        r = cc.delete(f"/padrinhos/{jose['id']}")
        verifica("a coordenacao apaga", r.status_code == 204, str(r.status_code))
        r = ck.get(f"/padrinhos/{jose['id']}")
        verifica("e o padrinho some", r.status_code == 404, str(r.status_code))

        # A crianca continua de pe e livre para ser apadrinhada de novo.
        db.expire_all()
        verifica("a crianca continua cadastrada", db.get(Crianca, ana.id) is not None)
        verifica("e sem apadrinhamento nenhum preso a ela",
                 db.scalar(select(func.count()).select_from(Apadrinhamento)
                           .where(Apadrinhamento.crianca_id == ana.id)) == 0)

        print("\nCada comissario mexe no que e dele")

        # Duda e do colega: o apadrinhamento nasce no nome dele.
        r = ccol.post("/padrinhos", json={"edicao_id": e1.id, "nome": f"{MARCA} Doador do Colega"})
        do_colega = r.json()
        r = apadrinhar(ccol, do_colega["id"], (duda.id, "festa"))
        verifica("o colega apadrinha a crianca dele", r.status_code == 201, r.text[:140])
        r = apadrinhar(ck, do_colega["id"], (duda.id, "cesta"))
        verifica("e o outro comissario nao apadrinha a crianca do colega",
                 r.status_code == 403, str(r.status_code))
        # Uma promessa antiga do colega, para provar a regra de dono tambem no
        # quitar.
        alheio = prometer(duda, do_colega["id"], "cesta", 120, colega.id)

        r = ck.patch(f"/apadrinhamentos/{alheio}", json={"valor": "999.00"})
        verifica("o outro comissario NAO edita o apadrinhamento do colega",
                 r.status_code == 403, str(r.status_code))
        r = ck.delete(f"/apadrinhamentos/{alheio}")
        verifica("nem desfaz", r.status_code == 403, str(r.status_code))
        r = ck.post("/pagamentos", json={
            "padrinho_id": do_colega["id"], "valor": "120.00", "data": str(date(2026, 11, 26)),
            "apadrinhamentos": [alheio],
        })
        verifica("nem quita com um pagamento", r.status_code == 403, str(r.status_code))

        # O cadastro do padrinho e de quem o trouxe: o outro comissario
        # apadrinha para ele, mas nao muda as informacoes dele.
        r = ck.patch(f"/padrinhos/{do_colega['id']}", json={"whatsapp": "85988887777"})
        verifica("o outro comissario NAO edita o cadastro do padrinho do colega",
                 r.status_code == 403, r.text[:140])
        verifica("o padrinho diz quem o cadastrou",
                 do_colega.get("criado_por_id") == colega.id, str(do_colega.get("criado_por_id")))
        verifica("e o nome de quem cadastrou, para a ficha",
                 do_colega.get("criado_por") == colega.nome, str(do_colega.get("criado_por")))
        r = ccol.patch(f"/padrinhos/{do_colega['id']}", json={"whatsapp": "85988887777"})
        verifica("quem cadastrou edita", r.status_code == 200, r.text[:140])
        r = ccap.patch(f"/padrinhos/{do_colega['id']}", json={"observacoes": "conferido"})
        verifica("e a coordenacao da captacao tambem", r.status_code == 200, r.text[:140])
        r = apadrinhar(ck, do_colega["id"], (ana.id, "cesta"))
        verifica("mas o outro comissario ainda apadrinha para ele",
                 r.status_code == 201, r.text[:140])

        # O que e do colega no mesmo padrinho: agradecimento, WhatsApp e
        # comprovante sao de quem registrou (e da coordenacao).
        ficha = ccol.get(f"/padrinhos/{do_colega['id']}").json()
        festa_colega = next(a for a in ficha["apadrinhamentos"]
                            if a["crianca_id"] == duda.id and a["tipo"] == "festa")
        cesta_minha = next(a for a in ficha["apadrinhamentos"] if a["crianca_id"] == ana.id)
        r = ck.get(f"/apadrinhamentos/{festa_colega['id']}/agradecimento")
        verifica("o outro comissario NAO baixa o agradecimento do colega",
                 r.status_code == 403, str(r.status_code))
        r = ck.post(f"/apadrinhamentos/{festa_colega['id']}/agradecimento/enviar")
        verifica("nem manda pelo WhatsApp", r.status_code == 403, str(r.status_code))
        r = ck.get(f"/apadrinhamentos/{cesta_minha['id']}/agradecimento")
        verifica("mas baixa o do apadrinhamento dele, no mesmo padrinho",
                 r.status_code == 200, str(r.status_code))
        r = ccol.get(f"/apadrinhamentos/{festa_colega['id']}/agradecimento")
        verifica("o colega baixa o dele", r.status_code == 200, str(r.status_code))
        r = ccap.get(f"/apadrinhamentos/{festa_colega['id']}/agradecimento")
        verifica("e a coordenacao da captacao baixa qualquer um",
                 r.status_code == 200, str(r.status_code))
        r = ck.get(f"/padrinhos/{do_colega['id']}/agradecimentos")
        import zipfile as _zip
        from io import BytesIO as _B
        no_zip = (sorted(n.split("_")[0] for n in _zip.ZipFile(_B(r.content)).namelist())
                  if r.status_code == 200 else [])
        verifica("no ZIP do comissario so entram os agradecimentos dele",
                 no_zip == [ana.codigo], str(no_zip))

        pag_colega = db.get(Apadrinhamento, festa_colega["id"]).pagamento_id
        r = ck.post(f"/pagamentos/{pag_colega}/comprovante",
                    files={"arquivo": ("c.pdf", b"%PDF-1.4 teste", "application/pdf")})
        verifica("o outro comissario NAO troca o comprovante do colega",
                 r.status_code == 403, str(r.status_code))
        r = ck.get(f"/pagamentos/{pag_colega}/comprovante")
        verifica("nem baixa", r.status_code == 403, str(r.status_code))
        r = ck.patch(f"/pagamentos/{pag_colega}", json={"observacoes": "x"})
        verifica("nem edita o pagamento", r.status_code == 403, str(r.status_code))
        r = ck.get("/pagamentos", params={"padrinho_id": do_colega["id"]})
        por_id = {p["id"]: p for p in r.json()["itens"]} if r.status_code == 200 else {}
        verifica("mas ve na lista que o colega registrou o pagamento, sem poder mexer",
                 pag_colega in por_id and por_id[pag_colega]["meu"] is False
                 and por_id[pag_colega]["registrado_por"] == colega.nome
                 and por_id[pag_colega]["comprovante_drive_link"] is None,
                 str(por_id.get(pag_colega))[:200])
        verifica("e o pagamento dele vem como dele",
                 any(p["meu"] for p in por_id.values() if p["id"] != pag_colega),
                 str(list(por_id.values()))[:200])
        r = ck.get("/padrinhos", params={"edicao_id": e1.id, "registrado_por": colega.id,
                                         "por_pagina": 200})
        ids_colega = {p["id"] for p in r.json()["itens"]}
        verifica("filtra os padrinhos em que o colega registrou apadrinhamento",
                 do_colega["id"] in ids_colega and jose["id"] not in ids_colega, str(ids_colega))
        r = ck.get("/padrinhos", params={"edicao_id": e1.id, "registrado_por": comissario.id,
                                         "por_pagina": 200})
        ids_meus = {p["id"] for p in r.json()["itens"]}
        verifica("e os dele incluem o padrinho do colega em que ele tambem apadrinhou",
                 do_colega["id"] in ids_meus, str(ids_meus))
        r = ccap.get("/pagamentos", params={"padrinho_id": do_colega["id"]})
        verifica("a coordenacao da captacao ve todos",
                 r.status_code == 200 and pag_colega in [p["id"] for p in r.json()["itens"]],
                 r.text[:140])

        # Quem coordena a captacao passa por cima dos dois.
        r = ccap.patch(f"/apadrinhamentos/{alheio}", json={"valor": "130.00"})
        verifica("a coordenacao da captacao edita o apadrinhamento de qualquer um",
                 r.status_code == 200, r.text[:140])
        r = ccap.post("/pagamentos", json={
            "padrinho_id": do_colega["id"], "valor": "130.00", "data": str(date(2026, 11, 26)),
            "apadrinhamentos": [alheio],
        })
        verifica("e quita o apadrinhamento de qualquer um", r.status_code == 201, r.text[:140])

        print("\nObservacao do comissario sobre a crianca")
        r = ck.patch(f"/criancas/{ana.id}/observacao-comissario", json={"texto": "  Mae pediu tamanho 8  "})
        verifica("o comissario escreve sobre a crianca dele",
                 r.status_code == 200 and r.json()["observacao_comissario"] == "Mae pediu tamanho 8",
                 r.text[:160])
        r = ck.patch(f"/criancas/{duda.id}/observacao-comissario", json={"texto": "x"})
        verifica("mas nao sobre a do colega", r.status_code == 404, str(r.status_code))
        r = cm.patch(f"/criancas/{ana.id}/observacao-comissario", json={"texto": "x"})
        verifica("o monitor nao escreve", r.status_code == 403, str(r.status_code))
        r = ck.get("/criancas", params={"edicao_id": e1.id})
        dela = next((c for c in r.json()["itens"] if c["id"] == ana.id), {})
        verifica("e a observacao aparece na lista",
                 dela.get("observacao_comissario") == "Mae pediu tamanho 8", str(dela)[:160])
        r = ck.patch(f"/criancas/{ana.id}/observacao-comissario", json={"texto": "   "})
        verifica("apagar o texto limpa a observacao",
                 r.json()["observacao_comissario"] is None, r.text[:160])

        print("\nA coordenacao da captacao alcanca a edicao inteira")
        r = ccap.get("/criancas", params={"edicao_id": e1.id})
        nomes = {i["id"] for i in r.json()["itens"]} if r.status_code == 200 else set()
        verifica("ve crianca de comissario nenhum e de todos",
                 {ana.id, duda.id, elias.id} <= nomes, str(len(nomes)))

        r = ccap.patch(f"/criancas/{elias.id}", json={"comissario_id": comissario.id})
        verifica("atribui responsavel a uma crianca sem dono",
                 r.status_code == 200, r.text[:140])
        if r.status_code == 200:
            verifica("e o nome entra na linha", r.json()["comissario_id"] == comissario.id)

        r = ccap.patch(f"/criancas/{elias.id}", json={"nome": "Nome Trocado"})
        verifica("mas NAO renomeia a crianca (nao tem editar_criancas)",
                 r.status_code == 404, str(r.status_code))

        r = ck.patch(f"/criancas/{ana.id}", json={"comissario_id": colega.id})
        verifica("o comissario de base nao redistribui a lista",
                 r.status_code == 403, str(r.status_code))

        print("\nO mesmo envio chegando duas vezes (a conexao caiu e a pessoa clicou de novo)")
        fabio = Crianca(edicao_id=e1.id, instituicao_id=i1.id, codigo="005", nome="Fabio Melo",
                        idade=6, sexo="M")
        db.add(fabio); db.commit()

        corpo = {"edicao_id": e1.id, "nome": "Gilda Repetida", "chave_envio": "ZZ-padrinho-1"}
        r1 = cc.post("/padrinhos", json=corpo)
        r2 = cc.post("/padrinhos", json=corpo)
        verifica("o padrinho repetido devolve o mesmo cadastro",
                 r1.status_code == 201 and r2.status_code == 201
                 and r1.json()["id"] == r2.json()["id"], f"{r1.text[:80]} | {r2.text[:80]}")
        gilda = r1.json()["id"] if r1.status_code == 201 else None
        verifica("e nao cria um segundo",
                 db.scalar(select(func.count()).select_from(Padrinho)
                           .where(Padrinho.nome == "Gilda Repetida")) == 1)

        corpo = {"criancas": [{"crianca_id": fabio.id, "tipo": "cesta"}],
                 "data": "2026-11-09", "forma": "pix", "chave_envio": "ZZ-apadrinhar-1"}
        r1 = cc.post(f"/padrinhos/{gilda}/apadrinhar", json=corpo)
        r2 = cc.post(f"/padrinhos/{gilda}/apadrinhar", json=corpo)
        verifica("o apadrinhar repetido responde como da primeira vez, e nao 'ja tem padrinho'",
                 r1.status_code == 201 and r2.status_code == 201
                 and r1.json()["ultimo_pagamento_id"] == r2.json()["ultimo_pagamento_id"],
                 f"{r1.text[:80]} | {r2.text[:80]}")
        verifica("e o dinheiro entra uma vez so",
                 db.scalar(select(func.count()).select_from(Pagamento)
                           .where(Pagamento.padrinho_id == gilda)) == 1)
        outro = cc.post("/padrinhos", json={"edicao_id": e1.id, "nome": "Hugo Outro"}).json()["id"]
        r = cc.post(f"/padrinhos/{outro}/apadrinhar", json=corpo)
        verifica("a mesma chave para outro padrinho e recusada", r.status_code == 409, str(r.status_code))

        r = cc.delete(f"/criancas/{fabio.id}")
        verifica("crianca apadrinhada e paga nao pode ser apagada",
                 r.status_code == 409 and "desistencia" in r.text, r.text[:160])

    finally:
        limpar(db, log_inicial)
        db.close()

    print(f"\n{ok} verificacoes ok, {len(falhas)} falha(s)")
    if falhas:
        for f in falhas:
            print("  -", f)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
