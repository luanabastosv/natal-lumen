"""As criancas que faltam, divididas entre o apadrinhamento online.

Depois do evento os comissarios saem (ver `montar_contexto`), mas a festa
continua sendo apadrinhada. Quem segue e o perfil "Apadrinhamento online", que
trabalha como o comissario: so ve as criancas com o nome dele. Esta divisao e
o que poe o nome dele nelas.

"Falta" e nao ter NENHUM apadrinhamento daquele tipo, nem prometido: a
promessa ja tem padrinho e quem a registrou, e o que falta nela e o pagamento,
que a coordenacao cobra.
"""

from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Apadrinhamento, Crianca, Edicao, Instituicao, Perfil, Usuario, UsuarioEdicao
from app.models.tipos import TipoApadrinhamento
from app.seeds.perfis_permissoes import PERFIL_APADRINHAMENTO_ONLINE


def equipe_online(db: Session, edicao_id: int) -> list[tuple[int, str]]:
    """(id, nome) de quem esta no apadrinhamento online desta edicao."""
    return list(
        db.execute(
            select(Usuario.id, Usuario.nome)
            .join(UsuarioEdicao, UsuarioEdicao.usuario_id == Usuario.id)
            .join(Perfil, Perfil.id == UsuarioEdicao.perfil_id)
            .where(
                UsuarioEdicao.edicao_id == edicao_id,
                UsuarioEdicao.ativo.is_(True),
                Usuario.ativo.is_(True),
                Perfil.nome == PERFIL_APADRINHAMENTO_ONLINE,
            )
            .order_by(Usuario.nome, Usuario.id)
        ).all()
    )


def faltando(db: Session, edicao_id: int) -> list[tuple[Crianca, bool, bool]]:
    """(crianca, falta cesta, falta festa), so as que falta alguma coisa, sem
    as desistentes. Na ordem da lista: instituicao e codigo."""
    tem = defaultdict(set)
    for crianca_id, tipo in db.execute(
        select(Apadrinhamento.crianca_id, Apadrinhamento.tipo)
        .join(Crianca, Crianca.id == Apadrinhamento.crianca_id)
        .where(Crianca.edicao_id == edicao_id)
    ).all():
        tem[crianca_id].add(tipo)

    criancas = db.scalars(
        select(Crianca)
        .join(Instituicao, Instituicao.id == Crianca.instituicao_id)
        .where(Crianca.edicao_id == edicao_id, Crianca.desistiu_em.is_(None))
        .order_by(Instituicao.nome, Crianca.codigo, Crianca.id)
    ).all()
    saida = []
    for c in criancas:
        sem_cesta = TipoApadrinhamento.CESTA not in tem[c.id]
        sem_festa = TipoApadrinhamento.FESTA not in tem[c.id]
        if sem_cesta or sem_festa:
            saida.append((c, sem_cesta, sem_festa))
    return saida


def distribuir(db: Session, edicao: Edicao) -> dict:
    """Divide as criancas que faltam entre o apadrinhamento online, em
    rodizio: a mesma quantidade para cada um (no maximo uma de diferenca).

    Cada crianca vai inteira para uma pessoa: o que falta dela de cesta vira
    `comissario_id`, o que falta de festa vira `comissario_festa_id`. A parte
    que ja tem padrinho continua com quem estava. Rodar de novo (gente nova
    no time) redivide tudo o que ainda falta.

    Devolve quantas criancas cada um recebeu. Sem ninguem no apadrinhamento
    online, nao mexe em nada.
    """
    equipe = equipe_online(db, edicao.id)
    lista = faltando(db, edicao.id)
    por_pessoa = {usuario_id: 0 for usuario_id, _ in equipe}
    if not equipe:
        return {"equipe": [], "criancas": len(lista), "distribuidas": 0}

    # Quem estava antes, para o log: desfazer a divisao a mao e possivel.
    antes = {c.id: [c.comissario_id, c.comissario_festa_id] for c, _, _ in lista}
    for i, (crianca, sem_cesta, sem_festa) in enumerate(lista):
        usuario_id = equipe[i % len(equipe)][0]
        if sem_cesta:
            crianca.comissario_id = usuario_id
        if sem_festa:
            crianca.comissario_festa_id = usuario_id
        por_pessoa[usuario_id] += 1

    return {
        "equipe": [
            {"usuario_id": usuario_id, "nome": nome, "criancas": por_pessoa[usuario_id]}
            for usuario_id, nome in equipe
        ],
        "criancas": len(lista),
        "distribuidas": len(lista),
        "antes": antes,
    }
