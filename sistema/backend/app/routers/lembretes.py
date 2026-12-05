"""O lembrete do evento: a mensagem que cada padrinho recebe na semana do
evento, convidando-o a ir, com os cartoes que as criancas dele escreveram.

Hoje isso e feito a mao, padrinho por padrinho, cacando o cartao de cada
crianca. Aqui o sistema monta a lista sozinho, porque ja sabe o caminho
inteiro: padrinho -> apadrinhamento -> crianca -> cartao do mesmo tipo.

**Um lembrete por padrinho POR DIA do evento.** A crianca vai a um dia so, e o
convite e para aquele dia. Quem apadrinhou criancas de dois dias recebe duas
mensagens, cada uma dizendo de que dia fala e levando so os cartoes das
criancas daquele dia — ver docs/LEMBRETE_DO_EVENTO.md, onde esta o texto.

**Cartao sinalizado nao sai.** A coordenacao da monitoria confere os cartoes
e sinaliza os que nao podem ir (routers/cartoes.py, "nao enviar"); o padrinho
de um cartao sinalizado fica "nao enviar" e sai do envio daquele dia. E so
sai quem tem TODOS os cartoes conferidos: antes disso, "a conferir".

**So sai quando esta tudo pronto.** Um padrinho com tres criancas no sabado e
dois cartoes subidos fica "em progresso": mandar o lembrete com dois cartoes e
depois o terceiro sozinho seria pior que esperar.

Quem entra no lembrete:

  - so apadrinhamento CONFIRMADO, pela mesma regra do agradecimento
    (servicos/apadrinhamento.py): promessa nao recebe cartao;
  - so crianca que nao desistiu: o convite e para ve-la no evento, e o cartao
    dela nao entra num lembrete de um dia em que ela nao vai estar.

O disparo sai pelo BotConversa, do numero do apadrinhamento online
(servicos/botconversa.py): o modelo "Convite - Padrinhos" e, quando o padrinho
toca em "Abrir meu cartao!", a imagem com os cartoes (servicos/convite.py),
servida por um link publico assinado daqui mesmo.
"""

from collections import defaultdict
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.config import config
from app.database import get_db
from app.models import Apadrinhamento, Cartao, Crianca, DiaEvento, Edicao, EnvioLembrete, Padrinho
from app.models.tipos import TipoApadrinhamento
from app.schemas.lembretes import (
    CartaoDoLembrete,
    DiaLembretes,
    FalhaEnvio,
    LembretePadrinho,
    PedidoEnvio,
    PedidoTeste,
    ResultadoEnvio,
)
from app.seguranca.contexto import ContextoAcesso
from app.seguranca.dependencias import exige_permissao
from app.servicos import arquivos, botconversa, convite, log, manychat, whatsapp
from app.servicos.apadrinhamento import CONFIRMADO

router = APIRouter(prefix="/lembretes", tags=["lembretes"])

BD = Annotated[Session, Depends(get_db)]
Enviar = Annotated[ContextoAcesso, Depends(exige_permissao("enviar_cartoes"))]

# Os canais do convite. O id do contato do ManyChat e gravado com prefixo
# ("mc:123"): e assim que a tela sabe por onde cada convite saiu, sem coluna nova.
CANAIS = {"botconversa": botconversa, "manychat": manychat}
PREFIXO_MANYCHAT = "mc:"


def _canais_ligados() -> list[str]:
    return [nome for nome, modulo in CANAIS.items() if modulo.configurado()]


def _canal(nome: str):
    modulo = CANAIS[nome]
    if not modulo.configurado():
        rotulo = "ManyChat" if nome == "manychat" else "BotConversa"
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            f"O envio pelo {rotulo} nao esta configurado no servidor.",
        )
    return modulo


def _disparar(nome: str, c: botconversa.Convite, db: Session | None = None) -> str:
    """Manda pelo canal e devolve o contato_id como fica gravado.

    No ManyChat, um envio anterior para o mesmo numero (inclusive teste) ja
    sabe o id do contato: a API nao acha contato pelo numero do WhatsApp.
    """
    if nome != "manychat":
        return CANAIS[nome].enviar(c)
    conhecido = None
    if db is not None:
        conhecido = db.scalar(
            select(EnvioLembrete.contato_id)
            .where(
                EnvioLembrete.telefone == c.telefone,
                EnvioLembrete.contato_id.like(f"{PREFIXO_MANYCHAT}%"),
            )
            .order_by(EnvioLembrete.id.desc())
            .limit(1)
        )
    contato_id = (
        manychat.enviar(c, conhecido[len(PREFIXO_MANYCHAT):])
        if conhecido
        else manychat.enviar(c)
    )
    return f"{PREFIXO_MANYCHAT}{contato_id}"

