"""Padrinhos, apadrinhamentos e pagamentos.

Um padrinho pertence a uma edicao (cidade + ano) e nao persiste entre anos.
Pode apadrinhar varias criancas, inclusive de outra cidade — e nesse caso o
registro fica visivel pelos dois lados: pela edicao do padrinho e pela da
crianca.

Quem liga as duas pontas e o comissario, e cada apadrinhamento guarda qual foi
(`apadrinhamentos.comissario_id`): o mesmo padrinho recebe criancas de
comissarios diferentes, e sem isso ninguem sabe quem cobra o que. O outro lado
da mesma moeda e a regra em `criar_apadrinhamento`: o comissario so apadrinha
as criancas da propria lista.
"""

import io
import zipfile
from datetime import UTC, datetime
from decimal import Decimal

DOIS_DECIMAIS = Decimal("0.01")
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import Response
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, selectinload

from app.database import get_db
from app.models import (
    Apadrinhamento,
    CobrancaCartao,
    Crianca,
    Edicao,
    EnvioCartao,
    Padrinho,
    Pagamento,
    Usuario,
)
from app.models.tipos import TipoApadrinhamento
from app.schemas.cadastros import DependenciasOut
from app.schemas.padrinhos import (
    ApadrinhamentoEditar,
    ApadrinharComPagamento,
    ApadrinhamentoResumo,
    CobrancaOut,
    EnvioCartaoOut,
    PadrinhoEditar,
    PadrinhoIn,
    PadrinhoOut,
    PaginaPadrinhos,
    PaginaPagamentos,
    PadrinhoParecido,
    PagamentoEditar,
    PagamentoIn,
    PagamentoOut,
    TrocarCriancaIn,
)
from app.servicos.apadrinhamento import confirmado
from app.seguranca.contexto import ContextoAcesso
from app.seguranca.dependencias import exige_permissao
from app.servicos import agradecimento, cobrancas, comprovantes, exclusao, whatsapp
from app.servicos.arquivos import limpar_texto
from app.servicos.log import registrar, valores
from app.servicos.nomes import mesmo_nome, nome_proprio, parecenca, primeiro_nome_igual

router = APIRouter(tags=["padrinhos"])

BD = Annotated[Session, Depends(get_db)]
Ver = Annotated[ContextoAcesso, Depends(exige_permissao("ver_padrinhos"))]
Editar = Annotated[ContextoAcesso, Depends(exige_permissao("editar_padrinhos"))]
# Registrar o pagamento do proprio padrinho — o comissario tem. E o que
# CONFIRMA o apadrinhamento dele: sem isto, o que ele capta nao aparece em
# numero nenhum ate a coordenacao passar por ali.
Pagar = Annotated[
    ContextoAcesso, Depends(exige_permissao("registrar_pagamentos_padrinho"))
]
# Mexer no dinheiro ja registrado: conferir e apagar. So a coordenacao — quem
# registra o dinheiro nao e quem audita o registro.
Auditar = Annotated[ContextoAcesso, Depends(exige_permissao("registrar_pagamentos"))]
# Desfazer engano de captacao: apagar padrinho, e desfazer apadrinhamento MESMO
# ja pago. So a coordenacao.
Excluir = Annotated[ContextoAcesso, Depends(exige_permissao("excluir_padrinhos"))]


# ---------------------------------------------------------------- alcance

def _edicoes(ctx: ContextoAcesso, permissao: str) -> list[int]:
    return ctx.edicoes_com(permissao)


def _filtro_padrinhos(ctx: ContextoAcesso, permissao: str):
    """Padrinhos das edicoes que o usuario alcanca.

    Tambem alcanca o padrinho de outra edicao que apadrinhou uma crianca de uma
    edicao sua — e o caso entre cidades, visivel pelos dois lados.
    """
    if ctx.admin_geral:
        return Padrinho.id.is_not(None)

    edicoes = _edicoes(ctx, permissao)
    if not edicoes:
        return Padrinho.id.is_(None)

    pelo_lado_da_crianca = select(Apadrinhamento.padrinho_id).join(
        Crianca, Crianca.id == Apadrinhamento.crianca_id
    ).where(Crianca.edicao_id.in_(edicoes))

    return or_(
        Padrinho.edicao_id.in_(edicoes),
        Padrinho.id.in_(pelo_lado_da_crianca),
    )


def _e_meu(ctx: ContextoAcesso, db: Session, apadrinhamento: Apadrinhamento) -> bool:
    """Se este apadrinhamento pode ser MEXIDO por quem esta pedindo.

    Um padrinho recebe criancas de varios comissarios, e cada apadrinhamento
    guarda quem o registrou. O comissario de base so mexe nos proprios: editar
    ou desfazer o do colega mudaria o trabalho — e o numero — de outra pessoa,
    sem ela saber.

    Quem NAO e filtrado crianca a crianca (a coordenacao da captacao, a
    coordenacao da cidade, a administracao geral) passa sempre: e justamente
    para isso que existe quem coordena. Ver `so_proprias_criancas` em
    seguranca/contexto.py, que e o mesmo teste que o painel usa.
    """
    crianca = db.get(Crianca, apadrinhamento.crianca_id)
    if crianca is None or not ctx.so_proprias_criancas(crianca.edicao_id):
        return True
    return apadrinhamento.comissario_id == ctx.usuario.id


DO_COLEGA = (
    "Este apadrinhamento foi registrado por outra pessoa do time. "
    "Peca a quem coordena a captacao."
)

PAGAMENTO_DO_COLEGA = (
    "Este pagamento foi registrado por outra pessoa do time. So quem o "
    "registrou, ou a coordenacao, mexe no comprovante dele."
)


def _pagamento_e_meu(ctx: ContextoAcesso, pagamento: Pagamento, padrinho: Padrinho) -> bool:
    """O mesmo `_e_meu`, do lado do dinheiro: o comissario de base so troca ou
    baixa o comprovante do pagamento que ele registrou. Pagamento antigo, sem
    quem registrou, e de quem registrou os apadrinhamentos que ele quita."""
    if not ctx.so_proprias_criancas(padrinho.edicao_id):
        return True
    if pagamento.registrado_por is not None:
        return pagamento.registrado_por == ctx.usuario.id
    return bool(pagamento.apadrinhamentos) and all(
        a.comissario_id == ctx.usuario.id for a in pagamento.apadrinhamentos
    )



def _saida(padrinho: Padrinho) -> PadrinhoOut:
    resumos = []
    combinado = Decimal("0")
    pago = Decimal("0")

    pendencias = 0
    for a in padrinho.apadrinhamentos:
        quitado = a.pagamento_id is not None
        # O mais recente manda: uma falha seguida de reenvio bem-sucedido
        # tem de aparecer como enviado. Depois de uma troca de crianca, so
        # contam os envios da crianca nova: o "enviado" de antes era o
        # agradecimento da que desistiu.
        envios = [
            e for e in a.envios if a.trocado_em is None or e.criado_em >= a.trocado_em
        ]
        ultimo = max(envios, key=lambda e: e.criado_em, default=None)
        combinado += a.valor
        if quitado:
            pago += a.valor
        pendencia = _pendencia(a)
        if pendencia:
            pendencias += 1
        antes = a.trocado_de
        resumos.append(
            ApadrinhamentoResumo(
                id=a.id,
                crianca_id=a.crianca_id,
                crianca_primeiro_nome=a.crianca.primeiro_nome,
                crianca_codigo=a.crianca.codigo,
                crianca_nome=a.crianca.nome,
                crianca_idade=a.crianca.idade,
                crianca_desistiu_em=a.crianca.desistiu_em,
                tipo=a.tipo,
                valor=a.valor,
                pago=quitado,
                vai_ao_evento=a.vai_ao_evento,
                aguardando_link=not quitado and a.cobranca_id is not None,
                comissario_id=a.comissario_id,
                comissario=a.comissario.nome if a.comissario else None,
                cartao_status=ultimo.status if ultimo else None,
                cartao_enviado_em=ultimo.criado_em if ultimo else None,
                trocado_de_codigo=antes.codigo if antes else None,
                trocado_de_nome=antes.nome if antes else None,
                trocado_de_primeiro_nome=antes.primeiro_nome if antes else None,
                trocado_em=a.trocado_em,
                troca_avisada_em=a.troca_avisada_em,
                pendencia=pendencia,
            )
        )

    return PadrinhoOut(
        id=padrinho.id,
        edicao_id=padrinho.edicao_id,
        edicao=padrinho.edicao.nome,
        cidade=padrinho.edicao.cidade.nome,
        ano=padrinho.edicao.ano,
        nome=padrinho.nome,
        whatsapp=padrinho.whatsapp,
        email=padrinho.email,
        observacoes=padrinho.observacoes,
        membro_ser_feliz=padrinho.membro_ser_feliz,
        interesse_mensal=padrinho.interesse_mensal,
        criado_em=padrinho.criado_em,
        criado_por_id=padrinho.criado_por,
        criado_por=padrinho.criador.nome if padrinho.criador else None,
        apadrinhamentos=resumos,
        # Quantizados para o total sair sempre com duas casas: sem isto um
        # padrinho sem pagamento devolvia "0" e outro devolvia "240.00".
        total_combinado=combinado.quantize(DOIS_DECIMAIS),
        total_pago=pago.quantize(DOIS_DECIMAIS),
        links_abertos=[
            saida_cobranca(c) for c in padrinho.cobrancas if c.status == "aguardando"
        ],
        pendencias=pendencias,
    )


