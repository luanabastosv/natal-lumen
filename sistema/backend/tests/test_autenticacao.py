"""Testa a autenticacao e a autorizacao (fase 2).

Cobre login e bloqueio, cookies da sessao, CSRF, tokens de uso unico e — o mais
importante — o isolamento de dados: quem alcanca quais criancas.

Rodar com:  python -m tests.test_autenticacao
Cria dados marcados com ZZ_AUTH e apaga tudo no fim.
"""

from datetime import UTC, datetime, timedelta

import jwt
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select

from app.config import config
from app.database import SessionLocal
from app.main import app
from app.models import (
    Cidade,
    Crianca,
    DiaEvento,
    Edicao,
    Instituicao,
    LogAtividade,
    Perfil,
    TokenAcesso,
    Usuario,
    UsuarioEdicao,
    UsuarioInstituicao,
)
from app.models.tipos import TipoToken
from app.seguranca.contexto import montar_contexto
from app.seguranca.senhas import gerar_hash
from app.servicos import tokens_acesso

MARCA = "ZZ_AUTH"
SENHA = "senha-de-teste-123"

ok = 0
falhas: list[str] = []


def verifica(descricao: str, condicao: bool, extra: str = "") -> None:
    global ok
    if condicao:
        ok += 1
        print(f"  ok    {descricao}")
    else:
        falhas.append(descricao)
        print(f"  FALHA {descricao} {extra}")


def limpar(db, log_inicial: int = 0) -> None:
    """Apaga tudo que tenha a marca do teste, na ordem das dependencias.

    log_inicial: id do ultimo log antes do teste. Tudo acima dele foi criado
    aqui e sai junto — inclusive os registros sem usuario (tentativa de login
    com email inexistente), que nao dao para achar pela marca.
    """
    # Descarta o que tenha ficado pendente de um teste interrompido: senao a
    # limpeza tentaria gravar esses objetos e esbarraria nas chaves estrangeiras.
    db.rollback()

    # Sem "if log_inicial:" — com a tabela vazia ele vale 0, que e falso.
    db.execute(delete(LogAtividade).where(LogAtividade.id > log_inicial))
    usuarios = db.scalars(select(Usuario).where(Usuario.nome.ilike(f"{MARCA}%"))).all()
    ids = [u.id for u in usuarios]
    if ids:
        db.execute(delete(LogAtividade).where(LogAtividade.usuario_id.in_(ids)))
        db.execute(delete(TokenAcesso).where(TokenAcesso.usuario_id.in_(ids)))
    cidades = db.scalars(select(Cidade).where(Cidade.nome.ilike(f"{MARCA}%"))).all()
    cidade_ids = [c.id for c in cidades]
    if cidade_ids:
        edicoes = db.scalars(
            select(Edicao).where(Edicao.cidade_id.in_(cidade_ids))
        ).all()
        edicao_ids = [e.id for e in edicoes]
        if edicao_ids:
            db.execute(delete(Crianca).where(Crianca.edicao_id.in_(edicao_ids)))
            vinculos = db.scalars(
                select(UsuarioEdicao).where(UsuarioEdicao.edicao_id.in_(edicao_ids))
            ).all()
            if vinculos:
                db.execute(
                    delete(UsuarioInstituicao).where(
                        UsuarioInstituicao.usuario_edicao_id.in_([v.id for v in vinculos])
                    )
                )
                db.execute(
                    delete(UsuarioEdicao).where(UsuarioEdicao.edicao_id.in_(edicao_ids))
                )
            db.execute(delete(DiaEvento).where(DiaEvento.edicao_id.in_(edicao_ids)))
            db.execute(delete(Edicao).where(Edicao.id.in_(edicao_ids)))
        db.execute(delete(Instituicao).where(Instituicao.cidade_id.in_(cidade_ids)))
        db.execute(delete(Cidade).where(Cidade.id.in_(cidade_ids)))

    if ids:
        db.execute(delete(Usuario).where(Usuario.id.in_(ids)))
    db.commit()


