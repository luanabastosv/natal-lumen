"""Credenciamento do evento e fotos: os dois QR Codes, o check-in e a planilha.

Cada edicao tem DOIS QR Codes, com o mesmo codigo ("nl26") e um so para os
dois dias:

- o da ENTRADA (`/acesso/c/<codigo>`), impresso e colado no evento: a pessoa
  faz o credenciamento (nome, nascimento, WhatsApp, se e membro ativo da Obra
  Lumen e o aceite da LGPD) e mostra na entrada a tela do check-in, amarela
  para voluntario e azul para visitante;
- o das FOTOS (`/acesso/f/<codigo>`): nao pergunta nada. Agradece a presenca,
  diz quantos apadrinhamentos faltam e oferece "ajudar mais" e "ver as fotos".

Sao duas partes:

- PUBLICA (`/visitantes/publico/...`): sem sessao, e a pagina que o celular de
  qualquer pessoa abre. Diz so o que a pagina precisa e grava o check-in.
- PAINEL: a coordenacao geral do evento ve o credenciamento, baixa os QR
  Codes e cola o link da galeria. Como a lista de cuidados especiais, e pelo
  perfil, e nao por permissao: e contato de gente de fora, e a lista inteira
  junta e mais do que as equipes precisam.
"""

import io
import re
import secrets
import unicodedata
from datetime import UTC, date, datetime
from typing import Annotated
from urllib.parse import quote
from zoneinfo import ZoneInfo

import qrcode
import qrcode.image.svg
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import config
from app.database import get_db
from app.models import Apadrinhamento, Crianca, DiaEvento, Edicao, Visitante, VisitanteDia
from app.models.tipos import TipoApadrinhamento
from app.seguranca.dependencias import Contexto
from app.servicos.apadrinhamento import CONFIRMADO
from app.servicos.log import registrar
from app.servicos.nomes import nome_proprio

router = APIRouter(prefix="/visitantes", tags=["visitantes"])

BD = Annotated[Session, Depends(get_db)]

FUSO = ZoneInfo("America/Fortaleza")

ALFABETO_CODIGO = "abcdefghjkmnpqrstuvwxyz23456789"


# ------------------------------------------------------------------ esquemas
class EdicaoPublica(BaseModel):
    edicao: str
    # "aberto" so nos dias do evento DESTA edicao. Fora deles a pagina mostra
    # um aviso, sem o formulario: "antes" (com a data em que abre) ou
    # "encerrado".
    situacao: str
    abre_em: str | None  # "20/12", quando situacao = "antes"


class Credenciamento(BaseModel):
    nome: str = Field(min_length=2, max_length=160)
    nascimento: date
    whatsapp: str
    # "Voce e membro ativo da Obra Lumen?" Sim = voluntario, Nao = visitante.
    membro: bool
    # O aceite da LGPD. Sem ele, nao grava nada.
    consentimento: bool

    @field_validator("nome")
    @classmethod
    def _nome(cls, v: str) -> str:
        # Cada um digita de um jeito ("MARIA DA SILVA", "joao souza"); a lista
        # e o ingresso mostram todos na mesma grafia do resto do sistema.
        v = nome_proprio(v)
        if len(v) < 2:
            raise ValueError("Escreva o seu nome.")
        return v

    @field_validator("nascimento")
    @classmethod
    def _nascimento(cls, v: date) -> date:
        hoje = datetime.now(FUSO).date()
        if v > hoje or v.year < hoje.year - 120:
            raise ValueError("Confira a data de nascimento.")
        return v

    @field_validator("whatsapp")
    @classmethod
    def _whatsapp(cls, v: str) -> str:
        digitos = re.sub(r"\D", "", v)
        if len(digitos) not in (10, 11):
            raise ValueError("O WhatsApp precisa do DDD: 10 ou 11 digitos.")
        return digitos

    @field_validator("consentimento")
    @classmethod
    def _consentimento(cls, v: bool) -> bool:
        if not v:
            raise ValueError("Sem o aceite dos dados nao da para fazer o check-in.")
        return v


