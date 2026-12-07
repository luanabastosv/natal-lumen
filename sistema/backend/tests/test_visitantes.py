"""Testa o credenciamento e as fotos do evento: os dois QR Codes, o check-in e a planilha.

  1. o QR da entrada abre sem sessao e grava o check-in (voluntario ou
     visitante); o mesmo WhatsApp na mesma edicao nao duplica; dado ruim e
     sem o aceite da LGPD sao recusados; cada dia conta uma vez (o sabado
     nao some quando a pessoa volta no domingo);
  2. a pagina das fotos nao pergunta nada: entrega o link (nulo enquanto a
     galeria nao estiver pronta);
  3. a planilha, o QR Code e o link sao so da coordenacao geral: o monitor e
     quem nao esta logado levam 403/401; a coordenacao de outra edicao, 403;
  4. um QR Code por edicao (os dois dias): o de 2027 nao abre 2026;
  5. o convite antes das fotos: o "faltam" do painel (sem desistentes, so o
     pago, festa so quando aberta) e o link do WhatsApp da coordenacao;
  6. cada edicao abre o credenciamento so nos dias do SEU evento: antes avisa
     quando abre (409), depois diz encerrado (410); as fotos abrem sempre.

Rodar com:  python -m tests.test_visitantes
"""

import re
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select

from app.config import config
from app.database import SessionLocal
from app.main import app
from app.models import (
    Apadrinhamento,
    Cidade,
    Crianca,
    DiaEvento,
    Edicao,
    Instituicao,
    LogAtividade,
    Padrinho,
    Pagamento,
    Perfil,
    TokenAcesso,
    Usuario,
    UsuarioEdicao,
    UsuarioInstituicao,
    Visitante,
    VisitanteDia,
)
from app.seguranca.senhas import gerar_hash