def _situacao(
    faltam: int, whatsapp_valido: bool, sinalizado: bool = False, a_conferir: int = 0,
    numero_repetido: bool = False,
) -> str:
    # Sinalizado vence tudo: mesmo com os outros cartoes prontos, este padrinho
    # nao recebe o convite (pedido da Luana em 02/12/2026).
    if sinalizado:
        return "nao_enviar"
    # Dois padrinhos no mesmo numero sao UM contato no BotConversa: o segundo
    # convite trocava o cartao do primeiro (02/12/2026, Grupo Ignis e Ejc Pio
    # X). Nao sai nenhum dos dois ate sobrar um cadastro so no numero.
    if numero_repetido:
        return "numero_repetido"
    if faltam:
        return "em_progresso"
    # So sai o que a coordenacao da monitoria ja conferiu (02/12/2026).
    if a_conferir:
        return "a_conferir"
    return "pronto" if whatsapp_valido else "sem_whatsapp"


def _exige_coordenacao(ctx: ContextoAcesso, edicao_id: int) -> None:
    """So a administracao geral, desde 30/11/2026 (pedido da Luana).

    Antes era a coordenacao geral do evento. Com o disparo ligado, um clique
    manda o convite a centenas de padrinhos pelo numero do apadrinhamento
    online, e ela quis o botao so na mao dela.
    """
    if not ctx.admin_geral:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "O envio do convite aos padrinhos e so da administracao geral.",
        )


def _apadrinhamentos(db: Session, edicao_id: int, padrinho_id: int | None = None):
    consulta = (
        select(Apadrinhamento)
        .join(Crianca, Crianca.id == Apadrinhamento.crianca_id)
        .where(Crianca.edicao_id == edicao_id, Crianca.desistiu_em.is_(None), CONFIRMADO)
        .options(
            joinedload(Apadrinhamento.crianca).joinedload(Crianca.instituicao),
            joinedload(Apadrinhamento.padrinho),
        )
        .order_by(Crianca.codigo)
    )
    if padrinho_id is not None:
        consulta = consulta.where(Apadrinhamento.padrinho_id == padrinho_id)
    return db.scalars(consulta).all()


def _cartoes(db: Session, edicao_id: int) -> dict[tuple[int, str], Cartao]:
    """Os cartoes da edicao inteira numa consulta so, em vez de um por crianca."""
    return {
        (c.crianca_id, c.tipo): c
        for c in db.scalars(
            select(Cartao).where(
                Cartao.crianca_id.in_(select(Crianca.id).where(Crianca.edicao_id == edicao_id))
            )
        ).all()
    }


def _envios(db: Session, edicao_id: int) -> tuple[dict, dict, dict]:
    """(enviado_em, ultimo_erro, canal) por (padrinho, dia), sem os testes."""
    enviados: dict[tuple[int, int], object] = {}
    canais: dict[tuple[int, int], str] = {}
    erros: dict[tuple[int, int], str] = {}
    for e in db.scalars(
        select(EnvioLembrete)
        .join(DiaEvento, DiaEvento.id == EnvioLembrete.dia_evento_id)
        .where(DiaEvento.edicao_id == edicao_id, EnvioLembrete.teste.is_(False))
        .order_by(EnvioLembrete.id)
    ).all():
        chave = (e.padrinho_id, e.dia_evento_id)
        if e.status == "enviado":
            if chave not in enviados:
                enviados[chave] = e.criado_em
                manychat_ = (e.contato_id or "").startswith(PREFIXO_MANYCHAT)
                canais[chave] = "manychat" if manychat_ else "botconversa"
        else:
            erros[chave] = e.erro or "Falhou."
    return enviados, erros, canais