class CheckinFeito(BaseModel):
    """A tela que a pessoa mostra na entrada."""

    nome: str
    voluntario: bool
    edicao: str
    checkin_em: str  # "30/11 às 18:42", no fuso do evento


class PaginaFotos(BaseModel):
    """O que a pagina do QR das fotos precisa.

    `faltam` 0 ou `whatsapp_ajuda` nulo: ela nao mostra o "ajudar mais".
    `link_fotos` nulo: a galeria ainda nao esta pronta.
    """

    edicao: str
    link_fotos: str | None
    faltam: int
    whatsapp_ajuda: str | None


class FotosLiberadas(BaseModel):
    link_fotos: str | None


MENSAGEM_AJUDA = (
    "Oi! Vim pelo QR Code das fotos do Natal Lumen e quero ajudar a "
    "apadrinhar uma criança."
)


class DiaCheckin(BaseModel):
    data: str  # "2026-12-05"
    checkin_em: str  # "05/12 18:42"


class DiaDaLista(BaseModel):
    """Um dia que a tela separa: os dias do evento da edicao, e mais qualquer
    outro dia em que alguem fez o check-in (um teste antes do evento)."""

    data: str
    descricao: str | None


class VisitanteOut(BaseModel):
    id: int
    nome: str
    celular: str
    nascimento: str | None  # "dd/mm/aaaa"
    idade: int | None  # anos completos hoje
    # Nulo so nas linhas antigas, de antes do credenciamento.
    voluntario: bool | None
    checkin_em: str
    # Os dias em que a pessoa fez o check-in, em ordem.
    dias: list[DiaCheckin]


class Visitantes(BaseModel):
    edicao: str
    codigo_fotos: str
    # Mesma regra da pagina publica: aberto so nos dias do evento da edicao.
    situacao: str
    dias_evento: list[str]  # "05/12", os dias em que o credenciamento abre
    endereco_credenciamento: str
    endereco_fotos: str
    link_fotos: str | None
    hoje: str
    dias: list[DiaDaLista]
    visitantes: list[VisitanteOut]


class LinkFotos(BaseModel):
    link_fotos: str | None = Field(default=None, max_length=500)

    @field_validator("link_fotos")
    @classmethod
    def _link(cls, v: str | None) -> str | None:
        v = (v or "").strip()
        if not v:
            return None
        if not re.match(r"^https://[^\s]+$", v):
            raise ValueError("O link precisa comecar com https://")
        return v


# ------------------------------------------------------------------ apoio
# O QR da entrada abre /c/ (credenciamento); o das fotos, /f/. O /f/ e o
# endereco antigo, de quando o QR das fotos tambem pedia o cadastro.
CAMINHO_QR = {"credenciamento": "c", "fotos": "f"}


def _endereco_qr(codigo: str, qual: str = "fotos") -> str:
    base = (config.url_publica or "https://acesso.natallumen.com").rstrip("/")
    return f"{base}/acesso/{CAMINHO_QR[qual]}/{codigo}"


def _idade(nascimento: date | None) -> int | None:
    """Anos completos hoje, no fuso do evento."""
    if nascimento is None:
        return None
    hoje = datetime.now(FUSO).date()
    return hoje.year - nascimento.year - ((hoje.month, hoje.day) < (nascimento.month, nascimento.day))


def _quando(momento: datetime | None) -> str:
    return momento.astimezone(FUSO).strftime("%d/%m %H:%M") if momento else ""


def _celular_formatado(d: str) -> str:
    if len(d) == 11:
        return f"({d[:2]}) {d[2:7]}-{d[7:]}"
    return f"({d[:2]}) {d[2:6]}-{d[6:]}"