def _pendencia(a: Apadrinhamento) -> str | None:
    """O que falta fazer com este apadrinhamento depois de uma desistencia.

    "trocar": a crianca desistiu e o pagamento segue preso a quem nao vai. So
    o que ja foi pago: promessa e link sem pagamento nao seguram dinheiro, e se
    desfazem como qualquer outro.
    "avisar": ja passou para outra crianca, e o padrinho ainda nao sabe.
    """
    if a.crianca.desistiu_em is not None and a.pagamento_id is not None:
        return "trocar"
    if a.trocado_em is not None and a.troca_avisada_em is None:
        return "avisar"
    return None


def saida_cobranca(cobranca: CobrancaCartao) -> CobrancaOut:
    """O link de pagamento, com as criancas que ele segura."""
    criancas = [
        f"{a.crianca.codigo} {a.crianca.nome} ({a.tipo})"
        for a in cobranca.apadrinhamentos
    ]
    return CobrancaOut(
        id=cobranca.id,
        padrinho_id=cobranca.padrinho_id,
        valor=cobranca.valor,
        status=cobranca.status,
        status_mercadopago=cobranca.status_mercadopago,
        link=cobranca.link,
        expira_em=cobranca.expira_em,
        criado_em=cobranca.criado_em,
        criado_por_id=cobranca.criado_por,
        criado_por=cobranca.criador.nome if cobranca.criador else None,
        pagamento_id=cobranca.pagamento_id,
        criancas=criancas,
    )


def _ja_enviado(db: Session, modelo, chave: str | None):
    """O registro que este mesmo pedido ja criou, se ele esta chegando de novo.

    A tela gera uma chave por tentativa. Quando a conexao cai depois de o
    servidor gravar, a pessoa clica outra vez e o pedido repete — e a resposta
    certa e o que ja foi gravado, nao um segundo registro.
    """
    if not chave:
        return None
    return db.scalar(select(modelo).where(modelo.chave_envio == chave))


def _gravar_com_chave(db: Session, modelo, chave: str | None):
    """flush que entende o pedido repetido chegando AO MESMO TEMPO que o primeiro.

    `_ja_enviado` cobre o caso comum, a repeticao depois de um erro. Este cobre
    os dois pedidos em voo juntos: o segundo bate na unicidade da chave, e
    devolve o registro do primeiro. Devolve None quando gravou normalmente.
    """
    try:
        db.flush()
        return None
    except IntegrityError:
        db.rollback()
        ja = _ja_enviado(db, modelo, chave)
        if ja is None:
            raise
        return ja


def _carregar(db: Session, padrinho_id: int, ctx: ContextoAcesso, permissao: str) -> Padrinho:
    padrinho = db.scalar(
        select(Padrinho)
        .where(Padrinho.id == padrinho_id, _filtro_padrinhos(ctx, permissao))
        .options(
            joinedload(Padrinho.edicao).joinedload(Edicao.cidade),
            joinedload(Padrinho.criador),
            selectinload(Padrinho.apadrinhamentos).joinedload(Apadrinhamento.crianca),
            selectinload(Padrinho.apadrinhamentos).joinedload(Apadrinhamento.comissario),
            selectinload(Padrinho.apadrinhamentos).selectinload(Apadrinhamento.envios),
            selectinload(Padrinho.apadrinhamentos).joinedload(Apadrinhamento.trocado_de),
            selectinload(Padrinho.cobrancas).joinedload(CobrancaCartao.criador),
            selectinload(Padrinho.cobrancas)
            .selectinload(CobrancaCartao.apadrinhamentos)
            .joinedload(Apadrinhamento.crianca),
        )
    )
    if padrinho is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Padrinho nao encontrado.")
    return padrinho


# ---------------------------------------------------------------- padrinhos

@router.get("/padrinhos", response_model=PaginaPadrinhos)
def listar_padrinhos(
    db: BD,
    ctx: Ver,
    edicao_id: int | None = None,
    busca: str | None = None,
    # Padrinhos em que esta pessoa registrou ao menos um apadrinhamento — o
    # "meus padrinhos" do comissario, e o filtro por comissario da coordenacao.
    registrado_por: int | None = None,
    pagina: int = Query(default=1, ge=1),
    por_pagina: int = Query(default=50, ge=1, le=200),
):
    cobrancas.expirar_vencidas(db)
    condicao = _filtro_padrinhos(ctx, "ver_padrinhos")

    if registrado_por is not None:
        condicao = condicao & Padrinho.id.in_(
            select(Apadrinhamento.padrinho_id).where(
                Apadrinhamento.comissario_id == registrado_por
            )
        )

    if edicao_id is not None:
        condicao = condicao & (Padrinho.edicao_id == edicao_id)
    if busca:
        termo = f"%{busca.strip()}%"
        condicao = condicao & or_(
            Padrinho.nome.ilike(termo),
            Padrinho.whatsapp.ilike(termo),
            Padrinho.email.ilike(termo),
        )

    total = db.scalar(select(func.count()).select_from(Padrinho).where(condicao)) or 0

    itens = db.scalars(
        select(Padrinho)
        .where(condicao)
        .options(
            joinedload(Padrinho.edicao).joinedload(Edicao.cidade),
            joinedload(Padrinho.criador),
            selectinload(Padrinho.apadrinhamentos).joinedload(Apadrinhamento.crianca),
            selectinload(Padrinho.apadrinhamentos).joinedload(Apadrinhamento.comissario),
            selectinload(Padrinho.apadrinhamentos).selectinload(Apadrinhamento.envios),
            selectinload(Padrinho.apadrinhamentos).joinedload(Apadrinhamento.trocado_de),
            selectinload(Padrinho.cobrancas).joinedload(CobrancaCartao.criador),
            selectinload(Padrinho.cobrancas)
            .selectinload(CobrancaCartao.apadrinhamentos)
            .joinedload(Apadrinhamento.crianca),
        )
        .order_by(Padrinho.nome)
        .offset((pagina - 1) * por_pagina)
        .limit(por_pagina)
    ).unique().all()

    return PaginaPadrinhos(
        total=total, pagina=pagina, por_pagina=por_pagina,
        itens=[_saida(p) for p in itens],
    )


# A partir de quanto dois nomes contam como "parecidos". Abaixo disto o
# aviso aparecia para nomes so vagamente semelhantes, e a pessoa aprendia a
# ignora-lo.
PARECIDO = 0.85


def _so_digitos(telefone: str | None) -> str:
    """O telefone para comparar: so os digitos, sem o 55 do pais. "(85)
    99999-0000", "85999990000" e "+55 85 99999-0000" sao o mesmo numero."""
    d = "".join(c for c in (telefone or "") if c.isdigit())
    if len(d) > 11 and d.startswith("55"):
        d = d[2:]
    return d


def _chave_telefone(telefone: str | None) -> str:
    """O numero para comparar dois cadastros. Pela mesma regra do envio
    (whatsapp.telefone_e164): "085 99215400" e "(85) 99215-400" sao o mesmo,
    e de "8599.../8598..." vale o primeiro. Sem o 55, como `_so_digitos`."""
    e164 = whatsapp.telefone_e164(telefone)
    if e164 and e164.startswith("55"):
        return e164[2:]
    return e164 or _so_digitos(telefone)


ROTULO_DO_CAMPO = {"nome": "este nome", "whatsapp": "este WhatsApp", "email": "este email"}


