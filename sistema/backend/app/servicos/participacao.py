"""Quais instituicoes participam de uma edicao.

O cadastro da instituicao e da cidade. Participar de uma edicao e:

  - ter sido adicionada a ela (edicao_instituicoes), ou
  - ja ter crianca, dia marcado ou monitor/comissario atribuido nela.

As tres ultimas entram para nada que ja tem dado sumir da lista da edicao:
uma crianca importada ou um dia marcado ja dizem que a instituicao esta ali.
"""

from sqlalchemy import Select, select, union
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.models import (
    Crianca,
    EdicaoInstituicao,
    InstituicaoDia,
    UsuarioEdicao,
    UsuarioInstituicao,
)


def ids_na_edicao(edicao_id: int) -> Select:
    """Subconsulta com os ids das instituicoes que participam da edicao."""
    return union(
        select(EdicaoInstituicao.instituicao_id).where(EdicaoInstituicao.edicao_id == edicao_id),
        select(Crianca.instituicao_id).where(Crianca.edicao_id == edicao_id),
        select(InstituicaoDia.instituicao_id).where(InstituicaoDia.edicao_id == edicao_id),
        select(UsuarioInstituicao.instituicao_id)
        .join(UsuarioEdicao, UsuarioEdicao.id == UsuarioInstituicao.usuario_edicao_id)
        .where(UsuarioEdicao.edicao_id == edicao_id, UsuarioInstituicao.ativo.is_(True)),
    )


def adicionar(db: Session, edicao_id: int, instituicao_id: int) -> None:
    db.execute(
        pg_insert(EdicaoInstituicao)
        .values(edicao_id=edicao_id, instituicao_id=instituicao_id)
        .on_conflict_do_nothing()
    )


__all__ = ["ids_na_edicao", "adicionar"]