def _montar(db: Session, edicao_id: int, padrinho_id: int | None = None) -> list[DiaLembretes]:
    apadrinhamentos = _apadrinhamentos(db, edicao_id, padrinho_id)
    cartoes = _cartoes(db, edicao_id)
    enviados, erros, canais_envio = _envios(db, edicao_id)

    # dia -> padrinho -> [apadrinhamentos]
    grupos: dict[int | None, dict[int, list[Apadrinhamento]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for a in apadrinhamentos:
        grupos[a.crianca.dia_evento_id][a.padrinho_id].append(a)

    dias_do_padrinho: dict[int, int] = defaultdict(int)
    for por_padrinho in grupos.values():
        for pid in por_padrinho:
            dias_do_padrinho[pid] += 1

    dias = db.scalars(
        select(DiaEvento).where(DiaEvento.edicao_id == edicao_id).order_by(DiaEvento.data)
    ).all()

    # Numero -> padrinhos da edicao INTEIRA com ele (nao so os que tem
    # convite): o cadastro so prometido tambem divide o contato.
    por_numero: dict[str, list[Padrinho]] = defaultdict(list)
    for p in db.scalars(select(Padrinho).where(Padrinho.edicao_id == edicao_id)).all():
        numero = whatsapp.telefone_e164(p.whatsapp)
        if numero:
            por_numero[numero].append(p)

    def lembretes(dia_id, por_padrinho: dict[int, list[Apadrinhamento]]) -> list[LembretePadrinho]:
        saida = []
        for pid, lista in por_padrinho.items():
            padrinho = lista[0].padrinho
            itens = []
            for a in lista:
                cartao = cartoes.get((a.crianca_id, a.tipo))
                itens.append(
                    CartaoDoLembrete(
                        apadrinhamento_id=a.id,
                        crianca_id=a.crianca_id,
                        crianca_codigo=a.crianca.codigo,
                        crianca_nome=a.crianca.nome,
                        instituicao_id=a.crianca.instituicao_id,
                        instituicao=a.crianca.instituicao.nome,
                        tipo=a.tipo,
                        cartao_id=cartao.id if cartao else None,
                        conferido=bool(cartao and cartao.conferido_em),
                        nao_enviar=bool(cartao and cartao.nao_enviar_em),
                        nao_enviar_motivo=cartao.nao_enviar_motivo if cartao else None,
                    )
                )
            faltam = sum(1 for c in itens if c.cartao_id is None)
            numero = whatsapp.telefone_e164(padrinho.whatsapp)
            valido = numero is not None
            mesmo_numero = sorted(
                o.nome for o in por_numero.get(numero, []) if o.id != pid
            ) if numero else []
            enviado_em = enviados.get((pid, dia_id))
            saida.append(
                LembretePadrinho(
                    padrinho_id=pid,
                    padrinho_nome=padrinho.nome,
                    whatsapp=padrinho.whatsapp,
                    whatsapp_valido=valido,
                    cartoes=itens,
                    faltam=faltam,
                    situacao=_situacao(
                        faltam,
                        valido,
                        any(c.nao_enviar for c in itens),
                        sum(1 for c in itens if c.cartao_id and not c.conferido),
                        bool(mesmo_numero),
                    ),
                    mesmo_numero=mesmo_numero,
                    outros_dias=dias_do_padrinho[pid] - 1,
                    enviado_em=enviado_em,
                    enviado_por=canais_envio.get((pid, dia_id)),
                    erro_envio=None if enviado_em else erros.get((pid, dia_id)),
                )
            )
        return sorted(saida, key=lambda p: p.padrinho_nome.lower())

    canais = _canais_ligados()
    ligado = bool(canais)
    # Todo dia da edicao aparece, mesmo sem lembrete nenhum: uma aba que some
    # quando esta vazia faria a pessoa achar que o dia nao existe.
    resposta = [
        DiaLembretes(
            dia_id=d.id,
            data=d.data,
            descricao=d.descricao,
            padrinhos=lembretes(d.id, grupos.get(d.id, {})),
            disparo_ligado=ligado,
            canais=canais,
            envio_em_lote=ligado and config.em_producao,
        )
        for d in dias
    ]
    if None in grupos:
        resposta.append(DiaLembretes(padrinhos=lembretes(None, grupos[None])))
    return resposta


@router.get("", response_model=list[DiaLembretes])
def listar(edicao_id: int, db: BD, ctx: Enviar):
    """Os lembretes da edicao, agrupados por dia do evento."""
    _exige_coordenacao(ctx, edicao_id)
    return _montar(db, edicao_id)


# ---------------------------------------------------------------- o disparo

DIAS_DA_SEMANA = ("Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo")
MESES = (
    "janeiro", "fevereiro", "março", "abril", "maio", "junho",
    "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
)


def dia_por_extenso(data: date) -> str:
    """"Sábado, 5 de dezembro": o formato que a Luana escolheu para o nl_dia.

    Montado a mao, e nao pelo locale do servidor, que pode nem ter o
    portugues instalado.
    """
    return f"{DIAS_DA_SEMANA[data.weekday()]}, {data.day} de {MESES[data.month - 1]}"


def _link_do_cartao(padrinho_id: int, dia_id: int) -> str:
    base = (config.url_publica or "https://acesso.natallumen.com").rstrip("/")
    nome = convite.nome_do_arquivo(padrinho_id, dia_id)
    return f"{base}{config.root_path}/lembretes/convite/{nome}"


def _do_dia(db: Session, edicao_id: int, dia_id: int, padrinho_id: int) -> tuple[DiaEvento, LembretePadrinho]:
    dia = db.get(DiaEvento, dia_id)
    if dia is None or dia.edicao_id != edicao_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Dia do evento nao encontrado.")
    for d in _montar(db, edicao_id, padrinho_id):
        if d.dia_id == dia_id:
            for p in d.padrinhos:
                if p.padrinho_id == padrinho_id:
                    return dia, p
    raise HTTPException(
        status.HTTP_404_NOT_FOUND, "Este padrinho nao tem crianca apadrinhada neste dia."
    )


def _convite(padrinho_nome: str, dia: DiaEvento, padrinho_id: int, telefone: str) -> botconversa.Convite:
    nome = padrinho_nome.strip()
    return botconversa.Convite(
        telefone=telefone,
        nome_completo=nome,
        primeiro_nome=nome.split(" ")[0] if nome else "",
        dia=dia_por_extenso(dia.data),
        link_cartao=_link_do_cartao(padrinho_id, dia.id),
    )


def _registrar(db: Session, ctx: ContextoAcesso, padrinho_id: int, dia_id: int, telefone: str,
               *, teste: bool, contato_id: str | None = None, erro: str | None = None) -> None:
    db.add(
        EnvioLembrete(
            padrinho_id=padrinho_id,
            dia_evento_id=dia_id,
            telefone=telefone,
            status="falhou" if erro else "enviado",
            erro=erro,
            contato_id=contato_id,
            teste=teste,
            enviado_por=ctx.usuario.id,
        )
    )


@router.post("/enviar", response_model=ResultadoEnvio)
def enviar(pedido: PedidoEnvio, db: BD, ctx: Enviar):
    """Manda o convite aos padrinhos do pedido, num dia.

    So sai para quem esta PRONTO e ainda nao recebeu: a lista e refeita aqui,
    e nao lida da tela, porque entre carregar e clicar um cartao pode ter sido
    trocado. Clicar duas vezes nao manda duas vezes.

    Cada padrinho e gravado na hora (commit um a um): se a conexao cair no
    meio, quem ja recebeu continua marcado.
    """
    _exige_coordenacao(ctx, pedido.edicao_id)
    _canal(pedido.canal)
    if not config.em_producao:
        # A base daqui e uma copia da producao, com os telefones de verdade.
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Fora da producao o envio aos padrinhos fica desligado. Use o teste para o seu numero.",
        )
    dia = db.get(DiaEvento, pedido.dia_id)
    if dia is None or dia.edicao_id != pedido.edicao_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Dia do evento nao encontrado.")
    if len(pedido.padrinho_ids) > 25:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "No maximo 25 por pedido.")

    do_dia = next((d for d in _montar(db, pedido.edicao_id) if d.dia_id == dia.id), None)
    por_id = {p.padrinho_id: p for p in (do_dia.padrinhos if do_dia else [])}

    resultado = ResultadoEnvio(enviados=[], falhas=[], pulados=[])
    for pid in dict.fromkeys(pedido.padrinho_ids):
        p = por_id.get(pid)
        if p is None or p.situacao != "pronto" or p.enviado_em:
            resultado.pulados.append(pid)
            continue
        telefone = whatsapp.telefone_e164(p.whatsapp)
        try:
            contato_id = _disparar(pedido.canal, _convite(p.padrinho_nome, dia, pid, telefone), db)
        except botconversa.ErroBotConversa as e:
            _registrar(db, ctx, pid, dia.id, telefone, teste=False, erro=e.mensagem)
            db.commit()
            resultado.falhas.append(
                FalhaEnvio(padrinho_id=pid, padrinho_nome=p.padrinho_nome, erro=e.mensagem)
            )
            continue
        _registrar(db, ctx, pid, dia.id, telefone, teste=False, contato_id=contato_id)
        db.commit()
        resultado.enviados.append(pid)

    if resultado.enviados:
        log.registrar(
            db, "lembrete_enviado", usuario_id=ctx.usuario.id, tabela="dias_evento",
            registro_id=dia.id, detalhes={"padrinhos": resultado.enviados, "canal": pedido.canal},
        )
        db.commit()
    return resultado