def _garantir_codigo(db: Session, edicao: Edicao) -> str:
    """O codigo do QR Code da edicao, criado na primeira vez que e pedido.

    "nl27-k4x9q2": Natal Lumen, o ano e um pedaco sorteado. O sorteio e porque
    a pagina e publica: o codigo antigo ("nl26") se adivinhava pelo ano, e
    abria o credenciamento a quem nunca viu o QR. Os codigos ja criados nao
    mudam — depois de criado, o codigo pode estar impresso numa pulseira.
    """
    if edicao.codigo_fotos:
        return edicao.codigo_fotos
    base = f"nl{edicao.ano % 100:02d}"
    while True:
        # Sem 0/o, 1/l/i: o codigo pode ser digitado de um papel.
        codigo = f"{base}-" + "".join(secrets.choice(ALFABETO_CODIGO) for _ in range(6))
        if not db.scalar(select(Edicao.id).where(Edicao.codigo_fotos == codigo)):
            break
    edicao.codigo_fotos = codigo
    return codigo


def _edicao_por_codigo(db: Session, codigo: str) -> Edicao:
    edicao = db.scalar(select(Edicao).where(Edicao.codigo_fotos == codigo.strip().lower()))
    if edicao is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "QR Code nao encontrado.")
    return edicao


def _edicao_do_painel(db: Session, ctx, edicao_id: int) -> Edicao:
    if not ctx.e_coordenacao_geral(edicao_id):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "O credenciamento do evento e da coordenacao geral.",
        )
    edicao = db.get(Edicao, edicao_id)
    if edicao is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Edicao nao encontrada.")
    return edicao


def _dias_evento(db: Session, edicao_id: int) -> list[date]:
    return sorted(
        db.scalars(select(DiaEvento.data).where(DiaEvento.edicao_id == edicao_id)).all()
    )


def _situacao(db: Session, edicao: Edicao) -> tuple[str, date | None]:
    """O credenciamento de cada edicao abre sozinho nos dias do evento DELA
    (no fuso do evento) e fecha fora deles. Cada edicao tem o seu QR Code: o
    de uma nao abre a outra, e abrir uma nao reabre a que ja acabou.

    Devolve ("aberto" | "antes" | "encerrado", o proximo dia quando "antes").
    Edicao sem dias cadastrados fica em "antes", sem data: nao abre.
    `checkin_sempre_aberto` (so fora da producao) abre para testar.
    """
    if config.checkin_liberado:
        return "aberto", None
    hoje = datetime.now(FUSO).date()
    dias = _dias_evento(db, edicao.id)
    if hoje in dias:
        return "aberto", None
    proximos = [d for d in dias if d > hoje]
    if proximos or not dias:
        return "antes", (proximos[0] if proximos else None)
    return "encerrado", None


def _faltam_apadrinhar(db: Session, edicao: Edicao) -> int:
    """O "faltam" do painel para a edicao inteira: as cestas que faltam,
    mais as festas que faltam quando a festa ja esta aberta.

    Conta vagas, nao criancas (a crianca sem os dois soma 2). Mesma regra do
    painel: sem as desistentes, e so o apadrinhamento pago conta.
    """
    ativas = select(Crianca.id).where(
        Crianca.edicao_id == edicao.id, Crianca.desistiu_em.is_(None)
    )
    criancas = db.scalar(select(func.count()).select_from(ativas.subquery())) or 0
    feitos = dict(
        db.execute(
            select(Apadrinhamento.tipo, func.count())
            .where(Apadrinhamento.crianca_id.in_(ativas), CONFIRMADO)
            .group_by(Apadrinhamento.tipo)
        ).all()
    )
    faltam = criancas - feitos.get(TipoApadrinhamento.CESTA.value, 0)
    if edicao.festa_liberada_em is not None:
        faltam += criancas - feitos.get(TipoApadrinhamento.FESTA.value, 0)
    return max(faltam, 0)


def _tipo(voluntario: bool | None) -> str:
    if voluntario is None:
        return ""
    return "Voluntário" if voluntario else "Visitante"


def _whatsapp_ajuda() -> str | None:
    numero = re.sub(r"\D", "", config.whatsapp_coordenacao)
    if not numero:
        return None
    return f"https://wa.me/{numero}?text={quote(MENSAGEM_AJUDA)}"