def _repetido(
    db: Session, edicao_id: int, *, nome: str | None, whatsapp: str | None,
    email: str | None, ignorar_id: int | None = None, nome_atual: str | None = None,
) -> tuple[Padrinho, str] | None:
    """O padrinho da edicao que ja e este: o mesmo nome, ou o mesmo WhatsApp
    ou email com um nome parecido.

    Dois cadastros do mesmo doador viram dois pagamentos, dois agradecimentos
    e duas cobrancas. O nome conta igual quando sobra o mesmo depois de tirar
    acento, caixa e "da/de/dos"; nome so parecido continua sendo so aviso,
    porque homonimo existe.

    WhatsApp igual recusa SEMPRE, desde 02/12/2026, com qualquer nome. Antes
    a familia que divide o telefone passava (a filha que apadrinha com o
    numero da mae), mas o convite do evento sai pelo WhatsApp: dois padrinhos
    no mesmo numero viravam duas mensagens no mesmo contato do BotConversa, e
    a segunda trocava o cartao da primeira. Familia agora apadrinha numa ficha
    so. O email igual continua so recusando quando o nome tambem bate.

    `nome` vazio (a edicao que nao muda o nome) compara o contato com o nome
    que ja esta gravado, `nome_atual`.
    """
    candidatos = db.scalars(
        select(Padrinho).where(Padrinho.edicao_id == edicao_id, Padrinho.id != (ignorar_id or 0))
    ).all()
    telefone = _chave_telefone(whatsapp)
    correio = (email or "").strip().lower()
    quem = nome or nome_atual
    for p in candidatos:
        if nome and mesmo_nome(nome, p.nome):
            return p, "nome"
        if len(telefone) >= 10 and _chave_telefone(p.whatsapp) == telefone:
            return p, "whatsapp"
        if not _mesma_pessoa(quem, p.nome):
            continue
        if correio and (p.email or "").strip().lower() == correio:
            return p, "email"
    return None


def _mesma_pessoa(nome: str | None, outro: str) -> bool:
    """Com o mesmo contato, o nome que ainda faz dos dois a mesma pessoa.
    Sem nome para comparar, vale o contato: e o lado seguro.

    O mesmo primeiro nome tambem basta: com o contato igual, "Herlon Mourao"
    e "Herlon Lopes Mourao Filho" sao a mesma pessoa, embora a parecenca do
    nome inteiro de so 0,68. A familia que divide o contato segue passando,
    porque mae e filha nao tem o mesmo primeiro nome."""
    return not nome or parecenca(nome, outro) >= PARECIDO or primeiro_nome_igual(nome, outro)


def _recusar_repetido(achado: tuple[Padrinho, str] | None) -> None:
    if achado is None:
        return
    p, campo = achado
    raise HTTPException(
        status.HTTP_409_CONFLICT,
        f"Ja existe um padrinho com {ROTULO_DO_CAMPO[campo]}: {p.nome}. Apadrinhe pela "
        "ficha dele em vez de cadastrar outro.",
    )


@router.get("/padrinhos/parecidos", response_model=list[PadrinhoParecido])
def padrinhos_parecidos(
    db: BD,
    ctx: Ver,
    edicao_id: int,
    nome: str | None = None,
    whatsapp: str | None = None,
    email: str | None = None,
):
    """Padrinhos da edicao que parecem ser o que se esta cadastrando — no
    maximo tres.

    E o aviso do cadastro: o mesmo doador volta semanas depois, outro
    comissario o cadastra de novo, e ele vira dois padrinhos, com dois
    pagamentos e dois agradecimentos. Antes de salvar, a tela pergunta isto e
    oferece apadrinhar pelo cadastro que ja existe.

    Tres pistas, cada uma pedida pelo seu campo: o nome parecido (acento, nome
    do meio e erro de digitacao, que um LIKE nao pega — por isso em Python), e
    o MESMO WhatsApp ou o mesmo email, que sao iguais ou nao sao. Para o
    contato, mande o nome junto: e ele que diz se o contato igual e o mesmo
    padrinho (trava) ou alguem da familia (so aviso). Sao centenas
    de padrinhos por edicao, entao comparar tudo aqui sai barato.
    """
    if not (nome or whatsapp or email):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, "Informe o nome, o WhatsApp ou o email."
        )
    candidatos = db.scalars(
        select(Padrinho)
        .where(_filtro_padrinhos(ctx, "ver_padrinhos"), Padrinho.edicao_id == edicao_id)
        .options(selectinload(Padrinho.apadrinhamentos))
    ).all()

    def saida(p: Padrinho, motivo: str) -> PadrinhoParecido:
        return PadrinhoParecido(
            id=p.id, nome=p.nome, whatsapp=p.whatsapp,
            criancas=len({a.crianca_id for a in p.apadrinhamentos}), motivo=motivo,
            # Igual de verdade: o cadastro vai ser recusado (ver _repetido).
            # O WhatsApp igual trava sempre, desde 02/12/2026: um numero, um
            # padrinho (ver _repetido).
            igual=(
                mesmo_nome(nome, p.nome) if motivo == "nome"
                else True if motivo == "whatsapp"
                else _mesma_pessoa(nome, p.nome)
            ),
        )

    # Contato igual e prova mais forte que nome parecido: vem primeiro.
    telefone = _chave_telefone(whatsapp)
    if len(telefone) >= 10:
        iguais = [p for p in candidatos if _chave_telefone(p.whatsapp) == telefone]
        if iguais:
            return [saida(p, "whatsapp") for p in iguais[:3]]

    correio = (email or "").strip().lower()
    if "@" in correio:
        iguais = [p for p in candidatos if (p.email or "").strip().lower() == correio]
        if iguais:
            return [saida(p, "email") for p in iguais[:3]]

    if not nome:
        return []
    notas = sorted(
        ((parecenca(nome, p.nome), p) for p in candidatos),
        key=lambda par: par[0],
        reverse=True,
    )
    return [saida(p, "nome") for nota, p in notas[:3] if nota >= PARECIDO]


@router.post("/padrinhos", response_model=PadrinhoOut, status_code=status.HTTP_201_CREATED)
def criar_padrinho(dados: PadrinhoIn, db: BD, ctx: Editar):
    if not ctx.alcanca_edicao(dados.edicao_id, "editar_padrinhos"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Voce nao capta padrinhos nesta edicao.")

    ja = _ja_enviado(db, Padrinho, dados.chave_envio)
    if ja is not None:
        return _saida(_carregar(db, ja.id, ctx, "editar_padrinhos"))

    _recusar_repetido(_repetido(
        db, dados.edicao_id, nome=dados.nome, whatsapp=dados.whatsapp, email=dados.email,
    ))

    padrinho = Padrinho(
        edicao_id=dados.edicao_id,
        nome=nome_proprio(dados.nome),
        whatsapp=dados.whatsapp,
        email=dados.email,
        observacoes=dados.observacoes,
        membro_ser_feliz=dados.membro_ser_feliz,
        interesse_mensal=dados.interesse_mensal,
        chave_envio=dados.chave_envio,
        criado_por=ctx.usuario.id,
    )
    db.add(padrinho)
    ja = _gravar_com_chave(db, Padrinho, dados.chave_envio)
    if ja is not None:
        return _saida(_carregar(db, ja.id, ctx, "editar_padrinhos"))

    registrar(
        db, "padrinho_criado", usuario_id=ctx.usuario.id,
        tabela="padrinhos", registro_id=padrinho.id,
        detalhes={"nome": padrinho.nome, "edicao_id": padrinho.edicao_id},
    )
    db.commit()
    return _saida(_carregar(db, padrinho.id, ctx, "editar_padrinhos"))


# Antes de /padrinhos/{padrinho_id}: senao "pendencias" casava como id.
@router.get("/padrinhos/pendencias", response_model=list[PadrinhoOut])
def padrinhos_com_pendencias(edicao_id: int, db: BD, ctx: Ver):
    """Os padrinhos com crianca desistente para trocar, ou com troca a avisar.

    E a lista do topo da tela de padrinhos, e so de quem resolve: a
    coordenacao (ver `_coordena`). Para os outros volta vazia, sem erro: a
    tela deles simplesmente nao tem a secao.
    """
    if not _coordena(ctx, edicao_id):
        return []
    itens = db.scalars(
        select(Padrinho)
        .where(_filtro_padrinhos(ctx, "ver_padrinhos"), _pendentes(edicao_id))
        .options(
            joinedload(Padrinho.edicao).joinedload(Edicao.cidade),
            joinedload(Padrinho.criador),
            selectinload(Padrinho.apadrinhamentos).joinedload(Apadrinhamento.crianca),
            selectinload(Padrinho.apadrinhamentos).joinedload(Apadrinhamento.comissario),
            selectinload(Padrinho.apadrinhamentos).selectinload(Apadrinhamento.envios),
            selectinload(Padrinho.apadrinhamentos).joinedload(Apadrinhamento.trocado_de),
            selectinload(Padrinho.cobrancas).joinedload(CobrancaCartao.criador),
            selectinload(Padrinho.cobrancas)
            .selectinload(CobrancaCartao.apadrinhamentos)
            .joinedload(Apadrinhamento.crianca),
        )
        .order_by(Padrinho.nome)
    ).unique().all()
    return [_saida(p) for p in itens]


@router.get("/padrinhos/{padrinho_id}", response_model=PadrinhoOut)
def detalhe_padrinho(padrinho_id: int, db: BD, ctx: Ver):
    cobrancas.expirar_vencidas(db)
    return _saida(_carregar(db, padrinho_id, ctx, "ver_padrinhos"))


@router.patch("/padrinhos/{padrinho_id}", response_model=PadrinhoOut)
def editar_padrinho(padrinho_id: int, dados: PadrinhoEditar, db: BD, ctx: Editar):
    padrinho = _carregar(db, padrinho_id, ctx, "editar_padrinhos")

    # O cadastro do padrinho e de quem o trouxe. O comissario de base apadrinha
    # mais criancas para o padrinho do colega (isso e outra rota), mas mudar o
    # nome, o contato ou as respostas dele e mexer no trabalho de outra pessoa.
    # Quem coordena passa por cima, como em tudo o que e do time.
    if ctx.so_proprias_criancas(padrinho.edicao_id) and padrinho.criado_por != ctx.usuario.id:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Este padrinho foi cadastrado por outra pessoa do time. So quem o "
            "cadastrou, ou a coordenacao, muda as informacoes dele.",
        )

    mudancas = dados.model_dump(exclude_unset=True)
    # Trocar o contato para o de outro padrinho tambem junta dois doadores.
    # So o que esta mudando e conferido: um par antigo nao trava a edicao.
    _recusar_repetido(_repetido(
        db, padrinho.edicao_id, ignorar_id=padrinho.id,
        nome=mudancas.get("nome"), whatsapp=mudancas.get("whatsapp"),
        email=mudancas.get("email"), nome_atual=padrinho.nome,
    ))
    antes = valores(padrinho, mudancas)
    for campo, valor in mudancas.items():
        setattr(padrinho, campo, nome_proprio(valor) if campo == "nome" and valor else valor)

    registrar(
        db, "padrinho_editado", usuario_id=ctx.usuario.id,
        tabela="padrinhos", registro_id=padrinho.id,
        detalhes={
            "campos": sorted(mudancas),
            "antes": antes,
            "depois": valores(padrinho, mudancas),
        },
    )
    db.commit()
    return _saida(_carregar(db, padrinho_id, ctx, "editar_padrinhos"))