def montar_cenario(db) -> dict:
    """Duas cidades, duas instituicoes por cidade, criancas e quatro usuarios."""
    fortaleza = Cidade(nome=f"{MARCA} Fortaleza", uf="CE")
    caucaia = Cidade(nome=f"{MARCA} Caucaia", uf="CE")
    db.add_all([fortaleza, caucaia])
    db.flush()

    ed_for = Edicao(
        cidade_id=fortaleza.id, ano=2026, nome=f"{MARCA} Fortaleza 2026",
        valor_cesta=120, valor_festa=60,
    )
    ed_cau = Edicao(
        cidade_id=caucaia.id, ano=2026, nome=f"{MARCA} Caucaia 2026",
        valor_cesta=120, valor_festa=60,
    )
    db.add_all([ed_for, ed_cau])
    db.flush()

    inst_a = Instituicao(cidade_id=fortaleza.id, nome=f"{MARCA} Escola A")
    inst_b = Instituicao(cidade_id=fortaleza.id, nome=f"{MARCA} Escola B")
    inst_c = Instituicao(cidade_id=caucaia.id, nome=f"{MARCA} Creche C")
    db.add_all([inst_a, inst_b, inst_c])
    db.flush()

    # 2 criancas por instituicao
    for inst, edicao in ((inst_a, ed_for), (inst_b, ed_for), (inst_c, ed_cau)):
        for n in (1, 2):
            db.add(Crianca(
                edicao_id=edicao.id, instituicao_id=inst.id,
                codigo=f"{inst.id}-{n}", nome=f"{MARCA} Crianca {inst.id}-{n}",
                idade=8, sexo="F",
            ))
    db.flush()

    perfis = {p.nome: p for p in db.scalars(select(Perfil)).all()}

    def criar_usuario(sufixo, admin=False, com_senha=True):
        u = Usuario(
            nome=f"{MARCA} {sufixo}",
            email=f"{MARCA.lower()}.{sufixo.lower()}@exemplo.org",
            senha_hash=gerar_hash(SENHA) if com_senha else None,
            admin_geral=admin,
        )
        db.add(u)
        db.flush()
        return u

    admin = criar_usuario("Admin", admin=True)
    coord = criar_usuario("Coord")
    comissario = criar_usuario("Comissario")
    monitor = criar_usuario("Monitor")
    novato = criar_usuario("Novato", com_senha=False)

    # Coordenacao alcanca a edicao inteira de Fortaleza.
    db.add(UsuarioEdicao(
        usuario_id=coord.id, edicao_id=ed_for.id, perfil_id=perfis["Coordenacao"].id
    ))
    # Comissario so responde pela Escola A.
    v_com = UsuarioEdicao(
        usuario_id=comissario.id, edicao_id=ed_for.id, perfil_id=perfis["Comissarios - comissario"].id
    )
    db.add(v_com)
    # Monitor com vinculo, mas SEM instituicao atribuida ainda.
    db.add(UsuarioEdicao(
        usuario_id=monitor.id, edicao_id=ed_for.id, perfil_id=perfis["Monitoria - monitores"].id
    ))
    db.flush()
    db.add(UsuarioInstituicao(usuario_edicao_id=v_com.id, instituicao_id=inst_a.id))
    db.flush()

    # Dentro da Escola A, so a primeira crianca esta no nome dele. O comissario
    # nao alcanca a lista inteira da instituicao — a instituicao diz ate onde
    # ele PODERIA chegar, e o responsavel diz onde ele chega.
    db.scalar(
        select(Crianca).where(Crianca.codigo == f"{inst_a.id}-1")
    ).comissario_id = comissario.id
    db.commit()

    return {
        "admin": admin, "coord": coord, "comissario": comissario,
        "monitor": monitor, "novato": novato,
        "ed_for": ed_for, "ed_cau": ed_cau,
        "inst_a": inst_a, "inst_b": inst_b, "inst_c": inst_c,
    }