@router.post("/teste")
def testar(pedido: PedidoTeste, db: BD, ctx: Enviar):
    """Manda o convite deste padrinho para o numero de quem testa.

    Vai o nome, o dia e os cartoes do padrinho, exatamente como ele receberia,
    mas para outro numero: e o jeito de ver a mensagem de verdade sem inventar
    apadrinhamento na producao. Nao marca o padrinho como enviado.
    """
    _exige_coordenacao(ctx, pedido.edicao_id)
    _canal(pedido.canal)
    telefone = whatsapp.telefone_e164(pedido.telefone)
    if telefone is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Esse numero nao parece um WhatsApp.")
    dia, p = _do_dia(db, pedido.edicao_id, pedido.dia_id, pedido.padrinho_id)
    if p.faltam == len(p.cartoes):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, "Nenhum cartao deste padrinho subiu ainda."
        )
    try:
        contato_id = _disparar(pedido.canal, _convite(p.padrinho_nome, dia, p.padrinho_id, telefone), db)
    except botconversa.ErroBotConversa as e:
        _registrar(db, ctx, p.padrinho_id, dia.id, telefone, teste=True, erro=e.mensagem)
        db.commit()
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, e.mensagem)
    _registrar(db, ctx, p.padrinho_id, dia.id, telefone, teste=True, contato_id=contato_id)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------ a imagem