# ---------------------------------------------------------- apadrinhamentos

def _fora_do_alcance(crianca: Crianca) -> str:
    """Por que esta crianca nao e desta pessoa, em portugues.

    A decisao ja foi tomada pelo filtro do contexto; isto e so o recado. Os
    casos estao separados porque cada um manda procurar outra pessoa: a
    coordenacao, que distribui a lista, ou o colega que ja tem a crianca.
    """
    if crianca.comissario_id is None:
        return (
            "Esta crianca ainda nao tem comissario responsavel. Fale com a "
            "coordenacao para recebe-la na sua lista."
        )
    if crianca.comissario is not None:
        return (
            f"Esta crianca esta na lista de {crianca.comissario.nome}. Cada "
            "comissario so apadrinha as criancas atribuidas a ele."
        )
    return "Esta crianca nao esta na sua lista."


def _festa_fora_do_alcance(crianca: Crianca) -> str:
    """Por que a festa desta crianca nao e desta pessoa."""
    if crianca.comissario_festa is not None:
        return (
            f"A festa de {crianca.codigo} esta com {crianca.comissario_festa.nome}. "
            "Cada comissario so apadrinha a festa que a coordenacao passou para ele."
        )
    return (
        f"A festa de {crianca.codigo} esta com a coordenacao. Fale com ela para "
        "receber a festa desta crianca."
    )


def _crianca_para_apadrinhar(
    db: Session, ctx: ContextoAcesso, crianca_id: int, tipo: str
) -> Crianca:
    """A crianca, se quem pede pode apadrinha-la neste tipo. Senao, o erro que
    diz por que.

    Cesta e festa tem responsaveis diferentes: a cesta e do comissario da
    crianca (comissario_id); a festa, de quem a coordenacao escolheu
    (comissario_festa_id), e enquanto ninguem foi escolhido, da coordenacao.
    """
    crianca = db.scalar(
        select(Crianca)
        .where(Crianca.id == crianca_id)
        .options(
            joinedload(Crianca.edicao),
            joinedload(Crianca.comissario),
            joinedload(Crianca.comissario_festa),
        )
    )
    if crianca is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Crianca nao encontrada.")

    # A crianca precisa estar numa edicao que o usuario alcanca — nao
    # necessariamente a mesma do padrinho, porque entre cidades e permitido.
    if not ctx.alcanca_edicao(crianca.edicao_id, "editar_padrinhos"):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Voce nao registra apadrinhamento nesta edicao."
        )

    # Alcancar a edicao nao basta: o comissario so apadrinha as criancas
    # atribuidas a ele. Sem esta conferencia, a busca por codigo — que e um
    # escape de proposito, para achar crianca de outra instituicao — virava um
    # jeito de apadrinhar a crianca do colega, e o padrinho terminava com
    # criancas que ninguem sabia de quem eram.
    #
    # A conferencia reusa a MESMA condicao SQL que filtra a lista de criancas,
    # e nao uma copia da regra: assim os dois caminhos nao podem divergir. Para
    # a coordenacao ela continua valendo a edicao inteira.
    if tipo == TipoApadrinhamento.FESTA:
        if crianca.edicao.festa_liberada_em is None:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"A campanha da festa ainda nao comecou: {crianca.codigo} so pode "
                "ser apadrinhada na cesta por enquanto. Nada foi gravado.",
            )
        # O comissario so apadrinha a festa que e dele — mesmo sendo o
        # responsavel pela cesta da crianca.
        if (
            ctx.so_proprias_criancas(crianca.edicao_id)
            and crianca.comissario_festa_id != ctx.usuario.id
        ):
            raise HTTPException(status.HTTP_403_FORBIDDEN, _festa_fora_do_alcance(crianca))
    else:
        no_alcance = db.scalar(
            select(Crianca.id).where(
                Crianca.id == crianca.id,
                # A lista da cesta: quem so tem a festa da crianca nao apadrinha
                # a cesta dela.
                ctx.filtro_criancas("editar_padrinhos", com_festa=False),
            )
        )
        if no_alcance is None:
            raise HTTPException(status.HTTP_403_FORBIDDEN, _fora_do_alcance(crianca))

    # Quem desistiu nao vai ao evento: nao ha cesta nem festa para pagar.
    if crianca.desistiu_em is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"{crianca.codigo} desistiu de ir ao evento e nao pode ser apadrinhada.",
        )
    return crianca


@router.post(
    "/padrinhos/{padrinho_id}/apadrinhar",
    response_model=PadrinhoOut,
    status_code=status.HTTP_201_CREATED,
)
def apadrinhar_com_pagamento(
    padrinho_id: int, dados: ApadrinharComPagamento, db: BD, ctx: Editar
):
    """Apadrinha as criancas escolhidas E registra o pagamento delas, de uma vez.

    Nao existe mais apadrinhar sem pagar. A "promessa" segurava a crianca
    para um padrinho que podia nunca pagar, e enquanto isso nenhum outro
    comissario podia oferece-la a ninguem. Agora a crianca so sai da lista de
    disponiveis quando o dinheiro entra — e entra no mesmo ato.

    Tudo ou nada: se UMA crianca da lista nao puder (ja tem padrinho, nao e da
    sua lista, desistiu), nada e gravado, e o erro diz qual.

    O valor do pagamento e a soma dos apadrinhamentos, cada um com o preco da
    edicao da crianca. O comprovante sobe em seguida, por
    POST /pagamentos/{id}/comprovante — o id volta em `ultimo_pagamento_id`.
    """
    # Link vencido libera a crianca: precisa acontecer antes de conferir se ela
    # esta livre.
    cobrancas.expirar_vencidas(db)
    padrinho = _carregar(db, padrinho_id, ctx, "editar_padrinhos")
    # Apadrinhar agora e tambem registrar dinheiro: as duas permissoes.
    if not ctx.alcanca_edicao(padrinho.edicao_id, "registrar_pagamentos_padrinho"):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Apadrinhar registra o pagamento junto, e voce nao registra pagamentos.",
        )

    ja = _ja_enviado(db, Pagamento, dados.chave_envio)
    if ja is not None:
        return _repeticao_do_apadrinhar(db, ctx, padrinho, ja)

    pares = [(c.crianca_id, c.tipo) for c in dados.criancas]
    if len(set(pares)) != len(pares):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, "A mesma crianca e tipo vieram duas vezes."
        )

    criancas = {}
    for cid, tipo in pares:
        criancas[cid] = _crianca_para_apadrinhar(db, ctx, cid, tipo)

    pagamento = Pagamento(
        padrinho_id=padrinho.id,
        valor=Decimal("0"),
        data=dados.data,
        forma=dados.forma,
        observacoes=dados.observacoes,
        registrado_por=ctx.usuario.id,
        chave_envio=dados.chave_envio,
    )
    db.add(pagamento)
    ja = _gravar_com_chave(db, Pagamento, dados.chave_envio)
    if ja is not None:
        return _repeticao_do_apadrinhar(db, ctx, padrinho, ja)

    total = Decimal("0")
    criados = []
    for crianca_id, tipo in pares:
        crianca = criancas[crianca_id]
        # Copiado da edicao da CRIANCA: e a edicao que define quanto custa a
        # cesta e a festa daquele evento.
        valor = (
            crianca.edicao.valor_cesta
            if tipo == TipoApadrinhamento.CESTA
            else crianca.edicao.valor_festa
        )
        total += valor
        apadrinhamento = Apadrinhamento(
            crianca_id=crianca.id,
            padrinho_id=padrinho.id,
            tipo=tipo,
            valor=valor,
            comissario_id=ctx.usuario.id,
            pagamento_id=pagamento.id,
        )
        db.add(apadrinhamento)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"{crianca.codigo} ja tem padrinho de {tipo}. Nada foi gravado.",
            )
        criados.append(apadrinhamento)

    pagamento.valor = total
    for a in criados:
        registrar(
            db, "apadrinhamento_criado", usuario_id=ctx.usuario.id,
            tabela="apadrinhamentos", registro_id=a.id,
            detalhes={
                "crianca_id": a.crianca_id, "padrinho_id": padrinho.id,
                "tipo": a.tipo, "valor": str(a.valor), "pagamento_id": pagamento.id,
            },
        )
    registrar(
        db, "pagamento_registrado", usuario_id=ctx.usuario.id,
        tabela="pagamentos", registro_id=pagamento.id,
        detalhes={
            "padrinho_id": padrinho.id, "valor": str(total),
            "apadrinhamentos": [a.id for a in criados],
        },
    )
    db.commit()
    db.expire_all()
    saida = _saida(_carregar(db, padrinho.id, ctx, "editar_padrinhos"))
    saida.ultimo_pagamento_id = pagamento.id
    return saida