MARCA = "ZZ_VIS"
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
            db.execute(delete(Visitante).where(Visitante.edicao_id.in_(eds)))
            cris = select(Crianca.id).where(Crianca.edicao_id.in_(eds))
            pads = select(Padrinho.id).where(Padrinho.edicao_id.in_(eds))
            db.execute(delete(Apadrinhamento).where(Apadrinhamento.crianca_id.in_(cris)))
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
    # O credenciamento so abre nos dias do evento da edicao; aqui ele abre em
    # qualquer dia (como no .env de quem testa), e os dias sao testados no fim.
    sempre_aberto_antes = config.checkin_sempre_aberto
    config.checkin_sempre_aberto = True
    db = SessionLocal()
    log_inicial = db.scalar(select(func.max(LogAtividade.id))) or 0
    limpar(db)
    perfis = {p.nome: p for p in db.scalars(select(Perfil)).all()}

    cidade = Cidade(nome=f"{MARCA} Cidade", uf="CE"); db.add(cidade); db.flush()
    edicao = Edicao(cidade_id=cidade.id, ano=2026, nome=f"{MARCA} Natal Lumen 2026",
                    valor_cesta=120, valor_festa=60); db.add(edicao); db.flush()
    outra = Edicao(cidade_id=cidade.id, ano=2027, nome=f"{MARCA} Natal Lumen 2027",
                   valor_cesta=120, valor_festa=60); db.add(outra); db.flush()
    inst = Instituicao(cidade_id=cidade.id, nome=f"{MARCA} Escola"); db.add(inst); db.flush()

    def checkin(cliente, cod, nome, whatsapp, membro=False, nascimento="1990-05-17", aceite=True):
        return cliente.post(f"/visitantes/publico/{cod}", json={
            "nome": nome, "nascimento": nascimento, "whatsapp": whatsapp,
            "membro": membro, "consentimento": aceite})

    def usuario(sufixo, perfil, ed, instituicoes=()):
        u = Usuario(nome=f"{MARCA} {sufixo}", email=f"{MARCA.lower()}.{sufixo.lower()}@exemplo.org",
                    senha_hash=gerar_hash(SENHA))
        db.add(u); db.flush()
        v = UsuarioEdicao(usuario_id=u.id, edicao_id=ed.id, perfil_id=perfis[perfil].id)
        db.add(v); db.flush()
        for i in instituicoes:
            db.add(UsuarioInstituicao(usuario_edicao_id=v.id, instituicao_id=i))
        return u

    coord = usuario("Coord", "Coordenacao", edicao)
    coord27 = usuario("Coord27", "Coordenacao", outra)
    monitor = usuario("Monitor", "Monitoria - monitores", edicao, [inst.id])
    db.commit()

    try:
        cc = TestClient(app); entrar(cc, coord.email)
        c27 = TestClient(app); entrar(c27, coord27.email)
        cm = TestClient(app); entrar(cm, monitor.email)
        anon = TestClient(app)

        print("\nO painel cria o codigo do QR Code")
        r = cc.get("/visitantes", params={"edicao_id": edicao.id})
        verifica("a coordenacao abre a tela", r.status_code == 200, f"{r.status_code} {r.text[:200]}")
        cod = r.json().get("codigo_fotos", "") if r.status_code == 200 else ""
        verifica("um codigo so para a edicao, pelo ano", cod.startswith("nl26"), cod)
        verifica("com um pedaco sorteado: o codigo nao se adivinha pelo ano",
                 re.fullmatch(r"nl26-[a-hj-km-np-z2-9]{6}", cod) is not None, cod)
        verifica("o QR das fotos leva a /acesso/f/",
                 r.json().get("endereco_fotos", "").endswith(f"/acesso/f/{cod}"), r.text[:200])
        verifica("o QR da entrada leva a /acesso/c/",
                 r.json().get("endereco_credenciamento", "").endswith(f"/acesso/c/{cod}"), r.text[:200])
        r = cc.get("/visitantes", params={"edicao_id": edicao.id})
        verifica("abrir de novo nao troca o codigo (pode estar impresso)",
                 r.json()["codigo_fotos"] == cod)

        print("\nA pagina publica")
        r = anon.get(f"/visitantes/publico/{cod}")
        verifica("abre sem sessao", r.status_code == 200, r.text[:200])
        verifica("e nao entrega o link das fotos antes do cadastro", "link" not in r.text, r.text[:200])
        r = anon.get("/visitantes/publico/nao-existe")
        verifica("codigo que nao existe: 404", r.status_code == 404, str(r.status_code))

        r = checkin(anon, cod, "  Luana   Bastos ", "(85) 98888-7777", membro=True)
        verifica("o check-in grava", r.status_code == 200, r.text[:200])
        verifica("e devolve a tela do voluntario, com nome e hora",
                 r.json().get("voluntario") is True and r.json().get("nome") == "Luana Bastos"
                 and " às " in r.json().get("checkin_em", ""), r.text)
        verifica("o check-in nao entrega o link das fotos", "link" not in r.text, r.text[:200])
        v = db.scalar(select(Visitante).where(Visitante.edicao_id == edicao.id))
        verifica("nome limpo, WhatsApp so com digitos, nascimento e aceite gravados",
                 v is not None and v.nome == "Luana Bastos" and v.celular == "85988887777"
                 and v.nascimento == date(1990, 5, 17) and v.voluntario is True
                 and v.consentimento_em is not None and v.checkin_em is not None,
                 f"{v and v.nome!r} {v and v.celular!r} {v and v.nascimento}")

        r = checkin(anon, cod, "MARIA DA silva souza", "85 9 1234 5678")
        verifica("o nome sai com maiuscula em cada nome (e 'da' minusculo)",
                 r.json().get("nome") == "Maria da Silva Souza", r.text)
        db.execute(delete(Visitante).where(Visitante.celular == "85912345678")); db.commit()

        r = checkin(anon, cod, "Luana B.", "85 9 8888 7777", membro=False)
        db.expire_all()
        n = db.scalar(select(func.count()).where(Visitante.edicao_id == edicao.id))
        v = db.scalar(select(Visitante).where(Visitante.edicao_id == edicao.id))
        verifica("o mesmo WhatsApp nao duplica, so atualiza os dados",
                 r.status_code == 200 and n == 1 and v.nome == "Luana B." and v.voluntario is False,
                 f"{n} {v.nome}")
        verifica("quem diz que nao e membro e visitante (tela azul)",
                 r.json().get("voluntario") is False, r.text)

        dias = db.scalars(select(VisitanteDia).where(VisitanteDia.visitante_id == v.id)).all()
        verifica("dois check-ins no mesmo dia contam um dia so", len(dias) == 1, str(len(dias)))
        ontem = dias[0].data - timedelta(days=1)
        dias[0].data = ontem; db.commit()
        checkin(anon, cod, "Luana B.", "85988887777", membro=False)
        db.expire_all()
        datas = sorted(d.data for d in db.scalars(
            select(VisitanteDia).where(VisitanteDia.visitante_id == v.id)))
        verifica("voltar no outro dia soma o dia, sem apagar o anterior",
                 len(datas) == 2 and datas[0] == ontem, str(datas))

        # A pagina e publica: quem souber o WhatsApp de alguem nao pode trocar
        # os dados da pessoa (achado da auditoria de 07/12/2026).
        r = checkin(anon, cod, "Outra Pessoa", "85988887777", membro=True, nascimento="2001-02-03")
        db.expire_all()
        v = db.get(Visitante, v.id)
        verifica("WhatsApp de outra pessoa com outra data de nascimento: a tela responde",
                 r.status_code == 200, r.text[:200])
        verifica("mas o nome, o nascimento e o 'membro' gravados nao mudam",
                 v.nome == "Luana B." and v.nascimento == date(1990, 5, 17) and v.voluntario is False,
                 f"{v.nome} {v.nascimento} {v.voluntario}")
        verifica("e a resposta repete o digitado, sem revelar o nome do dono do numero",
                 r.json().get("nome") == "Outra Pessoa" and "Luana" not in r.text, r.text)
        verifica("o caso fica no log", db.scalar(select(func.count()).where(
            LogAtividade.acao == "credenciamento_divergente", LogAtividade.registro_id == v.id)) == 1)
        verifica("e nao soma dia a mais", db.scalar(select(func.count()).where(
            VisitanteDia.visitante_id == v.id)) == 2)

        v.nascimento = None; db.commit()
        checkin(anon, cod, "Luana B.", "85988887777", nascimento="1990-05-17")
        db.expire_all()
        v = db.get(Visitante, v.id)
        verifica("cadastro antigo, sem nascimento: a pessoa completa os dados",
                 v.nascimento == date(1990, 5, 17), f"{v.nome} {v.nascimento}")

        for desc, args in [
            ("WhatsApp sem DDD", {"whatsapp": "98888777"}),
            ("WhatsApp com digitos demais", {"whatsapp": "859888877771"}),
            ("nome vazio", {"nome": "   "}),
            ("nome gigante", {"nome": "x" * 300}),
            ("sem o aceite da LGPD", {"aceite": False}),
            ("nascimento no futuro", {"nascimento": "2099-01-01"}),
            ("nascimento impossivel", {"nascimento": "1800-01-01"}),
            ("nascimento que nao e data", {"nascimento": "31/02/1990"}),
        ]:
            base = {"nome": "Fulano Silva", "whatsapp": "85977776666"}
            base.update(args)
            r = checkin(anon, cod, base.pop("nome"), base.pop("whatsapp"), **base)
            verifica(f"{desc}: 422", r.status_code == 422, str(r.status_code))
        r = anon.post(f"/visitantes/publico/{cod}", json={
            "nome": "Fulano Silva", "nascimento": "1990-01-01", "whatsapp": "85977776666", "membro": False})
        verifica("sem o campo do aceite: 422", r.status_code == 422, str(r.status_code))
        verifica("nada disso gravou", db.scalar(
            select(func.count()).where(Visitante.celular == "85977776666")) == 0)

        r = checkin(anon, cod, "Robert'); DROP TABLE visitantes;--", "85911112222")
        n = db.scalar(select(func.count()).where(Visitante.edicao_id == edicao.id))
        verifica("texto malicioso no nome e so texto", r.status_code == 200 and n == 2, str(n))

        print("\nA pagina das fotos: o convite para apadrinhar")
        # C1 cesta e festa pagas; C2 so cesta paga; C3 cesta prometida (nao
        # conta); C4 desistiu (fora da conta, mesmo sem padrinho).
        cs = [Crianca(edicao_id=edicao.id, instituicao_id=inst.id, codigo=f"V{i}",
                      nome=f"Crianca V{i} Sobrenome", idade=8, sexo="F") for i in range(1, 5)]
        cs[3].desistiu_em = datetime.now(UTC)
        db.add_all(cs); db.flush()
        pad = Padrinho(edicao_id=edicao.id, nome=f"{MARCA} Doador"); db.add(pad); db.flush()
        pag = Pagamento(padrinho_id=pad.id, valor=300, data=date(2026, 11, 1)); db.add(pag); db.flush()
        db.add_all([
            Apadrinhamento(crianca_id=cs[0].id, padrinho_id=pad.id, tipo="cesta", valor=120, pagamento_id=pag.id),
            Apadrinhamento(crianca_id=cs[0].id, padrinho_id=pad.id, tipo="festa", valor=60, pagamento_id=pag.id),
            Apadrinhamento(crianca_id=cs[1].id, padrinho_id=pad.id, tipo="cesta", valor=120, pagamento_id=pag.id),
            Apadrinhamento(crianca_id=cs[2].id, padrinho_id=pad.id, tipo="cesta", valor=120),
        ])
        db.commit()

        whatsapp_antes = config.whatsapp_coordenacao
        try:
            config.whatsapp_coordenacao = ""
            r = anon.get(f"/visitantes/publico/{cod}/fotos")
            verifica("abre sem sessao e sem perguntar nada", r.status_code == 200, r.text[:200])
            verifica("festa fechada: faltam so as cestas (3 ativas - 2 pagas = 1)",
                     r.json().get("faltam") == 1, r.text)
            verifica("sem o WhatsApp configurado, o convite nao tem link",
                     r.json().get("whatsapp_ajuda") is None, r.text)

            edicao.festa_liberada_em = datetime.now(UTC); db.commit()
            config.whatsapp_coordenacao = "+55 (85) 99999-0000"
            r = anon.get(f"/visitantes/publico/{cod}/fotos")
            verifica("festa aberta: soma as festas que faltam (1 + 3 - 1 = 3)",
                     r.json().get("faltam") == 3, r.text)
            link = r.json().get("whatsapp_ajuda") or ""
            verifica("o link abre o WhatsApp da coordenacao, so com digitos",
                     link.startswith("https://wa.me/5585999990000?text="), link)
        finally:
            config.whatsapp_coordenacao = whatsapp_antes
        r = anon.get(f"/visitantes/publico/{cod}/fotos")
        verifica("sem galeria ainda, o link vem nulo", r.json().get("link_fotos") is None, r.text)
        r = anon.get("/visitantes/publico/nao-existe/fotos")
        verifica("pagina das fotos com codigo que nao existe: 404", r.status_code == 404, str(r.status_code))

        print("\nO link das fotos")
        r = cc.put("/visitantes/link", params={"edicao_id": edicao.id}, json={"link_fotos": "http://fotos.exemplo.com"})
        verifica("link sem https e recusado", r.status_code == 422, str(r.status_code))
        r = cc.put("/visitantes/link", params={"edicao_id": edicao.id}, json={"link_fotos": "https://fotos.exemplo.com/2026"})
        verifica("a coordenacao salva o link", r.status_code == 200 and r.json()["link_fotos"].endswith("/2026"),
                 r.text[:200])
        checkin(anon, cod, "Maria Lima", "85933334444")
        r = anon.get(f"/visitantes/publico/{cod}/fotos")
        verifica("agora a pagina das fotos entrega o link",
                 r.json().get("link_fotos") == "https://fotos.exemplo.com/2026", r.text)

        print("\nSo a coordenacao geral")
        r = cc.get("/visitantes", params={"edicao_id": edicao.id})
        lista = r.json()["visitantes"]
        verifica("a lista da tela traz os check-ins, com WhatsApp e nascimento formatados",
                 len(lista) == 3 and any(x["celular"] == "(85) 98888-7777"
                                         and x["nascimento"] == "17/05/1990" for x in lista), str(lista[:2]))
        hoje = date.today()
        esperada = hoje.year - 1990 - ((hoje.month, hoje.day) < (5, 17))
        verifica("e a idade calculada pelo nascimento",
                 any(x["nascimento"] == "17/05/1990" and x["idade"] == esperada for x in lista), str(lista[:2]))
        verifica("cada um com o tipo (voluntario ou visitante)",
                 all(x["voluntario"] in (True, False) for x in lista), str(lista))
        r = cm.get("/visitantes", params={"edicao_id": edicao.id})
        verifica("o monitor leva 403", r.status_code == 403, str(r.status_code))
        r = anon.get("/visitantes", params={"edicao_id": edicao.id})
        verifica("sem sessao: 401", r.status_code == 401, str(r.status_code))
        r = c27.get("/visitantes", params={"edicao_id": edicao.id})
        verifica("a coordenacao de outra edicao leva 403", r.status_code == 403, str(r.status_code))
        r = c27.put("/visitantes/link", params={"edicao_id": edicao.id}, json={"link_fotos": "https://golpe.exemplo.com"})
        verifica("e nao troca o link de 2026", r.status_code == 403, str(r.status_code))
        r = cm.get("/visitantes/qrcode", params={"edicao_id": edicao.id})
        verifica("o monitor nao baixa o QR", r.status_code == 403, str(r.status_code))
        r = cm.get("/visitantes/planilha", params={"edicao_id": edicao.id})
        verifica("nem a planilha", r.status_code == 403, str(r.status_code))
        anon2 = TestClient(app)
        r = anon2.put("/visitantes/link", params={"edicao_id": edicao.id}, json={"link_fotos": "https://golpe.exemplo.com"})
        verifica("sem sessao nao troca o link", r.status_code in (401, 403), str(r.status_code))

        print("\nArquivos")
        r = cc.get("/visitantes/qrcode", params={"edicao_id": edicao.id})
        verifica("QR Code em PNG", r.status_code == 200 and r.content[:8] == b"\x89PNG\r\n\x1a\n",
                 str(r.status_code))
        r = cc.get("/visitantes/qrcode", params={"edicao_id": edicao.id, "formato": "svg"})
        r2 = cc.get("/visitantes/qrcode", params={"edicao_id": edicao.id, "qual": "credenciamento"})
        verifica("o QR da entrada e outro, diferente do das fotos",
                 r2.status_code == 200 and r2.content != r.content
                 and "CREDENCIAMENTO" in r2.headers.get("content-disposition", ""), str(r2.status_code))
        r = cc.get("/visitantes/qrcode", params={"edicao_id": edicao.id, "qual": "outro"})
        verifica("QR que nao existe: 422", r.status_code == 422, str(r.status_code))
        r = cc.get("/visitantes/qrcode", params={"edicao_id": edicao.id, "formato": "svg"})
        verifica("QR Code em SVG para a grafica", r.status_code == 200 and b"<svg" in r.content[:300],
                 r.text[:120])
        r = cc.get("/visitantes/planilha", params={"edicao_id": edicao.id})
        verifica("planilha .xlsx", r.status_code == 200 and r.content[:2] == b"PK", str(r.status_code))
        from io import BytesIO
        from openpyxl import load_workbook
        folha = load_workbook(BytesIO(r.content)).active
        cab = [c.value for c in folha[1]]
        luana = next(lin for lin in folha.iter_rows(min_row=2, values_only=True) if lin[0] == "Luana B.")
        verifica("a planilha tem uma coluna por dia, preenchida nos dois para quem veio nos dois",
                 len(cab) == 7 and all(luana[5:7]), f"{cab} {luana}")
        r = cc.get("/visitantes", params={"edicao_id": edicao.id})
        j = r.json()
        lu = next(x for x in j["visitantes"] if x["nome"] == "Luana B.")
        verifica("a lista diz os dias de cada um e os dias da edicao",
                 len(lu["dias"]) == 2 and len(j["dias"]) == 2 and j["hoje"] == lu["dias"][1]["data"],
                 str(j["dias"]))

        print("\nCada edicao com o seu QR Code")
        r = c27.get("/visitantes", params={"edicao_id": outra.id})
        c27_cod = r.json()["codigo_fotos"] if r.status_code == 200 else ""
        verifica("2027 ganha codigo proprio", c27_cod.startswith("nl27") and c27_cod != cod, c27_cod)
        r = checkin(anon, c27_cod, "Ze", "85988887777")
        n26 = db.scalar(select(func.count()).where(Visitante.edicao_id == edicao.id))
        n27 = db.scalar(select(func.count()).where(Visitante.edicao_id == outra.id))
        verifica("e o check-in cai na edicao certa (o mesmo WhatsApp conta nas duas)",
                 n26 == 3 and n27 == 1, f"{n26} {n27}")
        r = c27.get("/visitantes", params={"edicao_id": outra.id})
        verifica("a planilha de 2027 nao mostra os de 2026", len(r.json()["visitantes"]) == 1)

        print("\nCada edicao abre o seu credenciamento so nos dias do SEU evento")
        config.checkin_sempre_aberto = False
        hoje_evento = datetime.now(ZoneInfo("America/Fortaleza")).date()
        # 2026 ja passou (ontem e anteontem); 2027 e hoje.
        db.add_all([
            DiaEvento(edicao_id=edicao.id, data=hoje_evento - timedelta(days=2)),
            DiaEvento(edicao_id=edicao.id, data=hoje_evento - timedelta(days=1)),
            DiaEvento(edicao_id=outra.id, data=hoje_evento),
        ])
        db.commit()
        r = anon.get(f"/visitantes/publico/{cod}")
        verifica("a que ja passou diz encerrado",
                 r.status_code == 200 and r.json().get("situacao") == "encerrado", r.text[:200])
        r = anon.get(f"/visitantes/publico/{c27_cod}")
        verifica("a de hoje diz aberto, com o nome dela",
                 r.json().get("situacao") == "aberto" and r.json().get("edicao") == outra.nome,
                 r.text[:200])
        antes = db.scalar(select(func.count()).where(Visitante.edicao_id == edicao.id))
        r = checkin(anon, cod, "Depois Do Evento", "85955554444")
        depois = db.scalar(select(func.count()).where(Visitante.edicao_id == edicao.id))
        verifica("o QR da que passou recusa o envio (410), sem gravar nada",
                 r.status_code == 410 and antes == depois, f"{r.status_code} {antes} {depois}")
        r = checkin(anon, c27_cod, "Maria Do Dia", "85955554444")
        verifica("o QR da de hoje grava, na edicao dela",
                 r.status_code == 200 and r.json().get("edicao") == outra.nome, r.text[:200])
        r = c27.get("/visitantes", params={"edicao_id": outra.id})
        verifica("a tela diz a edicao, a situacao e os dias",
                 r.json().get("edicao") == outra.nome and r.json().get("situacao") == "aberto"
                 and r.json().get("dias_evento") == [hoje_evento.strftime("%d/%m")], r.text[:300])

        # 2027 passa para amanha: antes do evento, com a data em que abre.
        dia27 = db.scalar(select(DiaEvento).where(DiaEvento.edicao_id == outra.id))
        dia27.data = hoje_evento + timedelta(days=1)
        db.commit()
        r = anon.get(f"/visitantes/publico/{c27_cod}")
        verifica("antes do dia: diz quando abre",
                 r.json().get("situacao") == "antes"
                 and r.json().get("abre_em") == dia27.data.strftime("%d/%m"), r.text[:200])
        r = checkin(anon, c27_cod, "Cedo Demais", "85944443333")
        verifica("e nao grava (409)", r.status_code == 409, str(r.status_code))
        r = anon.get(f"/visitantes/publico/{cod}/fotos")
        verifica("a pagina das fotos abre em qualquer dia", r.status_code == 200, str(r.status_code))

        r = cc.get("/visitantes/qrcode", params={"edicao_id": edicao.id, "qual": "credenciamento"})
        verifica("o arquivo do QR leva o nome da edicao, nao so o ano",
                 "QR_CREDENCIAMENTO_ZZ_VIS_NATAL_LUMEN_2026.png" in r.headers.get("content-disposition", ""),
                 r.headers.get("content-disposition", ""))
    finally:
        config.checkin_sempre_aberto = sempre_aberto_antes
        limpar(db, log_inicial)
        db.close()

    print(f"\n{ok} verificacoes ok, {len(falhas)} falha(s)")
    if falhas:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
