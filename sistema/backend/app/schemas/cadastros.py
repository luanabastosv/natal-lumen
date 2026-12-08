"""Entrada e saida dos cadastros base."""

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class CidadeIn(BaseModel):
    nome: str = Field(min_length=2, max_length=120)
    uf: str = Field(min_length=2, max_length=2)
    ativo: bool = True


class CidadeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nome: str
    uf: str
    ativo: bool


class EdicaoIn(BaseModel):
    cidade_id: int
    ano: int = Field(ge=2000, le=2100)
    nome: str = Field(min_length=2, max_length=160)
    valor_cesta: Decimal = Field(ge=0, decimal_places=2)
    valor_festa: Decimal = Field(ge=0, decimal_places=2)
    ativa: bool = True


class EdicaoEditar(BaseModel):
    """Cidade e ano nao mudam: sao a identidade da edicao."""

    nome: str | None = Field(default=None, min_length=2, max_length=160)
    valor_cesta: Decimal | None = Field(default=None, ge=0, decimal_places=2)
    valor_festa: Decimal | None = Field(default=None, ge=0, decimal_places=2)
    ativa: bool | None = None


class EdicaoOut(BaseModel):
    id: int
    cidade_id: int
    cidade: str
    uf: str
    ano: int
    nome: str
    valor_cesta: Decimal
    valor_festa: Decimal
    ativa: bool
    # A coordenacao geral ja deu a largada no apadrinhamento da festa.
    festa_liberada: bool = False
    # O evento acabou: a equipe ve so o painel (ver routers/edicoes.py).
    finalizada: bool = False


class CampanhaFestaIn(BaseModel):
    liberada: bool


class FinalizacaoIn(BaseModel):
    finalizada: bool


class PessoaOnline(BaseModel):
    usuario_id: int
    nome: str
    criancas: int = 0


class DistribuicaoOut(BaseModel):
    """As criancas que faltam e como ficaram divididas no apadrinhamento online."""

    equipe: list[PessoaOnline]
    criancas: int
    distribuidas: int


class FinalizacaoOut(BaseModel):
    edicao: EdicaoOut
    distribuicao: DistribuicaoOut | None = None


class DiaIn(BaseModel):
    data: date
    descricao: str | None = Field(default=None, max_length=160)


class DiaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    edicao_id: int
    data: date
    descricao: str | None
    total_criancas: int = 0


class DiaDaInstituicaoIn(BaseModel):
    # None desmarca o dia da instituicao.
    dia_evento_id: int | None = None
    # Quantos onibus buscam a instituicao nesse dia. Omitido deixa o numero
    # como esta — quem so corrige o dia nao zera o transporte ja combinado.
    onibus: int | None = Field(default=None, ge=0, le=99)


class DiaDaInstituicaoOut(BaseModel):
    instituicao_id: int
    instituicao: str
    dia_evento_id: int | None
    onibus: int
    criancas_atualizadas: int


class MonitorDaInstituicao(BaseModel):
    """Um monitor atribuido a instituicao: as opcoes do monitor responsavel."""

    usuario_id: int
    nome: str
    whatsapp: str | None
    responsavel: bool


class MonitorResponsavelIn(BaseModel):
    # None tira o monitor responsavel da instituicao.
    usuario_id: int | None = None


class InstituicaoIn(BaseModel):
    cidade_id: int
    # A edicao em que ela ja entra (a que esta aberta na tela). Sem ela, a
    # instituicao fica so no cadastro da cidade.
    edicao_id: int | None = None
    nome: str = Field(min_length=2, max_length=180)
    # Em branco o sistema sugere a partir do nome.
    sigla: str | None = Field(default=None, min_length=1, max_length=6)
    responsavel: str | None = Field(default=None, max_length=160)
    telefone: str | None = Field(default=None, max_length=30)
    endereco: str | None = Field(default=None, max_length=255)
    ativo: bool = True


class InstituicaoEditar(BaseModel):
    nome: str | None = Field(default=None, min_length=2, max_length=180)
    sigla: str | None = Field(default=None, min_length=1, max_length=6)
    responsavel: str | None = Field(default=None, max_length=160)
    telefone: str | None = Field(default=None, max_length=30)
    endereco: str | None = Field(default=None, max_length=255)
    ativo: bool | None = None


class InstituicaoOut(BaseModel):
    id: int
    cidade_id: int
    cidade: str
    nome: str
    sigla: str | None
    responsavel: str | None
    telefone: str | None
    endereco: str | None
    ativo: bool
    # Preenchidos quando a listagem recebe edicao_id: o dia do evento e por
    # edicao, entao fora de uma edicao a pergunta nao tem resposta.
    dia_evento_id: int | None = None
    dia_evento: date | None = None
    dia_evento_descricao: str | None = None
    # Onibus e por edicao e so existe junto com o dia: sem dia marcado nao ha
    # transporte combinado, e o numero e zero.
    onibus: int = 0
    criancas: int = 0
    # Com uma edicao escolhida: se ela participa dessa edicao.
    na_edicao: bool = False
    # O monitor responsavel nesta edicao, com o contato dele. So vem para quem
    # gerencia os cadastros da edicao: e o telefone pessoal de um voluntario.
    monitor_responsavel_id: int | None = None
    monitor_responsavel: str | None = None
    monitor_responsavel_whatsapp: str | None = None
    # Quantos codigos de criancas mudaram de prefixo junto com a sigla. So a
    # edicao preenche; a tela usa para avisar que a planilha mudou.
    codigos_atualizados: int = 0


class GrupoOut(BaseModel):
    """Um grupo ja usado na cidade, para o formulario sugerir em vez de deixar
    digitar de novo."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    cidade_id: int
    nome: str


class ItemDependencia(BaseModel):
    """Uma linha da conta do modal de confirmacao: "132 criancas".

    A chave vai sem acento e no plural cru ("criancas", "cartoes"); quem
    escreve o rotulo lido na tela e o frontend, que e o lado acentuado do
    sistema.
    """

    chave: str
    quantidade: int


class DependenciasOut(BaseModel):
    """O que vai junto se este registro for apagado.

    `total` zerado quer dizer que nada depende dele — a tela ainda confirma,
    porque apagar continua sendo definitivo, mas sem a lista de estrago.
    """

    id: int
    nome: str
    total: int
    itens: list[ItemDependencia]


class PerfilOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nome: str
    descricao: str | None


class PessoaDaInstituicao(BaseModel):
    nome: str
    whatsapp: str | None
    email: str


class FichaInstituicao(BaseModel):
    """Tudo o que esta ligado a instituicao numa edicao, numa janela so."""

    id: int
    nome: str
    sigla: str | None
    responsavel: str | None
    telefone: str | None
    endereco: str | None
    dia_evento: date | None
    dia_evento_descricao: str | None
    onibus: int
    nucleo: str | None
    cor_bata_nome: str | None
    cor_bata_hex: str | None
    criancas: int
    desistentes: int
    # Quem da equipe responde pela instituicao nesta edicao: os monitores
    # (normalmente dois ou tres) e os comissarios do time dela.
    monitores: list[PessoaDaInstituicao]
    comissarios: list[PessoaDaInstituicao]