def _repeticao_do_apadrinhar(db: Session, ctx: ContextoAcesso, padrinho: Padrinho, pagamento):
    """A resposta do apadrinhar que ja foi gravado: a mesma da primeira vez."""
    if pagamento.padrinho_id != padrinho.id:
        raise HTTPException(status.HTTP_409_CONFLICT, "Este envio ja foi usado para outro padrinho.")
    saida = _saida(_carregar(db, padrinho.id, ctx, "editar_padrinhos"))
    saida.ultimo_pagamento_id = pagamento.id
    return saida


def _apadrinhamento_do_agradecimento(db: Session, apadrinhamento_id: int, ctx: ContextoAcesso):
    """Busca o apadrinhamento conferindo os dois alcances que o agradecimento exige."""
    apadrinhamento = db.scalar(
        select(Apadrinhamento)
        .join(Padrinho, Apadrinhamento.padrinho_id == Padrinho.id)
        .where(
            Apadrinhamento.id == apadrinhamento_id,
            _filtro_padrinhos(ctx, "ver_padrinhos"),
        )
        .options(
            joinedload(Apadrinhamento.crianca).joinedload(Crianca.instituicao),
            joinedload(Apadrinhamento.crianca).joinedload(Crianca.dia_evento),
            joinedload(Apadrinhamento.padrinho)
            .joinedload(Padrinho.edicao)
            .joinedload(Edicao.cidade),
        )
    )
    if apadrinhamento is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Apadrinhamento nao encontrado.")

    # Baixar e mandar o agradecimento e de quem captou: o comissario de base
    # nao fala com o padrinho em nome do colega. A coordenacao passa.
    if not _e_meu(ctx, db, apadrinhamento):
        raise HTTPException(status.HTTP_403_FORBIDDEN, DO_COLEGA)

    # O agradecimento leva nome, codigo e instituicao da crianca — mais do que a tela
    # de padrinhos mostra de proposito. Por isso exige tambem ver_criancas, e
    # na edicao DA CRIANCA: quem so cuida de padrinhos nao le a ficha dela por
    # este caminho.
    if not ctx.alcanca_edicao(apadrinhamento.crianca.edicao_id, "ver_criancas"):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Voce precisa alcancar as criancas desta edicao para gerar o agradecimento.",
        )

    # O agradecimento e para quem doou. Enquanto o apadrinhamento e so promessa
    # nao ha doacao para agradecer, e mandar o agradecimento antes do dinheiro e
    # cobrar ao contrario. Barra aqui — no lugar por onde passam tanto o baixar
    # quanto o enviar — e nao em cada rota.
    if not confirmado(apadrinhamento):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Este apadrinhamento ainda e uma promessa: nao ha pagamento "
            "registrado. O agradecimento so sai depois que a "
            "coordenacao registrar o pagamento.",
        )
    return apadrinhamento


def _montar_agradecimento(apadrinhamento) -> tuple[bytes, str]:
    """PNG do agradecimento e o nome do arquivo. Montado na hora, nada fica guardado.

    "Agradecimento", e nunca "cartao": cartao e so o de cesta e o de festa, o
    papel que a crianca escreve (routers/cartoes.py). O agradecimento e a arte
    que o sistema monta.
    """
    crianca = apadrinhamento.crianca
    edicao = apadrinhamento.padrinho.edicao
    png = agradecimento.gerar(
        crianca_nome=crianca.nome,
        crianca_codigo=crianca.codigo,
        instituicao=crianca.instituicao.nome,
        dia_evento=crianca.dia_evento.data if crianca.dia_evento else None,
        cidade=edicao.cidade.nome,
        ano=edicao.ano,
    )
    return png, agradecimento.nome_do_arquivo(
        crianca.codigo, crianca.nome, apadrinhamento.padrinho.nome
    )


@router.get("/apadrinhamentos/{apadrinhamento_id}/agradecimento")
def baixar_agradecimento(apadrinhamento_id: int, db: BD, ctx: Ver):
    """PNG de agradecimento desta crianca, para baixar e mandar a mao."""
    apadrinhamento = _apadrinhamento_do_agradecimento(db, apadrinhamento_id, ctx)
    png, nome = _montar_agradecimento(apadrinhamento)
    return Response(
        content=png,
        media_type="image/png",
        headers={"Content-Disposition": f'attachment; filename="{nome}"'},
    )


@router.get("/padrinhos/{padrinho_id}/agradecimentos")
def agradecimentos_do_padrinho(padrinho_id: int, db: BD, ctx: Ver):
    """Todos os agradecimentos de um padrinho, num ZIP so.

    A tela so usa este caminho com MAIS DE DEZ criancas: ate dez ela baixa os
    arquivos soltos, um por um, que e o que se anexa direto na conversa. Com
    quinze, quinze downloads soltos viram bagunca na pasta, e o ZIP junta. As regras sao as do
    agradecimento avulso: so o que ja foi pago, e so as criancas que quem pede alcanca —
    o padrinho de outra cidade pode ter criancas de la, e essas ficam de fora.

    Um agradecimento por CRIANCA, e nao por apadrinhamento: quem deu cesta e
    festa para a mesma crianca tem dois apadrinhamentos e um agradecimento so — a arte nao
    muda com o tipo, e o ZIP sairia com o mesmo arquivo duas vezes.
    """
    padrinho = db.scalar(
        select(Padrinho).where(Padrinho.id == padrinho_id, _filtro_padrinhos(ctx, "ver_padrinhos"))
    )
    if padrinho is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Padrinho nao encontrado.")

    apadrinhamentos = db.scalars(
        select(Apadrinhamento)
        .join(Crianca, Crianca.id == Apadrinhamento.crianca_id)
        .where(
            Apadrinhamento.padrinho_id == padrinho.id,
            Apadrinhamento.pagamento_id.is_not(None),
            # Quem desistiu nao vai: nao ha agradecimento a mandar por ela.
            Crianca.desistiu_em.is_(None),
        )
        .options(
            joinedload(Apadrinhamento.crianca).joinedload(Crianca.instituicao),
            joinedload(Apadrinhamento.crianca).joinedload(Crianca.dia_evento),
            joinedload(Apadrinhamento.padrinho)
            .joinedload(Padrinho.edicao)
            .joinedload(Edicao.cidade),
        )
        .order_by(Crianca.codigo)
    ).all()

    # So os que quem pede alcanca, e — para o comissario de base — so os que
    # ele registrou: o padrinho pode ter criancas de outros comissarios.
    por_crianca = {}
    for a in apadrinhamentos:
        if ctx.alcanca_edicao(a.crianca.edicao_id, "ver_criancas") and _e_meu(ctx, db, a):
            por_crianca.setdefault(a.crianca_id, a)

    if not por_crianca:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Este padrinho ainda nao tem apadrinhamento pago. Os agradecimentos "
            "so saem depois que o pagamento for registrado.",
        )

    buffer = io.BytesIO()
    # PNG ja e comprimido: o ZIP so junta os arquivos, sem gastar tempo
    # tentando espremer o que nao encolhe.
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as zip_:
        for a in por_crianca.values():
            png, nome = _montar_agradecimento(a)
            zip_.writestr(nome, png)

    nome_zip = f"AGRADECIMENTOS_{limpar_texto(padrinho.nome) or padrinho.id}.zip"
    return Response(
        content=buffer.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{nome_zip}"'},
    )