def entrar(cliente: TestClient, email: str, senha: str = SENHA):
    resposta = cliente.post("/auth/login", json={"email": email, "senha": senha})

    # Em producao a API vive em /acesso/api, entao o cookie com path=/acesso
    # e devolvido normalmente pelo navegador. No teste a app esta montada na
    # raiz, e o path nao casa — reescrevemos para "/" so para o cliente de
    # teste. O path real continua conferido nos cabecalhos Set-Cookie.
    if resposta.status_code == 200:
        for nome in (config.cookie_nome, config.cookie_csrf):
            valor = next(
                (ck.value for ck in cliente.cookies.jar if ck.name == nome), None
            )
            if valor:
                cliente.cookies.set(nome, valor, path="/")

    return resposta


def main() -> None:
    db = SessionLocal()
    log_inicial = db.scalar(select(func.max(LogAtividade.id))) or 0
    limpar(db)
    cenario = montar_cenario(db)

    try:
        print("\nLogin")
        c = TestClient(app)

        r = entrar(c, "nao-existe@exemplo.org")
        verifica("email inexistente e recusado", r.status_code == 401, str(r.status_code))
        msg_inexistente = r.json()["detail"]

        r = entrar(c, cenario["coord"].email, "senha-errada")
        verifica("senha errada e recusada", r.status_code == 401)
        verifica(
            "mensagem nao revela se o email existe",
            r.json()["detail"] == msg_inexistente,
        )

        r = entrar(c, cenario["novato"].email, "qualquer-senha")
        verifica("usuario sem senha definida nao entra", r.status_code == 401)

        # Mais 3 falhas fecham as 5 (ja houve 1 do coord acima).
        for _ in range(4):
            entrar(c, cenario["coord"].email, "senha-errada")
        r = entrar(c, cenario["coord"].email, SENHA)
        verifica(
            "bloqueia apos 5 tentativas falhas, mesmo com a senha certa",
            r.status_code == 429,
            str(r.status_code),
        )

        db.expire_all()
        coord = db.get(Usuario, cenario["coord"].id)
        verifica("bloqueado_ate foi gravado", coord.bloqueado_ate is not None)

        # Desbloqueia para os proximos testes.
        coord.bloqueado_ate = None
        coord.tentativas_falhas = 0
        db.commit()

        print("\nSessao e cookies")
        c = TestClient(app)
        r = entrar(c, cenario["coord"].email)
        verifica("login correto devolve 200", r.status_code == 200, r.text[:120])

        corpo = r.json()
        from app.seeds.perfis_permissoes import PERMISSOES, SO_DA_INTERCESSAO

        # Todas menos marcar intercessao, que e so da equipe que reza.
        esperadas = len(PERMISSOES) - len(SO_DA_INTERCESSAO)
        verifica(
            "coordenacao recebe todas as permissoes, menos marcar intercessao",
            len(corpo["permissoes"]) == esperadas
            and "interceder" not in corpo["permissoes"],
            f'{len(corpo["permissoes"])} de {esperadas}',
        )
        verifica("resposta traz o vinculo com a edicao", len(corpo["vinculos"]) == 1)
        verifica(
            "vinculo mostra cidade, ano e perfil",
            corpo["vinculos"][0]["perfil"] == "Coordenacao"
            and corpo["vinculos"][0]["ano"] == 2026,
        )

        cookies = {ck.name: ck for ck in c.cookies.jar}
        sessao_ck = cookies.get(config.cookie_nome)
        csrf_ck = cookies.get(config.cookie_csrf)
        verifica("cookie da sessao foi gravado", sessao_ck is not None)
        verifica("cookie do csrf foi gravado", csrf_ck is not None)

        cabecalho_set = r.headers.get_list("set-cookie")
        sessao_raw = next(h for h in cabecalho_set if h.startswith(config.cookie_nome))
        csrf_raw = next(h for h in cabecalho_set if h.startswith(config.cookie_csrf))
        verifica("cookie da sessao e httpOnly", "httponly" in sessao_raw.lower())
        verifica("cookie do csrf NAO e httpOnly (o frontend le)", "httponly" not in csrf_raw.lower())
        verifica("cookie da sessao usa SameSite=Strict", "samesite=strict" in sessao_raw.lower())
        verifica("cookie da sessao usa path=/acesso", f"path={config.cookie_path}" in sessao_raw.lower())

        r = c.get("/auth/eu")
        verifica("GET /auth/eu com sessao devolve o usuario", r.status_code == 200)

        db.expire_all()
        verifica(
            "ultimo_login foi gravado",
            db.get(Usuario, cenario["coord"].id).ultimo_login is not None,
        )

        print("\nCSRF")
        csrf = csrf_ck.value
        r = c.post("/auth/logout")
        verifica("POST sem cabecalho CSRF e recusado", r.status_code == 403, str(r.status_code))

        r = c.post("/auth/logout", headers={"X-CSRF-Token": "valor-errado"})
        verifica("POST com CSRF errado e recusado", r.status_code == 403)

        r = c.get("/auth/eu")
        verifica("GET nao exige CSRF", r.status_code == 200)

        r = c.post("/auth/logout", headers={"X-CSRF-Token": csrf})
        verifica("POST com CSRF correto passa", r.status_code == 200, r.text[:120])

        apagados = " ".join(r.headers.get_list("set-cookie")).lower()
        verifica(
            "logout manda o navegador apagar o cookie da sessao",
            config.cookie_nome.lower() in apagados
            and ("max-age=0" in apagados or "expires=" in apagados),
        )
        verifica(
            "logout manda apagar tambem o cookie do csrf",
            config.cookie_csrf.lower() in apagados,
        )

        # O navegador apagaria o cookie com path=/acesso. Aqui limpamos o jar
        # inteiro, para tirar tambem a copia com path="/" que este teste criou.
        c.cookies.clear()
        r = c.get("/auth/eu")
        verifica("depois do logout a sessao acabou", r.status_code == 401)

        print("\nTokens de uso unico")
        novato = db.get(Usuario, cenario["novato"].id)
        token = tokens_acesso.gerar(db, novato, TipoToken.PRIMEIRO_ACESSO)
        db.commit()

        c2 = TestClient(app)
        r = c2.post("/auth/definir-senha", json={"token": token, "senha": "123"})
        verifica("recusa senha curta", r.status_code == 422, str(r.status_code))

        r = c2.post("/auth/definir-senha", json={"token": token, "senha": "12345678"})
        verifica("recusa senha so com numeros", r.status_code == 422)

        r = c2.post("/auth/definir-senha", json={"token": token, "senha": SENHA})
        verifica("define a senha com token valido", r.status_code == 200, r.text[:120])

        r = c2.post("/auth/definir-senha", json={"token": token, "senha": SENHA})
        verifica("o mesmo token nao serve duas vezes", r.status_code == 400)

        r = entrar(c2, novato.email)
        verifica("o usuario ja entra com a senha nova", r.status_code == 200)

        # Token expirado.
        expirado = tokens_acesso.gerar(db, novato, TipoToken.REDEFINIR_SENHA)
        db.flush()  # a sessao usa autoflush=False: sem isto o SELECT nao o acha
        registro = db.scalar(
            select(TokenAcesso)
            .where(TokenAcesso.usuario_id == novato.id, TokenAcesso.usado_em.is_(None))
        )
        registro.expira_em = datetime.now(UTC) - timedelta(hours=1)
        db.commit()
        r = c2.post("/auth/definir-senha", json={"token": expirado, "senha": SENHA})
        verifica("token expirado e recusado", r.status_code == 400)

        c3 = TestClient(app)
        r = c3.post("/auth/esqueci-senha", json={"email": "ninguem@exemplo.org"})
        sem_conta = r.json()
        r = c3.post("/auth/esqueci-senha", json={"email": novato.email})
        com_conta = r.json()
        verifica(
            "esqueci-senha nao revela quem tem conta",
            sem_conta["mensagem"] == com_conta["mensagem"],
        )
        verifica("em desenvolvimento devolve o link", com_conta.get("link") is not None)
        verifica("e a mensagem nao promete um envio que o sistema nao faz",
                 "enviamos" not in com_conta["mensagem"].lower()
                 and "coordena" in com_conta["mensagem"].lower(),
                 com_conta["mensagem"])

        # O prazo do link tem de voltar do banco COM fuso. Sem isso ele era
        # gravado na hora local do servidor e relido como UTC, e um link de 2
        # horas nascia vencido em qualquer maquina fora de UTC — o que nao
        # aparece num teste rodando em UTC, so no tipo da coluna.
        db.expire_all()
        guardado = db.scalar(
            select(TokenAcesso)
            .where(TokenAcesso.usuario_id == novato.id, TokenAcesso.usado_em.is_(None))
        )
        verifica("o prazo do link tem fuso",
                 guardado is not None and guardado.expira_em.tzinfo is not None,
                 str(getattr(guardado, "expira_em", None)))

        # O pedido tem de CHEGAR a coordenacao: o sistema nao envia email, entao
        # ele fica marcado no usuario e a lista de usuarios mostra quem espera.
        db.expire_all()
        verifica("o pedido fica marcado no usuario",
                 db.get(Usuario, novato.id).pediu_senha_em is not None)

        # Definir a senha encerra o pedido — era exatamente isto que a pessoa
        # estava esperando.
        novo_token = com_conta["link"].split("token=")[-1]
        r = c3.post("/auth/definir-senha", json={"token": novo_token, "senha": SENHA})
        verifica("o link do pedido funciona", r.status_code == 200, r.text[:120])
        db.expire_all()
        verifica("e o pedido para de aparecer para a coordenacao",
                 db.get(Usuario, novato.id).pediu_senha_em is None)

        print("\nSenha nova encerra as sessoes abertas")
        # c2 entrou ANTES desta ultima troca de senha. E o cookie de quem
        # roubou a sessao: a vitima redefine a senha justamente para tira-lo.
        r = c2.get("/auth/eu")
        verifica("a sessao aberta antes da senha nova cai", r.status_code == 401, str(r.status_code))
        copia = TestClient(app)
        copia.cookies.set(config.cookie_nome, next(ck.value for ck in c2.cookies.jar
                                                   if ck.name == config.cookie_nome and ck.path == "/"), path="/")
        verifica("e a copia do cookie tambem",
                 copia.get("/auth/eu").status_code == 401)
        c4 = TestClient(app)
        r = entrar(c4, novato.email)
        verifica("a senha nova abre sessao nova", r.status_code == 200, r.text[:120])
        verifica("e ela vale", c4.get("/auth/eu").status_code == 200)

        def token_feito(usuario_id, *, ini=None, sv=None, falta_min=10):
            agora = datetime.now(UTC)
            payload = {"sub": str(usuario_id), "csrf": "x", "jti": f"teste-{agora.timestamp()}",
                       "iat": agora - timedelta(hours=config.sessao_horas) + timedelta(minutes=falta_min),
                       "exp": agora + timedelta(minutes=falta_min)}
            if sv is not None:
                payload["sv"] = sv
            if ini is not None:
                payload["ini"] = int(ini.timestamp())
            return jwt.encode(payload, config.jwt_secret, algorithm=config.jwt_algoritmo)

        def pedir(token):
            cliente = TestClient(app)
            cliente.cookies.set(config.cookie_nome, token, path="/")
            r = cliente.get("/auth/eu")
            novo = next((ck.value for ck in cliente.cookies.jar
                         if ck.name == config.cookie_nome and ck.value != token), None)
            return r.status_code, novo

        db.expire_all()
        versao = db.get(Usuario, novato.id).versao_sessao
        verifica("cada senha definida soma uma versao", versao == 2, str(versao))

        inicio = datetime.now(UTC) - timedelta(hours=30)
        status_, novo = pedir(token_feito(novato.id, sv=versao, ini=inicio))
        lido = jwt.decode(novo, config.jwt_secret, algorithms=[config.jwt_algoritmo]) if novo else {}
        verifica("perto de expirar, a sessao e renovada", status_ == 200 and novo is not None, str(status_))
        verifica("e o token novo guarda a versao e o inicio do login",
                 lido.get("sv") == versao and lido.get("ini") == int(inicio.timestamp()), str(lido))

        velho = datetime.now(UTC) - timedelta(hours=config.sessao_max_horas + 1)
        status_, novo = pedir(token_feito(novato.id, sv=versao, ini=velho))
        verifica("passado o teto desde o login, a sessao NAO e renovada (expira sozinha)",
                 status_ == 200 and novo is None, f"{status_} {novo is not None}")

        status_, _ = pedir(token_feito(cenario["coord"].id))
        verifica("token de antes da mudanca (sem versao) segue valendo para quem nao trocou a senha",
                 status_ == 200, str(status_))
        status_, _ = pedir(token_feito(novato.id))
        verifica("mas nao para quem trocou", status_ == 401, str(status_))

        print("\nIsolamento de dados (o mais importante)")
        db.expire_all()

        def criancas_visiveis(usuario_id: int) -> set[str]:
            ctx = montar_contexto(db, db.get(Usuario, usuario_id))
            achadas = db.scalars(select(Crianca).where(ctx.filtro_criancas())).all()
            return {f.nome for f in achadas if f.nome.startswith(MARCA)}

        todas = {f"{MARCA} Crianca {cenario['inst_a'].id}-1", f"{MARCA} Crianca {cenario['inst_a'].id}-2",
                 f"{MARCA} Crianca {cenario['inst_b'].id}-1", f"{MARCA} Crianca {cenario['inst_b'].id}-2",
                 f"{MARCA} Crianca {cenario['inst_c'].id}-1", f"{MARCA} Crianca {cenario['inst_c'].id}-2"}
        fortaleza_toda = {n for n in todas if f" {cenario['inst_c'].id}-" not in n}
        # A parte dele dentro da Escola A: uma das duas.
        do_comissario = {f"{MARCA} Crianca {cenario['inst_a'].id}-1"}
        colega_na_mesma_escola = f"{MARCA} Crianca {cenario['inst_a'].id}-2"

        verifica("admin_geral alcanca as criancas das duas cidades",
                 criancas_visiveis(cenario["admin"].id) == todas)
        verifica("coordenacao alcanca a edicao dela inteira, e nao a outra cidade",
                 criancas_visiveis(cenario["coord"].id) == fortaleza_toda)
        verifica("comissario so alcanca as criancas atribuidas a ele",
                 criancas_visiveis(cenario["comissario"].id) == do_comissario)
        verifica("comissario nao alcanca a crianca sem dono da MESMA escola",
                 colega_na_mesma_escola
                 not in criancas_visiveis(cenario["comissario"].id))

        # O vinculo diz a tela o que nao adianta oferecer: filtro por
        # responsavel e colunas de responsavel, quando o unico possivel e ele.
        c_com = TestClient(app)
        entrar(c_com, cenario["comissario"].email)
        v_com = c_com.get("/auth/eu").json()["vinculos"][0]
        verifica("o vinculo do comissario avisa que ele so ve as dele",
                 v_com.get("so_criancas_atribuidas") is True, str(v_com))

        c_mon = TestClient(app)
        entrar(c_mon, cenario["monitor"].email)
        v_mon = c_mon.get("/auth/eu").json()["vinculos"][0]
        verifica("o do monitor nao: ele alcanca a instituicao inteira",
                 v_mon.get("so_criancas_atribuidas") is False, str(v_mon))
        verifica("monitor sem instituicao atribuida nao alcanca nenhuma crianca",
                 criancas_visiveis(cenario["monitor"].id) == set())

        print("\nPermissoes")
        ctx_com = montar_contexto(db, db.get(Usuario, cenario["comissario"].id))
        ctx_mon = montar_contexto(db, db.get(Usuario, cenario["monitor"].id))
        ctx_adm = montar_contexto(db, db.get(Usuario, cenario["admin"].id))

        verifica("comissario pode editar padrinhos", ctx_com.pode("editar_padrinhos"))
        verifica("comissario NAO pode registrar pagamentos", not ctx_com.pode("registrar_pagamentos"))
        verifica("comissario NAO pode fazer check-in", not ctx_com.pode("fazer_checkin"))
        verifica("comissario NAO pode subir cartoes", not ctx_com.pode("subir_cartoes"))
        verifica("comissario NAO pode gerenciar usuarios", not ctx_com.pode("gerenciar_usuarios"))
        verifica("monitor pode subir cartoes", ctx_mon.pode("subir_cartoes"))
        verifica("monitor NAO pode ver padrinhos", not ctx_mon.pode("ver_padrinhos"))
        verifica("admin_geral pode tudo", all(
            ctx_adm.pode(p) for p in ("gerenciar_usuarios", "subir_cartoes", "gerenciar_compras")
        ))
        verifica("admin_geral alcanca todas as edicoes", ctx_adm.alcanca_todas_edicoes)
        verifica("comissario nao alcanca a edicao da outra cidade",
                 not ctx_com.alcanca_edicao(cenario["ed_cau"].id, "ver_criancas"))
        verifica("comissario nao alcanca a instituicao que nao e dele",
                 not ctx_com.alcanca_instituicao(cenario["ed_for"].id, cenario["inst_b"].id))

        print("\nLog de atividades")
        logs = db.scalars(
            select(LogAtividade).where(
                LogAtividade.usuario_id == cenario["coord"].id
            )
        ).all()
        acoes = {l.acao for l in logs}
        verifica("login com sucesso foi registrado", "login" in acoes)
        verifica("login falhado foi registrado", "login_falhou" in acoes)
        verifica("bloqueio foi registrado", "conta_bloqueada" in acoes)
        verifica("logout foi registrado", "logout" in acoes)

    finally:
        limpar(db, log_inicial)
        db.close()

    print("\nOs tres ambientes")
    from app.config import Config

    def monta(nome):
        return Config(ambiente=nome, database_url="x", jwt_secret="y")

    dev, hom, pro = monta("desenvolvimento"), monta("homologacao"), monta("producao")

    verifica("desenvolvimento: cookie sem Secure (localhost e HTTP)", dev.cookie_secure is False)
    verifica("homologacao: cookie COM Secure", hom.cookie_secure is True)
    verifica("producao: cookie COM Secure", pro.cookie_secure is True)

    verifica("so desenvolvimento libera CORS para o Vite",
             bool(dev.origens_permitidas) and not hom.origens_permitidas
             and not pro.origens_permitidas)

    verifica("/docs aberta em desenvolvimento e homologacao, fechada em producao",
             not dev.em_producao and not hom.em_producao and pro.em_producao)

    # O atalho do link de senha nao pode existir num dominio publico.
    verifica("link de definir senha so volta na resposta em desenvolvimento",
             dev.mostra_link_de_senha and not hom.mostra_link_de_senha
             and not pro.mostra_link_de_senha)

    for errado in ("prod", "producao ", "PRODUCAO", "homologação", ""):
        try:
            monta(errado)
            recusou = False
        except Exception:
            recusou = True
        esperado = errado.strip().lower() in ("producao", "homologacao", "desenvolvimento")
        verifica(f"AMBIENTE={errado!r} {'aceito' if esperado else 'RECUSADO'}",
                 recusou != esperado)

    print(f"\n{ok} verificacoes ok, {len(falhas)} falha(s)")
    if falhas:
        for f in falhas:
            print("  -", f)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
