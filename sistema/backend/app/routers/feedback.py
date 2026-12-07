"""O feedback da equipe depois do evento.

Quando a administracao finaliza a edicao, cada pessoa da equipe encontra no
painel o agradecimento e duas perguntas abertas: o que mais marcou e onde
podemos melhorar. A resposta vai para a coordenacao
geral e a administracao geral, que leem tudo aqui. A coordenacao nao responde:
e ela quem le.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Edicao, FeedbackEvento, Perfil, Usuario, UsuarioEdicao
from app.seeds.perfis_permissoes import PERFIS_DEPOIS_DO_EVENTO
from app.seguranca.contexto import ContextoAcesso
from app.seguranca.dependencias import Contexto
from app.servicos.log import registrar

router = APIRouter(prefix="/feedback", tags=["feedback"])

BD = Annotated[Session, Depends(get_db)]


class FeedbackIn(BaseModel):
    gostou: str | None = Field(default=None, max_length=2000)
    melhorar: str | None = Field(default=None, max_length=2000)

    @field_validator("gostou", "melhorar")
    @classmethod
    def _texto(cls, v: str | None) -> str | None:
        v = (v or "").strip()
        return v or None

    @model_validator(mode="after")
    def _alguma(self):
        if not self.gostou and not self.melhorar:
            raise ValueError("Escreva ao menos uma das duas respostas.")
        return self


class MeuFeedback(BaseModel):
    # Aparece a janela: a edicao foi finalizada, a pessoa e da equipe e ainda
    # nao respondeu.
    pedir: bool
    respondido: bool


class FeedbackOut(BaseModel):
    id: int
    nome: str
    perfil: str
    gostou: str | None
    melhorar: str | None
    criado_em: str


class Feedbacks(BaseModel):
    respostas: list[FeedbackOut]
    # Quantas pessoas da equipe podiam responder (sem a coordenacao geral):
    # a tela mostra "12 de 40".
    equipe: int


def _perfil_na_equipe(ctx: ContextoAcesso, edicao_id: int) -> str | None:
    """O perfil de quem responde: a equipe da edicao que encerrou o trabalho.
    Ficam de fora quem continua depois do evento (a coordenacao geral, que le
    as respostas, e o apadrinhamento online, que segue captando) e a
    administracao geral."""
    if ctx.admin_geral:
        return None
    for v in ctx.vinculos:
        if v.edicao_id == edicao_id and v.perfil not in PERFIS_DEPOIS_DO_EVENTO:
            return v.perfil
    return None


def _edicao(db: Session, edicao_id: int) -> Edicao:
    edicao = db.get(Edicao, edicao_id)
    if edicao is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Edicao nao encontrada.")
    return edicao


def _ja_respondeu(db: Session, edicao_id: int, usuario_id: int) -> bool:
    return db.scalar(
        select(FeedbackEvento.id).where(
            FeedbackEvento.edicao_id == edicao_id, FeedbackEvento.usuario_id == usuario_id
        )
    ) is not None


@router.get("/{edicao_id}/meu", response_model=MeuFeedback)
def meu(edicao_id: int, db: BD, ctx: Contexto):
    perfil = _perfil_na_equipe(ctx, edicao_id)
    if perfil is None:
        return MeuFeedback(pedir=False, respondido=False)
    respondido = _ja_respondeu(db, edicao_id, ctx.usuario.id)
    finalizada = _edicao(db, edicao_id).finalizada_em is not None
    return MeuFeedback(pedir=finalizada and not respondido, respondido=respondido)


@router.post("/{edicao_id}", response_model=MeuFeedback, status_code=status.HTTP_201_CREATED)
def responder(edicao_id: int, dados: FeedbackIn, db: BD, ctx: Contexto):
    perfil = _perfil_na_equipe(ctx, edicao_id)
    if perfil is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "O feedback e da equipe desta edicao.")
    if _edicao(db, edicao_id).finalizada_em is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "O feedback abre quando o evento e finalizado.")
    db.add(FeedbackEvento(edicao_id=edicao_id, usuario_id=ctx.usuario.id, perfil=perfil, **dados.model_dump()))
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Voce ja respondeu. Obrigado!") from None
    registrar(db, "feedback_respondido", usuario_id=ctx.usuario.id, tabela="edicoes", registro_id=edicao_id)
    db.commit()
    return MeuFeedback(pedir=False, respondido=True)


@router.get("/{edicao_id}", response_model=Feedbacks)
def listar(edicao_id: int, db: BD, ctx: Contexto):
    """As respostas da edicao: so a coordenacao geral e a administracao geral."""
    if not ctx.e_coordenacao_geral(edicao_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "O feedback e lido pela coordenacao geral.")
    _edicao(db, edicao_id)
    linhas = db.execute(
        select(FeedbackEvento, Usuario.nome)
        .join(Usuario, Usuario.id == FeedbackEvento.usuario_id)
        .where(FeedbackEvento.edicao_id == edicao_id)
        .order_by(FeedbackEvento.criado_em.desc(), FeedbackEvento.id.desc())
    ).all()
    equipe = db.scalar(
        select(func.count(func.distinct(UsuarioEdicao.usuario_id)))
        .join(Perfil, Perfil.id == UsuarioEdicao.perfil_id)
        .join(Usuario, Usuario.id == UsuarioEdicao.usuario_id)
        .where(
            UsuarioEdicao.edicao_id == edicao_id,
            UsuarioEdicao.ativo.is_(True),
            Usuario.ativo.is_(True),
            Usuario.admin_geral.is_(False),
            Perfil.nome.not_in(PERFIS_DEPOIS_DO_EVENTO),
        )
    ) or 0
    return Feedbacks(
        respostas=[
            FeedbackOut(
                id=f.id,
                nome=nome,
                perfil=f.perfil,
                gostou=f.gostou,
                melhorar=f.melhorar,
                criado_em=f.criado_em.isoformat(),
            )
            for f, nome in linhas
        ],
        equipe=equipe,
    )