@router.post(
    "/apadrinhamentos/{apadrinhamento_id}/agradecimento/enviar",
    response_model=EnvioCartaoOut,
)
def enviar_agradecimento(apadrinhamento_id: int, db: BD, ctx: Editar):
    """Manda o agradecimento ao WhatsApp do padrinho pela Cloud API da Meta.

    Exige editar_padrinhos, e nao so ver: isto gasta dinheiro (a Meta cobra
    por conversa) e chega no telefone de um doador. Nao e uma leitura.

    A tentativa fica gravada mesmo quando falha — sem isso ninguem descobre
    que o numero de um padrinho esta errado.
    """
    apadrinhamento = _apadrinhamento_do_agradecimento(db, apadrinhamento_id, ctx)
    padrinho = apadrinhamento.padrinho
    telefone = whatsapp.telefone_e164(padrinho.whatsapp)

    if not telefone:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "Este padrinho nao tem um WhatsApp valido cadastrado.",
        )

    if not whatsapp.configurado():
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "O envio pelo WhatsApp nao esta configurado neste servidor. "
            "Use o botao de baixar o agradecimento.",
        )

    png, nome_arquivo = _montar_agradecimento(apadrinhamento)

    envio = EnvioCartao(
        apadrinhamento_id=apadrinhamento.id,
        telefone=telefone,
        status="falhou",
        enviado_por=ctx.usuario.id,
    )

    try:
        enviado = whatsapp.enviar_cartao(
            telefone=telefone,
            png=png,
            nome_arquivo=nome_arquivo,
            padrinho_nome=padrinho.nome.split(" ")[0],
            crianca_nome=apadrinhamento.crianca.primeiro_nome,
        )
    except whatsapp.ErroWhatsapp as erro:
        envio.erro = f"{erro.mensagem} {erro.detalhe}".strip()
        db.add(envio)
        registrar(
            db, "cartao_envio_falhou", usuario_id=ctx.usuario.id,
            tabela="apadrinhamentos", registro_id=apadrinhamento.id,
            detalhes={"erro": erro.mensagem, "codigo": erro.codigo},
        )
        db.commit()
        # 502: quem falhou foi a Meta, nao o pedido de quem clicou.
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, envio.erro)

    envio.status = "enviado"
    envio.mensagem_id = enviado.mensagem_id
    db.add(envio)
    registrar(
        db, "cartao_enviado", usuario_id=ctx.usuario.id,
        tabela="apadrinhamentos", registro_id=apadrinhamento.id,
        detalhes={"telefone": telefone, "mensagem_id": enviado.mensagem_id},
    )
    db.commit()
    db.refresh(envio)

    return EnvioCartaoOut(
        apadrinhamento_id=apadrinhamento.id,
        status=envio.status,
        telefone=telefone,
        mensagem_id=envio.mensagem_id,
        enviado_em=envio.criado_em,
    )


# ---------------------------------------------------------------- desistencia

SO_COORDENACAO_TROCA = (
    "So a coordenacao (geral ou dos comissarios) passa o apadrinhamento de uma "
    "crianca desistente para outra."
)


def _coordena(ctx: ContextoAcesso, edicao_id: int) -> bool:
    """Quem edita padrinhos na edicao sem ficar preso as proprias criancas.

    A coordenacao geral, a coordenacao dos comissarios (liberada em
    24/11/2026, depois de a troca ser testada pela coordenacao) e a
    administracao geral. O comissario de base fica de fora: a troca mexe no
    apadrinhamento captado por qualquer um do time.
    """
    if ctx.admin_geral:
        return True
    return ctx.alcanca_edicao(edicao_id, "editar_padrinhos") and not ctx.so_proprias_criancas(
        edicao_id
    )


def _pendentes(edicao_id: int | None):
    """Condicao SQL dos padrinhos com pendencia de desistencia (ver `_pendencia`)."""
    desistente_pago = (
        select(Apadrinhamento.padrinho_id)
        .join(Crianca, Crianca.id == Apadrinhamento.crianca_id)
        .where(Crianca.desistiu_em.is_not(None), Apadrinhamento.pagamento_id.is_not(None))
    )
    sem_aviso = select(Apadrinhamento.padrinho_id).where(
        Apadrinhamento.trocado_em.is_not(None), Apadrinhamento.troca_avisada_em.is_(None)
    )
    condicao = or_(Padrinho.id.in_(desistente_pago), Padrinho.id.in_(sem_aviso))
    if edicao_id is not None:
        condicao = condicao & (Padrinho.edicao_id == edicao_id)
    return condicao


@router.post("/apadrinhamentos/{apadrinhamento_id}/trocar-crianca", response_model=PadrinhoOut)
def trocar_crianca(apadrinhamento_id: int, dados: TrocarCriancaIn, db: BD, ctx: Editar):
    """Passa o apadrinhamento de uma crianca desistente para outra.

    E o mesmo apadrinhamento, e nao um novo: o pagamento, o valor, o tipo e o
    comissario que captou continuam os mesmos. Ninguem paga de novo e o caixa
    nao muda. A desistente fica sem padrinho; se ela voltar, volta livre.

    A troca deixa a pendencia "avisar": o padrinho precisa saber que a crianca
    dele mudou, e receber o agradecimento da nova.
    """
    apadrinhamento = db.get(Apadrinhamento, apadrinhamento_id)
    if apadrinhamento is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Apadrinhamento nao encontrado.")
    padrinho = _carregar(db, apadrinhamento.padrinho_id, ctx, "editar_padrinhos")
    antiga = apadrinhamento.crianca

    if not _coordena(ctx, antiga.edicao_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, SO_COORDENACAO_TROCA)
    if antiga.desistiu_em is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"{antiga.codigo} nao desistiu: so o apadrinhamento de uma crianca "
            "desistente passa para outra.",
        )
    if apadrinhamento.pagamento_id is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Este apadrinhamento ainda nao tem pagamento. Sem dinheiro preso, "
            "basta desfaze-lo e apadrinhar a outra crianca.",
        )
    if dados.crianca_id == antiga.id:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Escolha outra crianca.")

    nova = _crianca_para_apadrinhar(db, ctx, dados.crianca_id, apadrinhamento.tipo)

    apadrinhamento.crianca_id = nova.id
    apadrinhamento.trocado_de_id = antiga.id
    apadrinhamento.trocado_em = datetime.now(UTC)
    apadrinhamento.troca_avisada_em = None
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"{nova.codigo} ja tem padrinho de {apadrinhamento.tipo}. Nada foi trocado.",
        )

    registrar(
        db, "apadrinhamento_trocado", usuario_id=ctx.usuario.id,
        tabela="apadrinhamentos", registro_id=apadrinhamento.id,
        detalhes={
            "padrinho_id": padrinho.id, "tipo": apadrinhamento.tipo,
            "de": {"crianca_id": antiga.id, "codigo": antiga.codigo},
            "para": {"crianca_id": nova.id, "codigo": nova.codigo},
            "pagamento_id": apadrinhamento.pagamento_id,
        },
    )
    db.commit()
    db.expire_all()
    return _saida(_carregar(db, padrinho.id, ctx, "editar_padrinhos"))


@router.post("/apadrinhamentos/{apadrinhamento_id}/troca-avisada", response_model=PadrinhoOut)
def troca_avisada(apadrinhamento_id: int, db: BD, ctx: Editar):
    """Marca que o padrinho foi avisado da troca de crianca.

    A tela chama ao abrir a conversa do WhatsApp com a mensagem pronta: o
    envio e feito a mao, do telefone de quem coordena, e o sistema nao tem como
    saber se a mensagem saiu. Abrir a conversa e o que se registra.
    """
    apadrinhamento = db.get(Apadrinhamento, apadrinhamento_id)
    if apadrinhamento is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Apadrinhamento nao encontrado.")
    padrinho = _carregar(db, apadrinhamento.padrinho_id, ctx, "editar_padrinhos")
    if not _coordena(ctx, apadrinhamento.crianca.edicao_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, SO_COORDENACAO_TROCA)
    if apadrinhamento.trocado_em is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Este apadrinhamento nao passou por troca de crianca."
        )
    if apadrinhamento.troca_avisada_em is None:
        apadrinhamento.troca_avisada_em = datetime.now(UTC)
        registrar(
            db, "troca_avisada", usuario_id=ctx.usuario.id,
            tabela="apadrinhamentos", registro_id=apadrinhamento.id,
            detalhes={"padrinho_id": padrinho.id},
        )
        db.commit()
        db.expire_all()
    return _saida(_carregar(db, padrinho.id, ctx, "editar_padrinhos"))