def _dias_por_visitante(db: Session, edicao_id: int) -> dict[int, list[VisitanteDia]]:
    linhas = db.scalars(
        select(VisitanteDia)
        .join(Visitante, Visitante.id == VisitanteDia.visitante_id)
        .where(Visitante.edicao_id == edicao_id)
        .order_by(VisitanteDia.data)
    ).all()
    por: dict[int, list[VisitanteDia]] = {}
    for d in linhas:
        por.setdefault(d.visitante_id, []).append(d)
    return por


def _dias_da_lista(db: Session, edicao_id: int, por_visitante) -> list[DiaDaLista]:
    """Os dias do evento da edicao, mais os dias de check-in fora deles."""
    nomes = {
        d.data: d.descricao
        for d in db.scalars(select(DiaEvento).where(DiaEvento.edicao_id == edicao_id))
    }
    datas = set(nomes) | {d.data for dias in por_visitante.values() for d in dias}
    return [DiaDaLista(data=d.isoformat(), descricao=nomes.get(d)) for d in sorted(datas)]


# ------------------------------------------------------------------ publico
@router.get("/publico/{codigo}", response_model=EdicaoPublica)
def edicao_publica(codigo: str, db: BD):
    """Confere o QR Code antes de a pessoa preencher. Sem sessao.

    Nao diz quantas pessoas ja fizeram o check-in, nem o link das fotos.
    """
    edicao = _edicao_por_codigo(db, codigo)
    situacao, abre_em = _situacao(db, edicao)
    return EdicaoPublica(
        edicao=edicao.nome,
        situacao=situacao,
        abre_em=abre_em.strftime("%d/%m") if abre_em else None,
    )


@router.post("/publico/{codigo}", response_model=CheckinFeito)
def credenciar(codigo: str, dados: Credenciamento, db: BD):
    """O check-in pelo QR Code da entrada. Sem sessao.

    O mesmo WhatsApp na mesma edicao nao duplica: e a mesma pessoa voltando
    no outro dia, ou corrigindo um dado. O dia de hoje (no fuso do evento)
    entra em `visitante_dias`: voltar no domingo soma o domingo, sem apagar o
    sabado; ler de novo no mesmo dia nao soma nada.

    Corrigir nome e "membro" so vale com a MESMA data de nascimento ja
    gravada. A pagina e publica e o codigo esta impresso no QR: sem esta
    conferencia, qualquer um que soubesse o WhatsApp de alguem trocava o nome
    e o nascimento da pessoa (achado da auditoria de 07/12/2026). Com data
    diferente, a presenca do dia ainda conta, mas os dados gravados ficam como
    estavam, e o caso vai para o log.
    """
    edicao = _edicao_por_codigo(db, codigo)
    situacao, _ = _situacao(db, edicao)
    if situacao == "encerrado":
        raise HTTPException(status.HTTP_410_GONE, "O credenciamento deste evento foi encerrado.")
    if situacao != "aberto":
        raise HTTPException(status.HTTP_409_CONFLICT, "O credenciamento abre no dia do evento.")
    agora = datetime.now(UTC)
    campos = {
        "nome": dados.nome,
        "nascimento": dados.nascimento,
        "voluntario": dados.membro,
        "consentimento_em": agora,
        "checkin_em": agora,
    }
    visitante_id = db.scalar(
        insert(Visitante)
        .values(edicao_id=edicao.id, celular=dados.whatsapp, **campos)
        .on_conflict_do_nothing(constraint="uq_visitantes_edicao_celular")
        .returning(Visitante.id)
    )
    if visitante_id is None:
        # Ja existe: e a volta, ou uma correcao — ou alguem com o numero dos
        # outros. A data de nascimento e o que separa os casos.
        visitante = db.scalar(
            select(Visitante)
            .where(Visitante.edicao_id == edicao.id, Visitante.celular == dados.whatsapp)
            .with_for_update()
        )
        visitante_id = visitante.id
        # Linha sem nascimento (de antes do campo) nao tem com o que comparar:
        # a pessoa completa o cadastro.
        if visitante.nascimento in (None, dados.nascimento):
            for campo, valor in campos.items():
                setattr(visitante, campo, valor)
        else:
            visitante.checkin_em = agora
            registrar(
                db, "credenciamento_divergente", tabela="visitantes",
                registro_id=visitante.id, detalhes={"edicao_id": edicao.id},
            )
    db.execute(
        insert(VisitanteDia)
        .values(visitante_id=visitante_id, data=agora.astimezone(FUSO).date(), checkin_em=agora)
        .on_conflict_do_nothing(constraint="uq_visitante_dias")
    )
    db.commit()
    # A resposta repete o que foi DIGITADO, nunca o que esta gravado: senao a
    # pagina publica diria o nome do dono de qualquer WhatsApp.
    return CheckinFeito(
        nome=dados.nome,
        voluntario=dados.membro,
        edicao=edicao.nome,
        checkin_em=agora.astimezone(FUSO).strftime("%d/%m às %H:%M"),
    )


