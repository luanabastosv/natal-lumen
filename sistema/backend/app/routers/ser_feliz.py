"""A pagina Ser Feliz: no evento o pessoal do Ser Feliz entrega ao padrinho,
em maos, o cartao que a crianca fez, e marca aqui quem ja retirou.

A lista e de TODOS os padrinhos da edicao, com as criancas de cada um. A
retirada e do padrinho, nao do cartao: ele leva os de todas as criancas dele
de uma vez.
"""

from collections import defaultdict
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Apadrinhamento, Crianca, Instituicao, Padrinho, Usuario
from app.schemas.ser_feliz import CriancaDoPadrinho, PadrinhoSerFeliz, ResumoSerFeliz, RetiradaIn
from app.seguranca.contexto import ContextoAcesso
from app.seguranca.dependencias import exige_permissao

router = APIRouter(prefix="/ser-feliz", tags=["ser-feliz"])

BD = Annotated[Session, Depends(get_db)]
Marcar = Annotated[ContextoAcesso, Depends(exige_permissao("marcar_retirada_cartao"))]

PERMISSAO = "marcar_retirada_cartao"


def _exige_edicao(ctx: ContextoAcesso, edicao_id: int) -> None:
    if not ctx.alcanca_edicao(edicao_id, PERMISSAO):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Edicao nao encontrada.")


def _criancas_por_padrinho(db: Session, ids: list[int]) -> dict[int, list[CriancaDoPadrinho]]:
    if not ids:
        return {}
    linhas = db.execute(
        select(
            Apadrinhamento.padrinho_id,
            Apadrinhamento.tipo,
            Crianca.id,
            Crianca.codigo,
            Crianca.nome,
            Instituicao.nome,
        )
        .join(Crianca, Crianca.id == Apadrinhamento.crianca_id)
        .join(Instituicao, Instituicao.id == Crianca.instituicao_id)
        .where(Apadrinhamento.padrinho_id.in_(ids))
        .order_by(Crianca.codigo, Apadrinhamento.tipo)
    ).all()
    por_padrinho: dict[int, list[CriancaDoPadrinho]] = defaultdict(list)
    for padrinho_id, tipo, crianca_id, codigo, nome, instituicao in linhas:
        por_padrinho[padrinho_id].append(
            CriancaDoPadrinho(
                crianca_id=crianca_id, codigo=codigo, nome=nome, instituicao=instituicao, tipo=tipo
            )
        )
    return por_padrinho


def _saida(
    padrinho: Padrinho, criancas: list[CriancaDoPadrinho], nomes: dict[int, str]
) -> PadrinhoSerFeliz:
    return PadrinhoSerFeliz(
        padrinho_id=padrinho.id,
        nome=padrinho.nome,
        whatsapp=padrinho.whatsapp,
        criancas=criancas,
        cartao_retirado_em=padrinho.cartao_retirado_em,
        cartao_retirado_por_nome=nomes.get(padrinho.cartao_retirado_por),
    )


def _nomes(db: Session, ids: set[int | None]) -> dict[int, str]:
    ids = {i for i in ids if i is not None}
    if not ids:
        return {}
    return dict(db.execute(select(Usuario.id, Usuario.nome).where(Usuario.id.in_(ids))).all())


@router.get("/padrinhos", response_model=list[PadrinhoSerFeliz])
def listar(db: BD, ctx: Marcar, edicao_id: int):
    """Todos os padrinhos da edicao, em ordem de nome, com as criancas deles."""
    _exige_edicao(ctx, edicao_id)
    padrinhos = db.scalars(
        select(Padrinho).where(Padrinho.edicao_id == edicao_id).order_by(Padrinho.nome)
    ).all()
    criancas = _criancas_por_padrinho(db, [p.id for p in padrinhos])
    nomes = _nomes(db, {p.cartao_retirado_por for p in padrinhos})
    return [_saida(p, criancas.get(p.id, []), nomes) for p in padrinhos]


@router.get("/resumo", response_model=ResumoSerFeliz)
def resumo(db: BD, ctx: Marcar, edicao_id: int):
    """O numero do painel do Ser Feliz: quantos padrinhos ja retiraram o
    cartao, de quantos. Mesma conta da pagina (todos os padrinhos)."""
    _exige_edicao(ctx, edicao_id)
    padrinhos, retiraram = db.execute(
        select(func.count(Padrinho.id), func.count(Padrinho.cartao_retirado_em)).where(
            Padrinho.edicao_id == edicao_id
        )
    ).one()
    return ResumoSerFeliz(padrinhos=padrinhos, retiraram=retiraram)


def _padrinho(db: Session, ctx: ContextoAcesso, padrinho_id: int, edicao_id: int) -> Padrinho:
    _exige_edicao(ctx, edicao_id)
    padrinho = db.scalar(
        select(Padrinho).where(Padrinho.id == padrinho_id, Padrinho.edicao_id == edicao_id)
    )
    if padrinho is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Padrinho nao encontrado.")
    return padrinho


def _depois(db: Session, padrinho: Padrinho) -> PadrinhoSerFeliz:
    db.commit()
    db.refresh(padrinho)
    criancas = _criancas_por_padrinho(db, [padrinho.id]).get(padrinho.id, [])
    return _saida(padrinho, criancas, _nomes(db, {padrinho.cartao_retirado_por}))


@router.post("/padrinhos/{padrinho_id}/retirou", response_model=PadrinhoSerFeliz)
def marcar_retirada(padrinho_id: int, dados: RetiradaIn, db: BD, ctx: Marcar):
    """Marca que o padrinho retirou o cartao. Marcar de novo nao muda a hora
    nem quem marcou (dois celulares, duplo toque)."""
    padrinho = _padrinho(db, ctx, padrinho_id, dados.edicao_id)
    if padrinho.cartao_retirado_em is None:
        padrinho.cartao_retirado_em = datetime.now(UTC)
        padrinho.cartao_retirado_por = ctx.usuario.id
    return _depois(db, padrinho)


@router.post("/padrinhos/{padrinho_id}/desfazer", response_model=PadrinhoSerFeliz)
def desfazer_retirada(padrinho_id: int, dados: RetiradaIn, db: BD, ctx: Marcar):
    padrinho = _padrinho(db, ctx, padrinho_id, dados.edicao_id)
    padrinho.cartao_retirado_em = None
    padrinho.cartao_retirado_por = None
    return _depois(db, padrinho)