@router.patch("/apadrinhamentos/{apadrinhamento_id}", response_model=PadrinhoOut)
def editar_apadrinhamento(
    apadrinhamento_id: int, dados: ApadrinhamentoEditar, db: BD, ctx: Editar
):
    apadrinhamento = db.get(Apadrinhamento, apadrinhamento_id)
    if apadrinhamento is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Apadrinhamento nao encontrado.")

    padrinho = _carregar(db, apadrinhamento.padrinho_id, ctx, "editar_padrinhos")

    if not _e_meu(ctx, db, apadrinhamento):
        raise HTTPException(status.HTTP_403_FORBIDDEN, DO_COLEGA)

    mudancas = dados.model_dump(exclude_unset=True)
    antes = valores(apadrinhamento, mudancas)
    for campo, valor in mudancas.items():
        setattr(apadrinhamento, campo, valor)

    registrar(
        db, "apadrinhamento_editado", usuario_id=ctx.usuario.id,
        tabela="apadrinhamentos", registro_id=apadrinhamento.id,
        detalhes={
            "campos": sorted(mudancas),
            "antes": antes,
            "depois": valores(apadrinhamento, mudancas),
        },
    )
    db.commit()
    return _saida(_carregar(db, padrinho.id, ctx, "editar_padrinhos"))


@router.delete("/apadrinhamentos/{apadrinhamento_id}", status_code=status.HTTP_204_NO_CONTENT)
def apagar_apadrinhamento(apadrinhamento_id: int, db: BD, ctx: Editar):
    apadrinhamento = db.get(Apadrinhamento, apadrinhamento_id)
    if apadrinhamento is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Apadrinhamento nao encontrado.")

    _carregar(db, apadrinhamento.padrinho_id, ctx, "editar_padrinhos")

    if not _e_meu(ctx, db, apadrinhamento):
        raise HTTPException(status.HTTP_403_FORBIDDEN, DO_COLEGA)

    # Crianca desistente com pagamento nao se desfaz: o dinheiro ficaria sem
    # destino. O caminho e vincular uma nova crianca (trocar-crianca).
    crianca = db.get(Crianca, apadrinhamento.crianca_id)
    if apadrinhamento.pagamento_id is not None and crianca.desistiu_em is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"{crianca.codigo} desistiu e este apadrinhamento ja foi pago: em vez de "
            "desfazer, vincule uma nova crianca, com o mesmo pagamento.",
        )

    # Apadrinhamento pago so a coordenacao desfaz. Quem capta corrige o que
    # acabou de digitar; desfazer o que ja virou dinheiro e outra coisa.
    if apadrinhamento.pagamento_id is not None and not ctx.pode("excluir_padrinhos"):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Este apadrinhamento ja tem pagamento registrado. Peca a coordenacao "
            "para desfazer.",
        )

    # O PAGAMENTO fica. O dinheiro entrou de verdade — o que foi engano e a
    # crianca a que ele foi ligado. Apagar o pagamento junto sumiria com uma
    # entrada real do caixa; aqui ele so deixa de quitar este apadrinhamento, e
    # a diferenca aparece sozinha na ficha, entre o combinado e o pago.
    pagamento_solto = apadrinhamento.pagamento_id

    registrar(
        db, "apadrinhamento_apagado", usuario_id=ctx.usuario.id,
        tabela="apadrinhamentos", registro_id=apadrinhamento.id,
        detalhes={
            "crianca_id": apadrinhamento.crianca_id,
            "tipo": apadrinhamento.tipo,
            # Fica no log porque e o rastro de que sobrou dinheiro sem destino:
            # quem for conferir o caixa depois precisa achar este momento.
            "pagamento_que_ficou_sem_destino": pagamento_solto,
        },
    )
    db.delete(apadrinhamento)
    db.commit()


@router.get("/padrinhos/{padrinho_id}/dependencias", response_model=DependenciasOut)
def dependencias_do_padrinho(padrinho_id: int, db: BD, ctx: Excluir):
    """O que cai junto com este padrinho. E a conta que a janela mostra antes."""
    padrinho = _carregar(db, padrinho_id, ctx, "excluir_padrinhos")
    itens = exclusao.contar(db, exclusao.alcance_do_padrinho(padrinho_id))
    return DependenciasOut(
        id=padrinho.id,
        nome=padrinho.nome,
        total=sum(i.quantidade for i in itens),
        itens=itens,
    )


@router.delete("/padrinhos/{padrinho_id}", status_code=status.HTTP_204_NO_CONTENT)
def apagar_padrinho(padrinho_id: int, db: BD, ctx: Excluir):
    """Apaga o cadastro do padrinho, com os apadrinhamentos e os pagamentos dele.

    As criancas NAO caem: elas continuam cadastradas e voltam a poder ser
    apadrinhadas — e esse o ponto de apagar um padrinho criado por engano.
    """
    padrinho = _carregar(db, padrinho_id, ctx, "excluir_padrinhos")

    registrar(
        db, "padrinho_apagado", usuario_id=ctx.usuario.id,
        tabela="padrinhos", registro_id=padrinho.id,
        detalhes={"nome": padrinho.nome, "edicao_id": padrinho.edicao_id},
    )
    orfaos = exclusao.apagar_padrinho(db, padrinho_id)
    db.commit()
    # Depois do commit: arquivo apagado nao volta, entao so sai do disco o que
    # ja saiu da base de verdade.
    exclusao.remover_arquivos(orfaos)


# ---------------------------------------------------------------- pagamentos

def _saida_pagamento(pagamento: Pagamento) -> PagamentoOut:
    return PagamentoOut(
        id=pagamento.id,
        padrinho_id=pagamento.padrinho_id,
        padrinho=pagamento.padrinho.nome,
        valor=pagamento.valor,
        data=pagamento.data,
        forma=pagamento.forma,
        observacoes=pagamento.observacoes,
        conferido=pagamento.conferido,
        comprovante_arquivo=pagamento.comprovante_arquivo,
        comprovante_drive_link=pagamento.comprovante_drive_link,
        mercadopago_id=pagamento.mercadopago_id,
        apadrinhamentos=[a.id for a in pagamento.apadrinhamentos],
    )


def _ligar_apadrinhamentos(
    db: Session, pagamento: Pagamento, ids: list[int], padrinho: Padrinho,
    ctx: ContextoAcesso,
) -> None:
    """Deixa o pagamento quitando exatamente os apadrinhamentos pedidos."""
    desejados = set(ids)
    do_padrinho = {a.id for a in padrinho.apadrinhamentos}

    fora = desejados - do_padrinho
    if fora:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "Ha apadrinhamentos que nao sao deste padrinho.",
        )

    # Quitar o apadrinhamento do colega E mexer nele: era promessa e vira
    # apadrinhamento confirmado, e o numero muda no nome de quem registrou.
    # O comissario de base so quita os proprios. Quando o padrinho paga tudo
    # de uma vez, quem fecha a conta e quem coordena a captacao.
    do_colega = [
        a for a in padrinho.apadrinhamentos
        if a.id in desejados and not _e_meu(ctx, db, a)
    ]
    if do_colega:
        raise HTTPException(status.HTTP_403_FORBIDDEN, DO_COLEGA)

    ja_quitados = db.scalars(
        select(Apadrinhamento).where(
            Apadrinhamento.id.in_(desejados),
            Apadrinhamento.pagamento_id.is_not(None),
            Apadrinhamento.pagamento_id != pagamento.id,
        )
    ).all()
    if ja_quitados:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Ha apadrinhamentos ja quitados por outro pagamento.",
        )

    for a in padrinho.apadrinhamentos:
        if a.id in desejados:
            a.pagamento_id = pagamento.id
        elif a.pagamento_id == pagamento.id:
            a.pagamento_id = None


@router.get("/pagamentos", response_model=PaginaPagamentos)
def listar_pagamentos(
    db: BD,
    ctx: Pagar,
    padrinho_id: int | None = None,
    conferido: bool | None = None,
    comprovante: bool | None = None,
    pagina: int = Query(default=1, ge=1),
    por_pagina: int = Query(default=50, ge=1, le=200),
):
    condicao = Pagamento.padrinho_id.in_(
        select(Padrinho.id).where(_filtro_padrinhos(ctx, "registrar_pagamentos_padrinho"))
    )
    if padrinho_id is not None:
        condicao = condicao & (Pagamento.padrinho_id == padrinho_id)
    if conferido is not None:
        condicao = condicao & (Pagamento.conferido.is_(conferido))
    # Quem cobra comprovante precisa achar os que ainda nao tem. O filtro olha
    # o arquivo no disco, e nao a copia no Drive: o disco e o original, e o
    # Drive pode estar desligado sem que falte comprovante nenhum.
    # O pago pelo link do Mercado Pago nao tem arquivo, e nao falta nada nele:
    # o numero da transacao e o comprovante.
    if comprovante is not None:
        tem = or_(
            Pagamento.comprovante_arquivo.is_not(None),
            Pagamento.mercadopago_id.is_not(None),
        )
        condicao = condicao & (tem if comprovante else ~tem)

    total = db.scalar(select(func.count()).select_from(Pagamento).where(condicao)) or 0

    itens = db.scalars(
        select(Pagamento)
        .where(condicao)
        .options(joinedload(Pagamento.padrinho), selectinload(Pagamento.apadrinhamentos))
        .order_by(Pagamento.data.desc(), Pagamento.id.desc())
        .offset((pagina - 1) * por_pagina)
        .limit(por_pagina)
    ).unique().all()

    # O comissario ve os pagamentos do colega no mesmo padrinho — e assim que
    # entende por que aquela crianca ja esta paga —, mas sem o comprovante:
    # `meu` diz a tela que esconda baixar e trocar, e o link do Drive (que
    # abriria o arquivo direto) nao sai.
    nomes = dict(db.execute(
        select(Usuario.id, Usuario.nome).where(
            Usuario.id.in_({p.registrado_por for p in itens if p.registrado_por})
        )
    ).all())
    saidas = []
    for p in itens:
        saida = _saida_pagamento(p)
        saida.registrado_por = nomes.get(p.registrado_por)
        saida.meu = _pagamento_e_meu(ctx, p, p.padrinho)
        if not saida.meu:
            saida.comprovante_drive_link = None
        saidas.append(saida)

    return PaginaPagamentos(total=total, pagina=pagina, por_pagina=por_pagina, itens=saidas)