def _imagem(db: Session, padrinho_id: int, dia_id: int) -> bytes:
    """Os cartoes deste padrinho neste dia, montados numa imagem so."""
    padrinho = db.get(Padrinho, padrinho_id)
    dia = db.get(DiaEvento, dia_id)
    if padrinho is None or dia is None or padrinho.edicao_id != dia.edicao_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    cartoes = _cartoes(db, dia.edicao_id)
    caminhos = []
    for a in _apadrinhamentos(db, dia.edicao_id, padrinho_id):
        if a.crianca.dia_evento_id != dia_id:
            continue
        cartao = cartoes.get((a.crianca_id, a.tipo))
        # O sinalizado nunca aparece, nem para quem ja recebeu o convite antes
        # da conferencia: a imagem e montada na hora do toque no botao.
        if cartao is None or cartao.nao_enviar_em is not None:
            continue
        try:
            caminhos.append(str(arquivos.dentro_da_pasta(cartao.arquivo)))
        except ValueError:
            continue
    try:
        return convite.montar(caminhos)
    except ValueError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nenhum cartao para mostrar.")


@router.get("/previa")
def previa(edicao_id: int, dia_id: int, padrinho_id: int, db: BD, ctx: Enviar):
    """A imagem que o padrinho vai receber, para a coordenacao conferir."""
    _exige_coordenacao(ctx, edicao_id)
    return Response(
        _imagem(db, padrinho_id, dia_id),
        media_type="image/jpeg",
        headers={"Cache-Control": "private, no-store"},
    )


@router.get("/convite/{nome}")
def convite_publicado(nome: str, db: BD):
    """A imagem do convite, SEM sessao: e o BotConversa quem baixa.

    So abre com a assinatura certa no nome (servicos/convite.py). E montada na
    hora, com os cartoes subidos neste momento.
    """
    lido = convite.ler_nome(nome)
    if lido is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    return Response(
        _imagem(db, *lido),
        media_type="image/jpeg",
        # E imagem de crianca: nada de cache compartilhado no caminho.
        headers={"Cache-Control": "private, no-store"},
    )


@router.get("/criancas-esperando")
def criancas_esperando(db: BD, tipo: Literal["cesta", "festa"] = "festa"):
    """Quantas criancas das edicoes ativas ainda esperam um padrinho de festa.

    Era de cesta ate 04/12/2026, quando a cesta bateu 100% e o recado passou a
    pedir festa. O padrao e festa porque o link no fluxo nao muda; ?tipo=cesta
    ainda devolve a conta antiga.

    SEM sessao: quem le e o fluxo do BotConversa, depois de mandar o cartao ao
    padrinho, para o recado "ainda temos N criancas esperando". So devolve o
    numero (o mesmo que o sorrisometro ja mostra em publico), nada de crianca.
    Mesma conta da mensagem do lote: cesta livre = sem apadrinhamento pago,
    prometido ou reservado, entre as criancas que nao desistiram.
    """
    from app.routers.lotes import _ocupados  # evita import circular na carga

    # Soma as edicoes ativas: pode haver mais de uma no ano (a de adolescentes
    # nasceu vazia, e escolher so uma devolvia zero).
    ids = db.scalars(
        select(Crianca.id)
        .join(Edicao, Edicao.id == Crianca.edicao_id)
        .where(Edicao.ativa.is_(True), Crianca.desistiu_em.is_(None))
    ).all()
    ocupados = _ocupados(db, ids) if ids else set()
    total = sum(1 for i in ids if (i, TipoApadrinhamento(tipo)) not in ocupados)
    return {
        "total": total,
        "texto": f"{total} {'crianca' if total == 1 else 'criancas'}".replace("crianca", "criança"),
    }
