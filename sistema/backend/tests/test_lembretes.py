"""Testa a lista do lembrete do evento (tela de envio de cartoes).

O que ela promete:

  1. um lembrete por padrinho POR DIA: quem tem criancas no sabado e no
     domingo aparece nos dois, sabendo que tem outro;
  2. so fica pronto quem tem TODOS os cartoes daquele dia subidos — e sem
     WhatsApp valido nao fica pronto, fica "sem_whatsapp";
  3. promessa e crianca desistente ficam de fora;
  4. cesta e festa da mesma crianca sao dois cartoes;
  5. so a administracao geral monta a lista e envia (desde 30/11/2026);
  6. o envio pelo BotConversa so sai para quem esta pronto, uma vez so; o
     teste vai para outro numero e nao marca; a imagem publica so abre com a
     assinatura certa.

Rodar com:  python -m tests.test_lembretes
"""

from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select

from app.config import config
from app.database import SessionLocal
from app.main import app
from app.models import (
    Apadrinhamento,
    Cartao,
    Cidade,
    Crianca,
    DiaEvento,
    Edicao,
    EnvioLembrete,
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
from app.servicos import arquivos, botconversa, convite, manychat

MARCA = "ZZ_LEM"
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
            cris = list(db.scalars(select(Crianca.id).where(Crianca.edicao_id.in_(eds))).all())
            pads = list(db.scalars(select(Padrinho.id).where(Padrinho.edicao_id.in_(eds))).all())
            if cris:
                db.execute(delete(Cartao).where(Cartao.crianca_id.in_(cris)))
                db.execute(delete(Apadrinhamento).where(Apadrinhamento.crianca_id.in_(cris)))
            if pads:
                db.execute(delete(Pagamento).where(Pagamento.padrinho_id.in_(pads)))
                db.execute(delete(Padrinho).where(Padrinho.id.in_(pads)))
            db.execute(delete(Crianca).where(Crianca.edicao_id.in_(eds)))
            vs = list(db.scalars(select(UsuarioEdicao.id).where(UsuarioEdicao.edicao_id.in_(eds))).all())
            if vs:
                db.execute(delete(UsuarioInstituicao).where(UsuarioInstituicao.usuario_edicao_id.in_(vs)))
                db.execute(delete(UsuarioEdicao).where(UsuarioEdicao.id.in_(vs)))
            db.execute(delete(DiaEvento).where(DiaEvento.edicao_id.in_(eds)))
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
    # Nenhuma chave de verdade durante o teste: com o .env de quem testa
    # preenchido, um envio "de mentira" saiu de verdade pelo ManyChat em
    # 05/12/2026 para o numero ficticio do padrinho de teste.
    for chave in ("botconversa_api_key", "manychat_api_key", "manychat_fluxo_convite"):
        setattr(config, chave, "")
    db = SessionLocal()
    log_inicial = db.scalar(select(func.max(LogAtividade.id))) or 0
    limpar(db)

    perfis = {p.nome: p for p in db.scalars(select(Perfil)).all()}

    cidade = Cidade(nome=f"{MARCA} Cidade", uf="CE"); db.add(cidade); db.flush()
    edicao = Edicao(cidade_id=cidade.id, ano=2026, nome=f"{MARCA} Edicao",
                    valor_cesta=120, valor_festa=60); db.add(edicao); db.flush()
    sabado = DiaEvento(edicao_id=edicao.id, data=date(2026, 12, 19), descricao="Sabado")
    domingo = DiaEvento(edicao_id=edicao.id, data=date(2026, 12, 20), descricao="Domingo")
    db.add_all([sabado, domingo]); db.flush()

    inst_a = Instituicao(cidade_id=cidade.id, nome=f"{MARCA} Escola A")
    inst_b = Instituicao(cidade_id=cidade.id, nome=f"{MARCA} Escola B")
    db.add_all([inst_a, inst_b]); db.flush()

    def crianca(codigo, inst, dia):
        c = Crianca(edicao_id=edicao.id, instituicao_id=inst.id,
                    dia_evento_id=dia.id if dia else None,
                    codigo=codigo, nome=f"Crianca {codigo} Sobrenome", idade=8, sexo="F")
        db.add(c); db.flush()
        return c

    a1 = crianca("A1", inst_a, sabado)
    a2 = crianca("A2", inst_a, sabado)
    a3 = crianca("A3", inst_a, sabado)
    a4 = crianca("A4", inst_a, sabado)
    a5 = crianca("A5", inst_a, sabado)
    a6 = crianca("A6", inst_a, sabado)
    a7 = crianca("A7", inst_a, sabado)
    b1 = crianca("B1", inst_b, domingo)
    sem_dia = crianca("S1", inst_b, None)
    a5.desistiu_em = func.now()

    def padrinho(nome, whatsapp):
        p = Padrinho(edicao_id=edicao.id, nome=f"{MARCA} {nome}", whatsapp=whatsapp)
        db.add(p); db.flush()
        return p

    dois_dias = padrinho("Dois Dias", "(85) 99999-0001")
    sem_zap = padrinho("Sem Zap", None)
    prometeu = padrinho("Prometeu", "(85) 99999-0002")
    cesta_e_festa = padrinho("Cesta e Festa", "(85) 99999-0003")

    def apadrinhar(p, c, tipo, pago=True):
        pagamento = None
        if pago:
            pagamento = Pagamento(padrinho_id=p.id, valor=120, data=date(2026, 10, 1))
            db.add(pagamento); db.flush()
        db.add(Apadrinhamento(crianca_id=c.id, padrinho_id=p.id, tipo=tipo, valor=120,
                              pagamento_id=pagamento.id if pagamento else None))

    def cartao(c, tipo, conferido=True):
        db.add(Cartao(crianca_id=c.id, tipo=tipo, arquivo=f"zz/{c.codigo}_{tipo}.jpg",
                      conferido_em=func.now() if conferido else None))

    # Dois Dias: sabado completo (A1 cesta, A2 festa), domingo sem o cartao (B1).
    # A desistente A5 e dele tambem, e sem cartao: se entrasse, o sabado nao
    # ficaria pronto.
    apadrinhar(dois_dias, a1, "cesta"); cartao(a1, "cesta")
    apadrinhar(dois_dias, a2, "festa"); cartao(a2, "festa")
    apadrinhar(dois_dias, b1, "cesta")
    apadrinhar(dois_dias, a5, "cesta")
    # Sem Zap: o cartao esta aqui, falta o numero. E tem uma crianca sem dia.
    apadrinhar(sem_zap, a3, "cesta"); cartao(a3, "cesta")
    apadrinhar(sem_zap, sem_dia, "festa")
    # Prometeu: promessa nao recebe lembrete.
    apadrinhar(prometeu, a4, "cesta", pago=False); cartao(a4, "cesta")
    # Cesta e Festa da mesma crianca: dois cartoes, so um subiu.
    apadrinhar(cesta_e_festa, a6, "cesta"); cartao(a6, "cesta")
    apadrinhar(cesta_e_festa, a6, "festa")
    # Mesmo Numero 1 e 2: dois cadastros antigos no mesmo WhatsApp, cada um
    # com o seu cartao pronto. Nenhum dos dois pode sair.
    mesmo1 = padrinho("Mesmo Numero Um", "(85) 99999-0005")
    mesmo2 = padrinho("Mesmo Numero Dois", "085 99999-0005")
    a8 = crianca("A8", inst_a, sabado)
    a9 = crianca("A9", inst_a, sabado)
    apadrinhar(mesmo1, a8, "cesta"); cartao(a8, "cesta")
    apadrinhar(mesmo2, a9, "cesta"); cartao(a9, "cesta")
    # A Conferir: o cartao subiu, mas a coordenacao da monitoria ainda nao viu.
    a_conferir = padrinho("A Conferir", "(85) 99999-0004")
    apadrinhar(a_conferir, a7, "cesta"); cartao(a7, "cesta", conferido=False)

    def usuario(sufixo, perfil, instituicoes=()):
        u = Usuario(nome=f"{MARCA} {sufixo}", email=f"{MARCA.lower()}.{sufixo.lower()}@exemplo.org",
                    senha_hash=gerar_hash(SENHA))
        db.add(u); db.flush()
        v = UsuarioEdicao(usuario_id=u.id, edicao_id=edicao.id, perfil_id=perfis[perfil].id)
        db.add(v); db.flush()
        for i in instituicoes:
            db.add(UsuarioInstituicao(usuario_edicao_id=v.id, instituicao_id=i))
        return u

    coord = usuario("Coord", "Coordenacao")
    admin = usuario("Admin", "Coordenacao")
    admin.admin_geral = True
    coord_captacao = usuario("CoordCap", "Comissarios - coordenacao")
    comissario = usuario("Com", "Comissarios - comissario", [inst_a.id, inst_b.id])
    monitor = usuario("Mon", "Monitoria - coordenacao")
    for c in (a1, a2, a3, a4, a5, a6, a7, a8, a9, b1, sem_dia):
        c.comissario_id = comissario.id
    db.commit()

    try:
        print("\nA lista por dia")
        cc = TestClient(app); entrar(cc, admin.email)
        r = cc.get(f"/lembretes?edicao_id={edicao.id}")
        verifica("administracao geral recebe 200", r.status_code == 200, r.text[:200])
        dias = r.json()
        verifica("sabado, domingo e o grupo sem dia, nessa ordem",
                 [d["descricao"] for d in dias] == ["Sabado", "Domingo", None],
                 str([d["descricao"] for d in dias]))

        def do_dia(i):
            return {p["padrinho_nome"].removeprefix(f"{MARCA} "): p for p in dias[i]["padrinhos"]}

        sab, dom, nenhum = do_dia(0), do_dia(1), do_dia(2)

        print("\nUm lembrete por dia")
        verifica("Dois Dias aparece no sabado e no domingo",
                 "Dois Dias" in sab and "Dois Dias" in dom)
        verifica("e sabe que tem outro dia", sab["Dois Dias"]["outros_dias"] == 1
                 and dom["Dois Dias"]["outros_dias"] == 1)
        verifica("o sabado leva so os cartoes do sabado",
                 sorted(c["crianca_codigo"] for c in sab["Dois Dias"]["cartoes"]) == ["A1", "A2"])

        print("\nPronto so com tudo na mao")
        verifica("sabado completo e pronto", sab["Dois Dias"]["situacao"] == "pronto")
        verifica("domingo sem o cartao fica em progresso",
                 dom["Dois Dias"]["situacao"] == "em_progresso" and dom["Dois Dias"]["faltam"] == 1)
        verifica("cartoes completos sem WhatsApp fica sem_whatsapp",
                 sab["Sem Zap"]["situacao"] == "sem_whatsapp"
                 and sab["Sem Zap"]["whatsapp_valido"] is False)

        verifica("dois padrinhos no mesmo numero ficam numero_repetido",
                 sab["Mesmo Numero Um"]["situacao"] == "numero_repetido"
                 and sab["Mesmo Numero Dois"]["situacao"] == "numero_repetido",
                 sab["Mesmo Numero Um"]["situacao"])
        verifica("e cada um diz com quem divide",
                 sab["Mesmo Numero Um"]["mesmo_numero"] == [f"{MARCA} Mesmo Numero Dois"])
        verifica("numero de um padrinho so nao e repetido", sab["Dois Dias"]["mesmo_numero"] == [])
        verifica("cartao ainda nao conferido fica a_conferir",
                 sab["A Conferir"]["situacao"] == "a_conferir", sab["A Conferir"]["situacao"])

        print("\nQuem fica de fora")
        verifica("promessa nao recebe lembrete", "Prometeu" not in sab)
        verifica("a desistente nao entra no lembrete",
                 all(c["crianca_codigo"] != "A5" for p in sab.values() for c in p["cartoes"]))
        verifica("crianca sem dia cai no grupo sem dia",
                 [c["crianca_codigo"] for c in nenhum["Sem Zap"]["cartoes"]] == ["S1"])

        print("\nCesta e festa da mesma crianca")
        cf = sab["Cesta e Festa"]
        verifica("sao dois cartoes", sorted(c["tipo"] for c in cf["cartoes"]) == ["cesta", "festa"])
        verifica("e falta o de festa", cf["faltam"] == 1 and cf["situacao"] == "em_progresso")

        print("\nQuem monta a lista")
        co = TestClient(app); entrar(co, coord.email)
        verifica("coordenacao geral do evento recebe 403: e so da administracao geral",
                 co.get(f"/lembretes?edicao_id={edicao.id}").status_code == 403)
        cap = TestClient(app); entrar(cap, coord_captacao.email)
        verifica("coordenacao da captacao recebe 403: e da coordenacao geral",
                 cap.get(f"/lembretes?edicao_id={edicao.id}").status_code == 403)
        com = TestClient(app); entrar(com, comissario.email)
        verifica("comissario recebe 403: so ve as proprias criancas",
                 com.get(f"/lembretes?edicao_id={edicao.id}").status_code == 403)
        mon = TestClient(app); entrar(mon, monitor.email)
        verifica("monitoria recebe 403: nao envia cartao",
                 mon.get(f"/lembretes?edicao_id={edicao.id}").status_code == 403)

        print("\nO envio pelo BotConversa")
        # A API de verdade nao e chamada: o envio e trocado por um que anota.
        chamados = []
        original_enviar, original_configurado = botconversa.enviar, botconversa.configurado
        botconversa.configurado = lambda: True
        botconversa.enviar = lambda c: chamados.append(c) or "999"
        ambiente_original = config.ambiente
        try:
            corpo0 = {"edicao_id": edicao.id, "dia_id": sabado.id, "padrinho_ids": [dois_dias.id]}
            r = cc.post("/lembretes/enviar", json=corpo0)
            verifica("fora da producao o envio em lote recusa", r.status_code == 403 and not chamados)
            config.ambiente = "producao"
            r = cc.get(f"/lembretes?edicao_id={edicao.id}")
            verifica("a lista diz que o disparo esta ligado", r.json()[0]["disparo_ligado"] is True)

            corpo = {"edicao_id": edicao.id, "dia_id": sabado.id,
                     "padrinho_ids": [dois_dias.id, sem_zap.id, cesta_e_festa.id, a_conferir.id,
                                      mesmo1.id]}
            r = cc.post("/lembretes/enviar", json=corpo)
            res = r.json()
            verifica("envia 200", r.status_code == 200, r.text[:200])
            verifica("so o pronto sai", res.get("enviados") == [dois_dias.id], str(res))
            verifica("sem WhatsApp, em progresso e a conferir sao pulados",
                     sorted(res.get("pulados", [])) == sorted([sem_zap.id, cesta_e_festa.id, a_conferir.id, mesmo1.id]))
            c = chamados[0] if chamados else None
            verifica("vai para o numero do padrinho, com 55", c and c.telefone == "5585999990001")
            verifica("o dia vai por extenso", c and c.dia == "Sábado, 19 de dezembro", c and c.dia)
            verifica("o link do cartao e o da rota publica, assinado",
                     c and f"/lembretes/convite/{dois_dias.id}-{sabado.id}-" in c.link_cartao)

            r = cc.post("/lembretes/enviar", json=corpo)
            verifica("clicar de novo nao manda de novo",
                     r.json().get("enviados") == [] and len(chamados) == 1)
            sab2 = {p["padrinho_id"]: p for p in cc.get(f"/lembretes?edicao_id={edicao.id}").json()[0]["padrinhos"]}
            verifica("a lista marca quem recebeu", sab2[dois_dias.id]["enviado_em"] is not None)

            r = cc.post("/lembretes/teste", json={"edicao_id": edicao.id, "dia_id": sabado.id,
                                                   "padrinho_id": dois_dias.id,
                                                   "telefone": "(85) 98888-7777"})
            verifica("o teste vai para o numero de quem testa",
                     r.status_code == 200 and chamados[-1].telefone == "5585988887777", r.text[:200])
            n = db.scalar(select(func.count(EnvioLembrete.id)).where(
                EnvioLembrete.padrinho_id == dois_dias.id, EnvioLembrete.teste.is_(False)))
            verifica("e nao conta como envio ao padrinho", n == 1, str(n))
            r = cc.post("/lembretes/teste", json={"edicao_id": edicao.id, "dia_id": sabado.id,
                                                   "padrinho_id": dois_dias.id, "telefone": "123"})
            verifica("numero que nao e telefone recebe 422", r.status_code == 422)

            def falha(_):
                raise botconversa.ErroBotConversa("O BotConversa nao conseguiu disparar o convite.")
            botconversa.enviar = falha
            db.execute(delete(EnvioLembrete).where(EnvioLembrete.padrinho_id == dois_dias.id))
            db.commit()
            r = cc.post("/lembretes/enviar", json=corpo)
            verifica("a falha volta com o motivo",
                     r.json()["falhas"][0]["erro"].startswith("O BotConversa"), r.text[:200])
            sab3 = {p["padrinho_id"]: p for p in cc.get(f"/lembretes?edicao_id={edicao.id}").json()[0]["padrinhos"]}
            verifica("e a lista mostra o erro, sem marcar como enviado",
                     sab3[dois_dias.id]["enviado_em"] is None and sab3[dois_dias.id]["erro_envio"])

            verifica("captacao nao dispara",
                     cap.post("/lembretes/enviar", json=corpo).status_code == 403)

            print("\nO envio pelo ManyChat")
            botconversa.enviar = lambda c: chamados.append(c) or "999"
            db.execute(delete(EnvioLembrete).where(EnvioLembrete.padrinho_id == dois_dias.id))
            db.commit()
            r = cc.post("/lembretes/enviar", json={**corpo, "canal": "manychat"})
            verifica("ManyChat sem configurar recebe 503", r.status_code == 503, r.text[:200])
            verifica("a lista so oferece o BotConversa",
                     cc.get(f"/lembretes?edicao_id={edicao.id}").json()[0]["canais"] == ["botconversa"])
            pelo_mc = []
            mc_enviar, mc_configurado = manychat.enviar, manychat.configurado
            manychat.configurado = lambda: True
            ids_conhecidos = []
            manychat.enviar = lambda c, contato_id=None: (pelo_mc.append(c), ids_conhecidos.append(contato_id)) and "777"
            try:
                verifica("com os dois ligados, a lista oferece os dois",
                         cc.get(f"/lembretes?edicao_id={edicao.id}").json()[0]["canais"] == ["botconversa", "manychat"])
                antes = len(chamados)
                r = cc.post("/lembretes/enviar", json={**corpo, "canal": "manychat"})
                verifica("sai pelo ManyChat, e nao pelo BotConversa",
                         r.json().get("enviados") == [dois_dias.id] and len(pelo_mc) == 1 and len(chamados) == antes,
                         r.text[:200])
                sab4 = {p["padrinho_id"]: p for p in cc.get(f"/lembretes?edicao_id={edicao.id}").json()[0]["padrinhos"]}
                verifica("a lista diz que saiu pelo ManyChat", sab4[dois_dias.id]["enviado_por"] == "manychat")
                r = cc.post("/lembretes/enviar", json=corpo)
                verifica("quem recebeu pelo ManyChat nao recebe de novo pelo BotConversa",
                         r.json().get("enviados") == [] and len(chamados) == antes)
                r = cc.post("/lembretes/teste", json={"edicao_id": edicao.id, "dia_id": sabado.id,
                                                       "padrinho_id": dois_dias.id, "telefone": "(85) 99999-0001",
                                                       "canal": "manychat"})
                verifica("o segundo envio ao mesmo numero reaproveita o contato do ManyChat",
                         r.status_code == 200 and ids_conhecidos[-1] == "777", str(ids_conhecidos))
                r = cc.post("/lembretes/enviar", json={**corpo, "canal": "outro"})
                verifica("canal desconhecido recebe 422", r.status_code == 422)
            finally:
                manychat.enviar, manychat.configurado = mc_enviar, mc_configurado
        finally:
            botconversa.enviar, botconversa.configurado = original_enviar, original_configurado
            config.ambiente = ambiente_original

        print("\nA imagem do convite")
        pasta = arquivos.dentro_da_pasta("cartoes/zz_lem_convite")
        pasta.mkdir(parents=True, exist_ok=True)
        import cv2
        import numpy as np
        for nome, cor in (("A1_cesta.jpg", (0, 0, 200)), ("A2_festa.jpg", (200, 0, 0))):
            cv2.imwrite(str(pasta / nome), np.full((800, 600, 3), cor, dtype=np.uint8))
        for cart in db.scalars(select(Cartao).where(Cartao.crianca_id.in_([a1.id, a2.id]))).all():
            cart.arquivo = f"cartoes/zz_lem_convite/{a1.codigo if cart.crianca_id == a1.id else a2.codigo}_{cart.tipo}.jpg"
        db.commit()
        anonimo = TestClient(app)
        nome = convite.nome_do_arquivo(dois_dias.id, sabado.id)
        r = anonimo.get(f"/lembretes/convite/{nome}")
        verifica("abre sem sessao, com a assinatura certa",
                 r.status_code == 200 and r.headers["content-type"] == "image/jpeg", str(r.status_code))
        img = cv2.imdecode(np.frombuffer(r.content, np.uint8), cv2.IMREAD_COLOR) if r.status_code == 200 else None
        verifica("os dois cartoes ficam lado a lado", img is not None and img.shape[1] > img.shape[0])
        errado = f"{dois_dias.id}-{sabado.id}-{'0' * 32}.jpg"
        verifica("assinatura errada recebe 404",
                 anonimo.get(f"/lembretes/convite/{errado}").status_code == 404)
        outro = nome.replace(f"{dois_dias.id}-", f"{sem_zap.id}-", 1)
        verifica("trocar o padrinho no link nao abre a imagem de outro",
                 anonimo.get(f"/lembretes/convite/{outro}").status_code == 404)
        r = cc.get(f"/lembretes/previa?edicao_id={edicao.id}&dia_id={sabado.id}&padrinho_id={dois_dias.id}")
        verifica("a coordenacao ve a previa", r.status_code == 200)
        verifica("a captacao nao ve a previa", cap.get(
            f"/lembretes/previa?edicao_id={edicao.id}&dia_id={sabado.id}&padrinho_id={dois_dias.id}"
        ).status_code == 403)

        print("\nCartao sinalizado na conferencia: nao enviar")
        cartao_a2 = db.scalar(select(Cartao).where(Cartao.crianca_id == a2.id))
        mon_inst = usuario("MonInst", "Monitoria - monitores", [inst_a.id])
        db.commit()
        mi = TestClient(app); entrar(mi, mon_inst.email)
        verifica("o monitor nao sinaliza: e da coordenacao da monitoria",
                 mi.post(f"/cartoes/{cartao_a2.id}/nao-enviar", json={}).status_code == 403)
        verifica("o comissario tambem nao",
                 com.post(f"/cartoes/{cartao_a2.id}/nao-enviar", json={}).status_code == 403)
        r = r_sinalizado = mon.post(f"/cartoes/{cartao_a2.id}/nao-enviar", json={"motivo": "  pediu um celular "})
        verifica("a coordenacao da monitoria sinaliza",
                 r.status_code == 200 and r.json()["nao_enviar_em"]
                 and r.json()["nao_enviar_motivo"] == "pediu um celular", r.text[:200])
        sab4 = {p["padrinho_id"]: p for p in cc.get(f"/lembretes?edicao_id={edicao.id}").json()[0]["padrinhos"]}
        verifica("o padrinho do cartao sinalizado fica nao_enviar",
                 sab4[dois_dias.id]["situacao"] == "nao_enviar", sab4[dois_dias.id]["situacao"])
        verifica("e a lista diz qual cartao e o motivo",
                 any(c["nao_enviar"] and c["nao_enviar_motivo"] == "pediu um celular"
                     for c in sab4[dois_dias.id]["cartoes"]))
        # A marca e so da coordenacao da monitoria: o monitor da instituicao
        # ve o cartao, mas sem "nao enviar" nem "conferido" (03/12/2026).
        r = mi.get(f"/cartoes?crianca_id={a2.id}")
        visto = r.json()["itens"][0] if r.status_code == 200 and r.json()["itens"] else {}
        verifica("o monitor ve o cartao sem a marca de nao enviar",
                 visto.get("id") == cartao_a2.id and visto.get("nao_enviar_em") is None
                 and visto.get("nao_enviar_motivo") is None and visto.get("conferido_em") is None,
                 r.text[:200])
        r = mon.get(f"/cartoes?crianca_id={a2.id}")
        verifica("a coordenacao da monitoria ve a marca",
                 r.status_code == 200 and r.json()["itens"][0]["nao_enviar_em"], r.text[:200])
        r = anonimo.get(f"/lembretes/convite/{nome}")
        img = cv2.imdecode(np.frombuffer(r.content, np.uint8), cv2.IMREAD_COLOR) if r.status_code == 200 else None
        verifica("a imagem do convite deixa o sinalizado de fora (um cartao so, em pe)",
                 img is not None and img.shape[0] > img.shape[1])
        botconversa.configurado = lambda: True
        botconversa.enviar = lambda c: chamados.append(c) or "999"
        config.ambiente = "producao"
        try:
            antes = len(chamados)
            r = cc.post("/lembretes/enviar", json=corpo)
            verifica("o envio em lote pula o padrinho sinalizado",
                     r.json().get("pulados") and len(chamados) == antes, r.text[:200])
        finally:
            botconversa.enviar, botconversa.configurado = original_enviar, original_configurado
            config.ambiente = ambiente_original
        verifica("sinalizar tambem conta como conferido", r_sinalizado.json()["conferido_em"] is not None)
        cartao_a1 = db.scalar(select(Cartao).where(Cartao.crianca_id == a1.id))
        verifica("o monitor nao marca conferido",
                 mi.post(f"/cartoes/{cartao_a1.id}/conferido").status_code == 403)
        r = mon.post(f"/cartoes/{cartao_a1.id}/conferido")
        verifica("a coordenacao da monitoria marca conferido, com o nome dela",
                 r.status_code == 200 and r.json()["conferido_por_nome"] == f"{MARCA} Mon"
                 and r.json()["nao_enviar_em"] is None, r.text[:200])
        pastas = {p["instituicao_id"]: p for p in mon.get(f"/cartoes/pastas?edicao_id={edicao.id}").json()}
        verifica("a pasta conta os conferidos", pastas[inst_a.id]["conferidos"] == 7 and pastas[inst_a.id]["cesta"] == 7,
                 str(pastas.get(inst_a.id)))
        r = mon.delete(f"/cartoes/{cartao_a2.id}/nao-enviar")
        verifica("liberar desfaz", r.status_code == 200 and r.json()["nao_enviar_em"] is None)
        sab5 = {p["padrinho_id"]: p for p in cc.get(f"/lembretes?edicao_id={edicao.id}").json()[0]["padrinhos"]}
        verifica("e o padrinho volta a ficar pronto", sab5[dois_dias.id]["situacao"] == "pronto")

        for f in pasta.iterdir():
            f.unlink()
        pasta.rmdir()
    finally:
        limpar(db, log_inicial)
        db.close()

    print(f"\n{ok} ok, {len(falhas)} falha(s)")
    if falhas:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