@router.post("/pagamentos", response_model=PagamentoOut, status_code=status.HTTP_201_CREATED)
def criar_pagamento(dados: PagamentoIn, db: BD, ctx: Pagar):
    padrinho = _carregar(db, dados.padrinho_id, ctx, "registrar_pagamentos_padrinho")

    ja = _ja_enviado(db, Pagamento, dados.chave_envio)
    if ja is None:
        pagamento = Pagamento(
            padrinho_id=padrinho.id,
            valor=dados.valor,
            data=dados.data,
            forma=dados.forma,
            observacoes=dados.observacoes,
            registrado_por=ctx.usuario.id,
            chave_envio=dados.chave_envio,
        )
        db.add(pagamento)
        ja = _gravar_com_chave(db, Pagamento, dados.chave_envio)
    if ja is not None:
        if ja.padrinho_id != padrinho.id:
            raise HTTPException(
                status.HTTP_409_CONFLICT, "Este envio ja foi usado para outro padrinho."
            )
        return _saida_pagamento(ja)

    _ligar_apadrinhamentos(db, pagamento, dados.apadrinhamentos, padrinho, ctx)

    registrar(
        db, "pagamento_registrado", usuario_id=ctx.usuario.id,
        tabela="pagamentos", registro_id=pagamento.id,
        detalhes={
            "padrinho_id": padrinho.id, "valor": str(dados.valor),
            "apadrinhamentos": dados.apadrinhamentos,
        },
    )
    db.commit()
    db.refresh(pagamento)
    return _saida_pagamento(pagamento)


@router.patch("/pagamentos/{pagamento_id}", response_model=PagamentoOut)
def editar_pagamento(pagamento_id: int, dados: PagamentoEditar, db: BD, ctx: Pagar):
    pagamento = db.get(Pagamento, pagamento_id)
    if pagamento is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pagamento nao encontrado.")

    padrinho = _carregar(db, pagamento.padrinho_id, ctx, "registrar_pagamentos_padrinho")
    if not _pagamento_e_meu(ctx, pagamento, padrinho):
        raise HTTPException(status.HTTP_403_FORBIDDEN, PAGAMENTO_DO_COLEGA)

    mudancas = dados.model_dump(exclude_unset=True)
    apadrinhamentos = mudancas.pop("apadrinhamentos", None)

    # Conferir e o ato de auditoria: diz que alguem olhou o comprovante e bateu
    # com o dinheiro. Quem registrou o pagamento nao pode se auto-conferir, ou a
    # conferencia nao verifica nada.
    if "conferido" in mudancas and not ctx.pode("registrar_pagamentos"):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Conferir um pagamento e da coordenacao. Voce pode registrar o "
            "pagamento e subir o comprovante; a conferencia e feita por quem "
            "cuida do financeiro da edicao.",
        )

    antes = valores(pagamento, mudancas)
    for campo, valor in mudancas.items():
        setattr(pagamento, campo, valor)

    if apadrinhamentos is not None:
        _ligar_apadrinhamentos(db, pagamento, apadrinhamentos, padrinho, ctx)

    registrar(
        db, "pagamento_editado", usuario_id=ctx.usuario.id,
        tabela="pagamentos", registro_id=pagamento.id,
        detalhes={
            "campos": sorted(dados.model_dump(exclude_unset=True)),
            "antes": antes,
            "depois": valores(pagamento, mudancas),
        },
    )
    db.commit()
    db.refresh(pagamento)
    return _saida_pagamento(pagamento)


@router.delete("/pagamentos/{pagamento_id}", status_code=status.HTTP_204_NO_CONTENT)
def apagar_pagamento(pagamento_id: int, db: BD, ctx: Auditar):
    pagamento = db.get(Pagamento, pagamento_id)
    if pagamento is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pagamento nao encontrado.")

    _carregar(db, pagamento.padrinho_id, ctx, "registrar_pagamentos")

    # Os apadrinhamentos que ele quitava saem JUNTO. Desde que apadrinhar e
    # pagar viraram um ato so, nao ha mais promessa: soltar o apadrinhamento
    # do pagamento deixava a crianca presa a um padrinho que nao pagou, e a
    # ficha dele continuava mostrando a crianca como se nada tivesse
    # acontecido. Desfeito o pagamento, a crianca volta a ficar disponivel.
    desfeitos = [
        {"id": a.id, "crianca_id": a.crianca_id, "tipo": a.tipo}
        for a in pagamento.apadrinhamentos
    ]
    for a in list(pagamento.apadrinhamentos):
        db.delete(a)

    # O comprovante sai do disco junto, depois do commit: sem a linha, ninguem
    # mais alcanca o arquivo, e ele ficaria ocupando lugar para sempre.
    arquivo = pagamento.comprovante_arquivo

    registrar(
        db, "pagamento_apagado", usuario_id=ctx.usuario.id,
        tabela="pagamentos", registro_id=pagamento.id,
        detalhes={"valor": str(pagamento.valor), "apadrinhamentos_desfeitos": desfeitos},
    )
    db.delete(pagamento)
    db.commit()
    comprovantes.apagar_arquivo(arquivo)


# ------------------------------------------------------------- comprovantes
#
# O trabalho de guardar, trocar, espelhar no Drive e entregar o arquivo vive em
# servicos/comprovantes.py, compartilhado com os recebimentos do financeiro: as
# duas origens guardam os mesmos tres campos e merecem o mesmo cuidado. Aqui
# fica so o que e do pagamento — quem pode, e qual edicao nomeia o arquivo.


@router.post("/pagamentos/{pagamento_id}/comprovante", response_model=PagamentoOut)
def subir_comprovante(
    pagamento_id: int,
    db: BD,
    ctx: Pagar,
    arquivo: UploadFile = File(...),
):
    """Guarda o comprovante deste pagamento.

    Fica separado do POST /pagamentos de proposito: o pagamento e o vinculo
    com os apadrinhamentos sao a parte que nao pode falhar, e misturar o
    upload nela faria um arquivo grande demais derrubar a quitacao junto.
    Sem comprovante o pagamento existe; o comprovante entra depois, e pode ser
    trocado quantas vezes for preciso.
    """
    pagamento = db.get(Pagamento, pagamento_id)
    if pagamento is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pagamento nao encontrado.")

    padrinho = _carregar(db, pagamento.padrinho_id, ctx, "registrar_pagamentos_padrinho")
    if not _pagamento_e_meu(ctx, pagamento, padrinho):
        raise HTTPException(status.HTTP_403_FORBIDDEN, PAGAMENTO_DO_COLEGA)

    anterior = comprovantes.guardar(
        db, pagamento, arquivo,
        cidade=padrinho.edicao.cidade.nome,
        ano=padrinho.edicao.ano,
        titular=padrinho.nome,
        data=pagamento.data,
        tabela="pagamentos",
        usuario_id=ctx.usuario.id,
    )

    db.commit()
    comprovantes.apagar_arquivo(anterior)
    db.refresh(pagamento)
    return _saida_pagamento(pagamento)


@router.get("/pagamentos/{pagamento_id}/comprovante")
def baixar_comprovante(pagamento_id: int, db: BD, ctx: Pagar):
    """Devolve o comprovante. Unica porta para o arquivo, sempre autenticada."""
    pagamento = db.get(Pagamento, pagamento_id)
    if pagamento is None:
        raise comprovantes.NAO_ENCONTRADO

    padrinho = _carregar(db, pagamento.padrinho_id, ctx, "registrar_pagamentos_padrinho")
    if not _pagamento_e_meu(ctx, pagamento, padrinho):
        raise HTTPException(status.HTTP_403_FORBIDDEN, PAGAMENTO_DO_COLEGA)
    return comprovantes.entregar(pagamento)