@router.get("/publico/{codigo}/fotos", response_model=PaginaFotos)
def pagina_fotos(codigo: str, db: BD):
    """A pagina do QR das fotos. Sem sessao e sem perguntar nada: o contato
    ja ficou no credenciamento, na entrada."""
    edicao = _edicao_por_codigo(db, codigo)
    return PaginaFotos(
        edicao=edicao.nome,
        link_fotos=edicao.link_fotos,
        faltam=_faltam_apadrinhar(db, edicao),
        whatsapp_ajuda=_whatsapp_ajuda(),
    )


# ------------------------------------------------------------------ painel
@router.get("", response_model=Visitantes)
def listar(edicao_id: int, db: BD, ctx: Contexto):
    """Os QR Codes da edicao, o link das fotos e o credenciamento.

    Abrir a tela cria o codigo dos QR, se a edicao ainda nao tem: e ali que a
    coordenacao vai busca-los para mandar a grafica.
    """
    edicao = _edicao_do_painel(db, ctx, edicao_id)
    if not edicao.codigo_fotos:
        _garantir_codigo(db, edicao)
        db.commit()

    visitantes = db.scalars(
        select(Visitante)
        .where(Visitante.edicao_id == edicao_id)
        .order_by(
            func.coalesce(Visitante.checkin_em, Visitante.criado_em).desc(), Visitante.id.desc()
        )
    ).all()
    por_dia = _dias_por_visitante(db, edicao_id)

    return Visitantes(
        edicao=edicao.nome,
        codigo_fotos=edicao.codigo_fotos,
        situacao=_situacao(db, edicao)[0],
        dias_evento=[d.strftime("%d/%m") for d in _dias_evento(db, edicao_id)],
        endereco_credenciamento=_endereco_qr(edicao.codigo_fotos, "credenciamento"),
        endereco_fotos=_endereco_qr(edicao.codigo_fotos, "fotos"),
        link_fotos=edicao.link_fotos,
        hoje=datetime.now(FUSO).date().isoformat(),
        dias=_dias_da_lista(db, edicao_id, por_dia),
        visitantes=[
            VisitanteOut(
                id=v.id,
                nome=v.nome,
                celular=_celular_formatado(v.celular),
                nascimento=v.nascimento.strftime("%d/%m/%Y") if v.nascimento else None,
                idade=_idade(v.nascimento),
                voluntario=v.voluntario,
                checkin_em=_quando(v.checkin_em or v.criado_em),
                dias=[
                    DiaCheckin(data=d.data.isoformat(), checkin_em=_quando(d.checkin_em))
                    for d in por_dia.get(v.id, [])
                ],
            )
            for v in visitantes
        ],
    )


@router.put("/link", response_model=FotosLiberadas)
def salvar_link(edicao_id: int, dados: LinkFotos, db: BD, ctx: Contexto):
    """O link da galeria de fotos. Vazio = fotos ainda nao prontas."""
    edicao = _edicao_do_painel(db, ctx, edicao_id)
    edicao.link_fotos = dados.link_fotos
    _garantir_codigo(db, edicao)
    registrar(
        db,
        "alterar_link_fotos",
        usuario_id=ctx.usuario.id,
        tabela="edicoes",
        registro_id=edicao.id,
        detalhes={"link_fotos": dados.link_fotos},
    )
    db.commit()
    return FotosLiberadas(link_fotos=edicao.link_fotos)


