"""Testa o acesso do Ser Feliz.

  1. o perfil Ser Feliz ve a lista geral e a ficha das criancas, e as pastas de
     cartoes, mas nao edita crianca nem apaga cartao;
  2. a pagina Ser Feliz lista TODOS os padrinhos da edicao, com as criancas;
  3. marcar a retirada grava hora e quem marcou; marcar de novo nao muda nada;
     desfazer limpa;
  4. so o Ser Feliz, a coordenacao e a administracao geral entram na pagina.

Rodar com:  python -m tests.test_ser_feliz
"""

from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select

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
    Perfil,
    TokenAcesso,
    Usuario,
    UsuarioEdicao,
    UsuarioInstituicao,
)
from app.seguranca.senhas import gerar_hash
from tests.test_intercessao import SENHA, entrar

MARCA = "ZZ_SF"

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
            db.execute(delete(Crianca).where(Crianca.edicao_id.in_(eds)))
            db.execute(delete(Padrinho).where(Padrinho.edicao_id.in_(eds)))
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


def main() -> None:
    db = SessionLocal()
    log_inicial = db.scalar(select(func.max(LogAtividade.id))) or 0
    limpar(db)

    perfis = {p.nome: p for p in db.scalars(select(Perfil)).all()}
    verifica("o perfil Ser Feliz existe", "Ser Feliz" in perfis)
    if "Ser Feliz" not in perfis:
        return

    cidade = Cidade(nome=f"{MARCA} Cidade", uf="CE"); db.add(cidade); db.flush()
    edicao = Edicao(cidade_id=cidade.id, ano=2026, nome=f"{MARCA} Edicao",
                    valor_cesta=120, valor_festa=60); db.add(edicao); db.flush()
    dia = DiaEvento(edicao_id=edicao.id, data=date(2026, 12, 20)); db.add(dia); db.flush()
    inst = Instituicao(cidade_id=cidade.id, nome=f"{MARCA} Escola A")
    inst_b = Instituicao(cidade_id=cidade.id, nome=f"{MARCA} Escola B")
    db.add_all([inst, inst_b]); db.flush()

    c1 = Crianca(edicao_id=edicao.id, instituicao_id=inst.id, dia_evento_id=dia.id,
                 codigo="S1", nome="Crianca S1", idade=8, sexo="F")
    c2 = Crianca(edicao_id=edicao.id, instituicao_id=inst_b.id, dia_evento_id=dia.id,
                 codigo="S2", nome="Crianca S2", idade=9, sexo="M")
    db.add_all([c1, c2]); db.flush()

    p_ana = Padrinho(edicao_id=edicao.id, nome="Ana Padrinho", whatsapp="85999990001")
    p_bia = Padrinho(edicao_id=edicao.id, nome="Bia Padrinho")
    p_sem = Padrinho(edicao_id=edicao.id, nome="Caio Sem Crianca")
    db.add_all([p_ana, p_bia, p_sem]); db.flush()
    db.add_all([
        Apadrinhamento(crianca_id=c1.id, padrinho_id=p_ana.id, tipo="cesta", valor=120),
        Apadrinhamento(crianca_id=c2.id, padrinho_id=p_ana.id, tipo="festa", valor=60),
        Apadrinhamento(crianca_id=c2.id, padrinho_id=p_bia.id, tipo="cesta", valor=120),
    ])

    def usuario(sufixo, perfil, instituicoes=()):
        u = Usuario(nome=f"{MARCA} {sufixo}", email=f"{MARCA.lower()}.{sufixo.lower()}@exemplo.org",
                    senha_hash=gerar_hash(SENHA))
        db.add(u); db.flush()
        v = UsuarioEdicao(usuario_id=u.id, edicao_id=edicao.id, perfil_id=perfis[perfil].id)
        db.add(v); db.flush()
        for i in instituicoes:
            db.add(UsuarioInstituicao(usuario_edicao_id=v.id, instituicao_id=i))
        return u

    sf = usuario("Equipe", "Ser Feliz")
    coord = usuario("Coord", "Coordenacao")
    monitor = usuario("Monitor", "Monitoria - monitores", [inst.id])
    db.commit()

    try:
        cs = TestClient(app); entrar(cs, sf.email)
        cc = TestClient(app); entrar(cc, coord.email)
        cm = TestClient(app); entrar(cm, monitor.email)

        print("\nO perfil Ser Feliz ve, mas nao edita")
        r = cs.get("/auth/eu")
        perms = set()
        if r.status_code == 200:
            for v in r.json().get("vinculos", []):
                perms |= set(v.get("permissoes", []))
        verifica("tem ver_criancas, ver_cartoes e marcar_retirada_cartao",
                 {"ver_criancas", "ver_cartoes", "marcar_retirada_cartao"} <= perms, str(perms))
        verifica("nao tem nenhuma permissao de editar",
                 not perms & {"editar_criancas", "subir_cartoes", "editar_padrinhos",
                              "conferir_cartoes", "enviar_cartoes"}, str(perms))

        r = cs.get("/criancas", params={"edicao_id": edicao.id, "por_pagina": 50})
        codigos = sorted(i["codigo"] for i in r.json().get("itens", [])) if r.status_code == 200 else []
        verifica("ve a lista geral inteira (as duas instituicoes)", codigos == ["S1", "S2"],
                 f"{r.status_code} {codigos}")
        r = cs.get(f"/criancas/{c1.id}")
        verifica("abre a ficha da crianca", r.status_code == 200, str(r.status_code))
        r = cs.patch(f"/criancas/{c1.id}", json={"nome": "Outro"})
        verifica("nao edita a crianca (403)", r.status_code == 403, str(r.status_code))
        r = cs.get("/cartoes/pastas", params={"edicao_id": edicao.id})
        verifica("abre as pastas de cartoes", r.status_code == 200, str(r.status_code))
        r = cs.delete("/cartoes/999999999")
        verifica("nao apaga cartao (403)", r.status_code == 403, str(r.status_code))

        print("\nA pagina Ser Feliz")
        r = cs.get("/ser-feliz/padrinhos", params={"edicao_id": edicao.id})
        lista = r.json() if r.status_code == 200 else []
        verifica("lista todos os padrinhos, em ordem de nome",
                 [p["nome"] for p in lista] == ["Ana Padrinho", "Bia Padrinho", "Caio Sem Crianca"],
                 f"{r.status_code} {lista}")
        ana = next((p for p in lista if p["padrinho_id"] == p_ana.id), {})
        verifica("com as criancas de cada um",
                 [(c["codigo"], c["tipo"]) for c in ana.get("criancas", [])]
                 == [("S1", "cesta"), ("S2", "festa")], str(ana))
        verifica("ninguem retirou ainda", all(p["cartao_retirado_em"] is None for p in lista))

        r = cs.post(f"/ser-feliz/padrinhos/{p_ana.id}/retirou", json={"edicao_id": edicao.id})
        verifica("marca a retirada", r.status_code == 200 and r.json()["cartao_retirado_em"],
                 f"{r.status_code} {r.text[:200]}")
        primeira = r.json().get("cartao_retirado_em") if r.status_code == 200 else None
        verifica("guarda quem marcou", r.status_code == 200
                 and r.json()["cartao_retirado_por_nome"] == f"{MARCA} Equipe", r.text[:200])
        r = cc.post(f"/ser-feliz/padrinhos/{p_ana.id}/retirou", json={"edicao_id": edicao.id})
        verifica("marcar de novo nao muda hora nem quem marcou",
                 r.status_code == 200 and r.json()["cartao_retirado_em"] == primeira
                 and r.json()["cartao_retirado_por_nome"] == f"{MARCA} Equipe", r.text[:200])
        r = cs.get("/ser-feliz/resumo", params={"edicao_id": edicao.id})
        verifica("o painel conta 1 de 3 retiraram",
                 r.status_code == 200 and r.json() == {"padrinhos": 3, "retiraram": 1}, r.text[:200])
        r = cm.get("/ser-feliz/resumo", params={"edicao_id": edicao.id})
        verifica("o monitor nao ve o resumo (403)", r.status_code == 403, str(r.status_code))
        r = cs.post(f"/ser-feliz/padrinhos/{p_ana.id}/desfazer", json={"edicao_id": edicao.id})
        verifica("desfaz", r.status_code == 200 and r.json()["cartao_retirado_em"] is None
                 and r.json()["cartao_retirado_por_nome"] is None, r.text[:200])

        print("\nQuem entra")
        r = cc.get("/ser-feliz/padrinhos", params={"edicao_id": edicao.id})
        verifica("a coordenacao entra", r.status_code == 200, str(r.status_code))
        r = cm.get("/ser-feliz/padrinhos", params={"edicao_id": edicao.id})
        verifica("o monitor nao entra (403)", r.status_code == 403, str(r.status_code))
        r = cm.post(f"/ser-feliz/padrinhos/{p_bia.id}/retirou", json={"edicao_id": edicao.id})
        verifica("o monitor nao marca (403)", r.status_code == 403, str(r.status_code))
        r = cs.post(f"/ser-feliz/padrinhos/{p_bia.id}/retirou", json={"edicao_id": edicao.id + 99999})
        verifica("edicao que nao alcanca: 404", r.status_code == 404, str(r.status_code))
    finally:
        limpar(db, log_inicial)
        db.close()

    print(f"\n{ok} verificacoes ok, {len(falhas)} falha(s)")
    if falhas:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
