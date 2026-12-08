"""Instituicoes. Pertencem a uma cidade e persistem entre anos."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.models import (
    Cidade,
    Crianca,
    DiaEvento,
    Edicao,
    Instituicao,
    InstituicaoDia,
    Perfil,
    Usuario,
    UsuarioEdicao,
    UsuarioInstituicao,
)
from app.schemas.cadastros import (
    FichaInstituicao,
    PessoaDaInstituicao,
    DependenciasOut,
    InstituicaoEditar,
    InstituicaoIn,
    InstituicaoOut,
)
from app.seguranca.contexto import ContextoAcesso
from app.seguranca.dependencias import Contexto, exige_permissao
from app.servicos import codigos, exclusao, participacao
from app.servicos.log import registrar, valores

router = APIRouter(prefix="/instituicoes", tags=["cadastros"])

BD = Annotated[Session, Depends(get_db)]
Cadastros = Annotated[ContextoAcesso, Depends(exige_permissao("gerenciar_cadastros"))]
VerCriancas = Annotated[ContextoAcesso, Depends(exige_permissao("ver_criancas"))]


def _saida(inst: Instituicao, extra: dict | None = None) -> InstituicaoOut:
    extra = extra or {}
    return InstituicaoOut(
        id=inst.id,
        cidade_id=inst.cidade_id,
        cidade=inst.cidade.nome,
        nome=inst.nome,
        sigla=inst.sigla,
        responsavel=inst.responsavel,
        telefone=inst.telefone,
        endereco=inst.endereco,
        ativo=inst.ativo,
        dia_evento_id=extra.get("dia_evento_id"),
        dia_evento=extra.get("dia_evento"),
        dia_evento_descricao=extra.get("dia_evento_descricao"),
        onibus=extra.get("onibus", 0),
        criancas=extra.get("criancas", 0),
        monitor_responsavel_id=extra.get("monitor_responsavel_id"),
        monitor_responsavel=extra.get("monitor_responsavel"),
        monitor_responsavel_whatsapp=extra.get("monitor_responsavel_whatsapp"),
        codigos_atualizados=extra.get("codigos_atualizados", 0),
        na_edicao=extra.get("na_edicao", False),
    )


def _cidades_do_usuario(db: Session, ctx: ContextoAcesso) -> list[int]:
    """Cidades das edicoes que o usuario alcanca."""
    if not ctx.edicoes:
        return []
    return list(
        db.scalars(select(Edicao.cidade_id).where(Edicao.id.in_(ctx.edicoes))).all()
    )


def _conferir_cidade(db: Session, ctx: ContextoAcesso, cidade_id: int) -> None:
    if ctx.admin_geral:
        return
    if cidade_id not in _cidades_do_usuario(db, ctx):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Esta instituicao nao e de uma cidade sua."
        )


def _buscar(db: Session, ctx: ContextoAcesso, instituicao_id: int) -> Instituicao:
    inst = db.get(Instituicao, instituicao_id)
    if inst is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Instituicao nao encontrada.")

    _conferir_cidade(db, ctx, inst.cidade_id)
    return inst


@router.get("", response_model=list[InstituicaoOut])
def listar(
    db: BD,
    ctx: Contexto,
    cidade_id: int | None = None,
    edicao_id: int | None = None,
    fora_da_edicao: bool = False,
):
    """Lista as instituicoes das cidades que o usuario alcanca.

    Nao filtra pelas instituicoes atribuidas em usuario_instituicao: o nome da
    instituicao nao e dado sensivel, e comissarios precisam ver a lista para
    entender de onde vem cada crianca. O filtro fino vale para as criancas.
    """
    consulta = (
        select(Instituicao)
        .options(joinedload(Instituicao.cidade))
        .order_by(Instituicao.nome)
    )

    if not ctx.admin_geral:
        cidades = _cidades_do_usuario(db, ctx)
        if not cidades:
            return []
        consulta = consulta.where(Instituicao.cidade_id.in_(cidades))

    if cidade_id is not None:
        consulta = consulta.where(Instituicao.cidade_id == cidade_id)

    if edicao_id is not None:
        # Com uma edicao escolhida, so as instituicoes da cidade dela fazem
        # sentido: as outras nao podem ter dia nesta edicao, e mostra-las so
        # levaria a um erro na cara do usuario.
        edicao = db.get(Edicao, edicao_id)
        if edicao is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Edicao nao encontrada.")
        consulta = consulta.where(Instituicao.cidade_id == edicao.cidade_id)
        # So as desta edicao; ou, com `fora_da_edicao`, as da cidade que ainda
        # nao entraram nela (as sugestoes de "Nova instituicao").
        ids = participacao.ids_na_edicao(edicao_id)
        consulta = consulta.where(
            Instituicao.id.not_in(ids) if fora_da_edicao else Instituicao.id.in_(ids)
        )

    instituicoes = db.scalars(consulta).all()

    # Com uma edicao escolhida, a listagem traz o dia marcado e quantas
    # criancas ha nela — e o que a tela de cadastro precisa mostrar.
    extras: dict[int, dict] = {}
    if edicao_id is not None and not fora_da_edicao:
        for i in instituicoes:
            extras.setdefault(i.id, {})["na_edicao"] = True
        for inst_id, dia_id, data, descricao, onibus in db.execute(
            select(
                InstituicaoDia.instituicao_id,
                InstituicaoDia.dia_evento_id,
                DiaEvento.data,
                DiaEvento.descricao,
                InstituicaoDia.onibus,
            )
            .join(DiaEvento, DiaEvento.id == InstituicaoDia.dia_evento_id)
            .where(InstituicaoDia.edicao_id == edicao_id)
        ).all():
            extras.setdefault(inst_id, {})["dia_evento_id"] = dia_id
            extras[inst_id]["dia_evento"] = data
            extras[inst_id]["dia_evento_descricao"] = descricao
            extras[inst_id]["onibus"] = onibus

        # Desistentes nao contam: o numero e de quem ainda vem para o evento,
        # o mesmo que a ficha da instituicao mostra.
        for inst_id, quantas in db.execute(
            select(Crianca.instituicao_id, func.count())
            .where(Crianca.edicao_id == edicao_id, Crianca.desistiu_em.is_(None))
            .group_by(Crianca.instituicao_id)
        ).all():
            extras.setdefault(inst_id, {})["criancas"] = quantas

        # O monitor responsavel e o telefone pessoal de um voluntario: so para
        # quem gerencia os cadastros da edicao, e nao para toda a equipe que
        # le a lista de instituicoes.
        if ctx.alcanca_edicao(edicao_id, "gerenciar_cadastros"):
            for inst_id, usuario_id, nome, whatsapp in db.execute(
                select(
                    UsuarioInstituicao.instituicao_id, Usuario.id, Usuario.nome, Usuario.whatsapp
                )
                .join(UsuarioEdicao, UsuarioEdicao.id == UsuarioInstituicao.usuario_edicao_id)
                .join(Usuario, Usuario.id == UsuarioEdicao.usuario_id)
                .where(
                    UsuarioEdicao.edicao_id == edicao_id,
                    UsuarioEdicao.ativo.is_(True),
                    Usuario.ativo.is_(True),
                    UsuarioInstituicao.responsavel.is_(True),
                )
            ).all():
                extras.setdefault(inst_id, {})["monitor_responsavel_id"] = usuario_id
                extras[inst_id]["monitor_responsavel"] = nome
                extras[inst_id]["monitor_responsavel_whatsapp"] = whatsapp

    return [_saida(i, extras.get(i.id)) for i in instituicoes]


@router.post("", response_model=InstituicaoOut, status_code=status.HTTP_201_CREATED)
def criar(dados: InstituicaoIn, db: BD, ctx: Cadastros):
    if db.get(Cidade, dados.cidade_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cidade nao encontrada.")

    _conferir_cidade(db, ctx, dados.cidade_id)
    if dados.edicao_id is not None:
        edicao = db.get(Edicao, dados.edicao_id)
        if (
            edicao is None
            or edicao.cidade_id != dados.cidade_id
            or not ctx.alcanca_edicao(dados.edicao_id, "gerenciar_cadastros")
        ):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                "A edicao nao e desta cidade, ou voce nao gerencia os cadastros dela.",
            )

    inst = Instituicao(**dados.model_dump(exclude={"edicao_id"}))
    inst.nome = inst.nome.strip()

    if inst.sigla:
        inst.sigla = inst.sigla.strip().upper()
    else:
        # Sugerida a partir do nome, evitando as que a cidade ja usa.
        usadas = set(
            db.scalars(
                select(Instituicao.sigla).where(
                    Instituicao.cidade_id == inst.cidade_id,
                    Instituicao.sigla.is_not(None),
                )
            ).all()
        )
        inst.sigla = codigos.sugerir_sigla(inst.nome, usadas)

    db.add(inst)

    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Esta cidade ja tem uma instituicao com este nome ou com esta sigla.",
        )

    if dados.edicao_id is not None:
        participacao.adicionar(db, dados.edicao_id, inst.id)

    registrar(
        db, "instituicao_criada", usuario_id=ctx.usuario.id,
        tabela="instituicoes", registro_id=inst.id,
        detalhes={"nome": inst.nome, "cidade_id": inst.cidade_id},
    )
    db.commit()
    db.refresh(inst)
    return _saida(inst)


def _passar_codigos_para(db: Session, inst: Instituicao, antiga: str, nova: str) -> int:
    """Troca a sigla nos codigos das criancas desta instituicao.

    Mudar a sigla no cadastro e nao mexer nos codigos deixava a planilha das
    criancas com o prefixo antigo — ES04 numa instituicao que hoje e SL. O
    numero de cada crianca nao muda: so o prefixo. Renumerar e outra coisa, que
    muda a ordem, e continua sendo a pedido, em /criancas/renumerar.

    Vale para todas as edicoes: a sigla e da instituicao e nao e de um ano so.
    """
    criancas = db.scalars(
        select(Crianca).where(Crianca.instituicao_id == inst.id)
    ).all()

    trocas = []
    for crianca in criancas:
        novo = codigos.trocar_sigla(crianca.codigo, antiga, nova)
        if novo and novo != crianca.codigo:
            trocas.append((crianca, novo))

    if not trocas:
        return 0

    # Codigo temporario primeiro: a unicidade e por edicao + instituicao +
    # codigo, e escrever direto esbarraria em quem ja tem o codigo de destino
    # no meio do caminho.
    for i, (crianca, _) in enumerate(trocas):
        crianca.codigo = f"~{i}"
    db.flush()

    for crianca, novo in trocas:
        crianca.codigo = novo

    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Trocar a sigla para {nova} esbarra em codigos que ja existem nesta "
            "instituicao. Confira os codigos das criancas antes de mudar a sigla.",
        )

    return len(trocas)


# O cadastro da instituicao e da CIDADE: o mesmo serve ao Natal Lumen e ao dos
# adolescentes. Renomear, trocar a sigla (o prefixo do codigo das criancas),
# desativar e apagar mudam as duas edicoes de uma vez, e apagar leva as
# criancas de todas. Por isso ficam com a coordenacao geral e a administracao;
# a coordenacao da edicao cria instituicao, mexe no contato e em tudo o que e
# da edicao (dia, onibus, monitor responsavel). Pedido dela em 07/12/2026.
_SO_DA_GERAL = ("nome", "sigla", "ativo")


def _so_a_geral_mexe_no_cadastro(ctx: ContextoAcesso, inst: Instituicao, mudancas: dict) -> None:
    if ctx.coordenacao_geral:
        return
    def norm(campo, v):
        if v is None:
            return None
        return v.strip().upper() if campo == "sigla" else (v.strip() if isinstance(v, str) else v)
    mexe = [
        c for c in _SO_DA_GERAL
        if c in mudancas and norm(c, mudancas[c]) != norm(c, getattr(inst, c))
    ]
    if mexe:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Nome, sigla e ativar/desativar a instituicao valem para todas as edicoes "
            "da cidade: so a coordenacao geral muda.",
        )


@router.patch("/{instituicao_id}", response_model=InstituicaoOut)
def editar(instituicao_id: int, dados: InstituicaoEditar, db: BD, ctx: Cadastros):
    inst = _buscar(db, ctx, instituicao_id)

    sigla_antiga = inst.sigla

    mudancas = dados.model_dump(exclude_unset=True)
    _so_a_geral_mexe_no_cadastro(ctx, inst, mudancas)
    antes = valores(inst, mudancas)
    for campo, valor in mudancas.items():
        if campo == "nome" and valor:
            valor = valor.strip()
        if campo == "sigla" and valor:
            valor = valor.strip().upper()
        setattr(inst, campo, valor)

    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Esta cidade ja tem uma instituicao com este nome ou com esta sigla.",
        )

    # A sigla e o prefixo do codigo das criancas: trocar uma sem a outra deixa
    # a planilha apontando para uma sigla que nao existe mais.
    trocados = 0
    if sigla_antiga and inst.sigla and inst.sigla != sigla_antiga:
        trocados = _passar_codigos_para(db, inst, sigla_antiga, inst.sigla)

    registrar(
        db, "instituicao_editada", usuario_id=ctx.usuario.id,
        tabela="instituicoes", registro_id=inst.id,
        detalhes={
            "campos": sorted(mudancas),
            "antes": antes,
            "depois": valores(inst, mudancas),
        },
    )
    if trocados:
        registrar(
            db, "criancas_nova_sigla", usuario_id=ctx.usuario.id,
            tabela="criancas", registro_id=inst.id,
            detalhes={
                "instituicao_id": inst.id,
                "de": sigla_antiga,
                "para": inst.sigla,
                "quantas": trocados,
            },
        )
    db.commit()
    db.refresh(inst)
    return _saida(inst, {"codigos_atualizados": trocados})


@router.get("/{instituicao_id}/dependencias", response_model=DependenciasOut)
def dependencias(instituicao_id: int, db: BD, ctx: Cadastros):
    """O que seria apagado junto com a instituicao. A tela pergunta isto antes.

    A conta e de TODAS as edicoes, nao so da que esta aberta na tela: o
    cadastro da instituicao e um so e atravessa os anos, entao apaga-lo leva
    tambem a lista que ela mandou nos anos anteriores.
    """
    inst = _buscar(db, ctx, instituicao_id)
    return exclusao.resumir(
        db, inst.id, inst.nome, exclusao.alcance_da_instituicao(instituicao_id)
    )


@router.delete("/{instituicao_id}", status_code=status.HTTP_204_NO_CONTENT)
def apagar(
    instituicao_id: int,
    db: BD,
    ctx: Cadastros,
    confirmar: Annotated[bool, Query()] = False,
):
    """Apaga uma instituicao VAZIA. So a coordenacao geral e a administracao
    (ver `_SO_DA_GERAL`).

    Desde 07/12/2026, instituicao com qualquer dado ligado (criancas de
    qualquer edicao) nao e apagada, nem confirmando: o cadastro atravessa os
    anos, e apagar em 2027 levaria a lista de 2026 junto. O caminho e
    desativar (`ativo=false`). Apagar sobra para a que entrou por engano e
    nunca recebeu nada. `confirmar` ficou na assinatura so por compatibilidade.
    """
    if not ctx.coordenacao_geral:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Apagar instituicao leva as criancas de todas as edicoes: so a coordenacao geral.",
        )
    inst = _buscar(db, ctx, instituicao_id)
    # Lidos antes do DELETE: depois dele o objeto nao pode mais ser consultado.
    nome, cidade_id = inst.nome, inst.cidade_id

    resumo = exclusao.resumir(
        db, instituicao_id, nome, exclusao.alcance_da_instituicao(instituicao_id)
    )
    # A conta inclui a propria instituicao; o que barra e o resto.
    ligados = sum(i.quantidade for i in resumo.itens if i.chave != "instituicoes")
    if ligados:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"{nome} tem {ligados} registro(s) ligados a ela, deste ano ou de "
            "anos anteriores. Para nao perder o historico, ela nao e apagada: desative.",
        )

    orfaos = exclusao.apagar_instituicao(db, instituicao_id)

    registrar(
        db, "instituicao_apagada", usuario_id=ctx.usuario.id,
        tabela="instituicoes", registro_id=instituicao_id,
        detalhes={
            "nome": nome,
            "cidade_id": cidade_id,
            "levou": {item.chave: item.quantidade for item in resumo.itens},
        },
    )
    db.commit()
    exclusao.remover_arquivos(orfaos)


@router.get("/{instituicao_id}/ficha", response_model=FichaInstituicao)
def ficha(instituicao_id: int, edicao_id: int, db: BD, ctx: VerCriancas):
    """A instituicao inteira numa janela: cadastro, dia, nucleo, quantas
    criancas, e quem da equipe responde por ela — com o contato de cada um.

    Aberta da lista de criancas, por quem alcanca a instituicao nesta edicao.
    """
    if not ctx.alcanca_edicao(edicao_id, "ver_criancas") or not ctx.alcanca_instituicao(
        edicao_id, instituicao_id
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Instituicao nao encontrada.")
    inst = db.get(Instituicao, instituicao_id)
    if inst is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Instituicao nao encontrada.")

    dia = db.scalar(
        select(InstituicaoDia).where(
            InstituicaoDia.edicao_id == edicao_id, InstituicaoDia.instituicao_id == instituicao_id
        ).options(joinedload(InstituicaoDia.dia_evento))
    )
    da_edicao = (Crianca.edicao_id == edicao_id) & (Crianca.instituicao_id == instituicao_id)
    criancas = db.scalar(select(func.count()).where(da_edicao, Crianca.desistiu_em.is_(None))) or 0
    desistentes = db.scalar(select(func.count()).where(da_edicao, Crianca.desistiu_em.is_not(None))) or 0

    equipe = db.execute(
        select(Usuario, Perfil.nome)
        .join(UsuarioEdicao, UsuarioEdicao.usuario_id == Usuario.id)
        .join(Perfil, Perfil.id == UsuarioEdicao.perfil_id)
        .join(UsuarioInstituicao, UsuarioInstituicao.usuario_edicao_id == UsuarioEdicao.id)
        .where(
            UsuarioEdicao.edicao_id == edicao_id,
            UsuarioEdicao.ativo.is_(True),
            Usuario.ativo.is_(True),
            UsuarioInstituicao.instituicao_id == instituicao_id,
        )
        .order_by(Usuario.nome)
    ).all()
    pessoa = lambda u: PessoaDaInstituicao(nome=u.nome, whatsapp=u.whatsapp, email=u.email)  # noqa: E731

    return FichaInstituicao(
        id=inst.id,
        nome=inst.nome,
        sigla=inst.sigla,
        responsavel=inst.responsavel,
        telefone=inst.telefone,
        endereco=inst.endereco,
        dia_evento=dia.dia_evento.data if dia else None,
        dia_evento_descricao=dia.dia_evento.descricao if dia else None,
        onibus=dia.onibus if dia else 0,
        nucleo=dia.nucleo if dia else None,
        cor_bata_nome=dia.cor_bata_nome if dia else None,
        cor_bata_hex=dia.cor_bata_hex if dia else None,
        criancas=criancas,
        desistentes=desistentes,
        monitores=[pessoa(u) for u, perfil in equipe if perfil.startswith("Monitoria")],
        comissarios=[pessoa(u) for u, perfil in equipe if perfil.startswith("Comissarios")],
    )