@router.get("/qrcode")
def baixar_qrcode(
    edicao_id: int,
    db: BD,
    ctx: Contexto,
    formato: Annotated[str, Query(pattern="^(png|svg)$")] = "png",
    qual: Annotated[str, Query(pattern="^(credenciamento|fotos)$")] = "fotos",
):
    """Um dos dois QR Codes: o da entrada (credenciamento) ou o das fotos.
    PNG para conferir; SVG para a grafica, que aumenta sem perder nitidez."""
    edicao = _edicao_do_painel(db, ctx, edicao_id)
    codigo = _garantir_codigo(db, edicao)
    db.commit()

    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=2, box_size=24)
    qr.add_data(_endereco_qr(codigo, qual))
    qr.make(fit=True)
    buffer = io.BytesIO()
    if formato == "svg":
        qr.make_image(image_factory=qrcode.image.svg.SvgPathImage).save(buffer)
        tipo = "image/svg+xml"
    else:
        qr.make_image(fill_color="#153377", back_color="white").save(buffer)
        tipo = "image/png"
    # O nome da edicao no arquivo, nao so o ano: Fortaleza e Adolescentes sao
    # de 2026, e os dois arquivos nao podem se confundir na grafica.
    sem_acento = unicodedata.normalize("NFKD", edicao.nome).encode("ascii", "ignore").decode()
    nome_edicao = re.sub(r"[^A-Z0-9]+", "_", sem_acento.upper()).strip("_")
    nome = f"QR_{qual.upper()}_{nome_edicao}.{formato}"
    return Response(
        content=buffer.getvalue(),
        media_type=tipo,
        headers={"Content-Disposition": f'inline; filename="{nome}"'},
    )


@router.get("/planilha")
def baixar_planilha(edicao_id: int, db: BD, ctx: Contexto):
    """A planilha (.xlsx) do credenciamento da edicao."""
    edicao = _edicao_do_painel(db, ctx, edicao_id)

    por_dia = _dias_por_visitante(db, edicao_id)
    dias = _dias_da_lista(db, edicao_id, por_dia)

    livro = Workbook()
    aba = livro.active
    aba.title = "Credenciamento"
    # Uma coluna por dia, com a hora do check-in daquele dia: quem veio nos
    # dois tem as duas preenchidas.
    aba.append(
        ["Nome", "Tipo", "WhatsApp", "Idade", "Nascimento"]
        + [d.descricao or date.fromisoformat(d.data).strftime("%d/%m") for d in dias]
    )
    for c in aba[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="153377")
    for v in db.scalars(
        select(Visitante).where(Visitante.edicao_id == edicao_id).order_by(Visitante.criado_em)
    ):
        veio = {d.data.isoformat(): d for d in por_dia.get(v.id, [])}
        aba.append(
            [
                v.nome,
                _tipo(v.voluntario),
                _celular_formatado(v.celular),
                _idade(v.nascimento) if v.nascimento else "",
                v.nascimento.strftime("%d/%m/%Y") if v.nascimento else "",
            ]
            + [
                veio[d.data].checkin_em.astimezone(FUSO).strftime("%d/%m/%Y %H:%M")
                if d.data in veio
                else ""
                for d in dias
            ]
        )
    larguras = [38, 14, 18, 8, 14] + [18] * len(dias)
    for i, largura in enumerate(larguras):
        aba.column_dimensions[get_column_letter(i + 1)].width = largura

    registrar(
        db, "baixar_planilha_visitantes", usuario_id=ctx.usuario.id, detalhes={"edicao_id": edicao_id}
    )
    db.commit()
    buffer = io.BytesIO()
    livro.save(buffer)
    return Response(
        content=buffer.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="CREDENCIAMENTO_NATAL_LUMEN_{edicao.ano}.xlsx"'
        },
    )
