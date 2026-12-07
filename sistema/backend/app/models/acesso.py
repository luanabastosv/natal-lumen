"""Modelos de acesso: usuarios, perfis, permissoes, vinculos e log."""

from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.tipos import CriadoEm, Momento, MomentoOpcional, TipoToken, valores


class Usuario(Base):
    __tablename__ = "usuarios"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(160), nullable=False)
    email: Mapped[str] = mapped_column(String(180), unique=True, nullable=False, index=True)
    whatsapp: Mapped[str | None] = mapped_column(String(30))

    # Nulo ate o voluntario definir a senha pelo link de primeiro acesso.
    senha_hash: Mapped[str | None] = mapped_column(String(255))

    admin_geral: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    ativo: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )

    ultimo_login: Mapped[MomentoOpcional]
    tentativas_falhas: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    bloqueado_ate: Mapped[MomentoOpcional]

    # Quando esta pessoa pediu uma senha nova pela tela de "esqueci minha
    # senha". O sistema NAO manda email — entao o pedido precisa chegar a
    # coordenacao de algum jeito, e o jeito e este: a lista de usuarios mostra
    # quem esta esperando, e o coordenador gera o link. Sem isto o pedido morria
    # no log, que ninguem le.
    pediu_senha_em: Mapped[MomentoOpcional]

    # Vai dentro de todo token de sessao. Definir a senha soma 1, e todo token
    # emitido antes deixa de valer na hora — inclusive a copia de um cookie
    # roubado, que a renovacao automatica manteria viva para sempre.
    versao_sessao: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    criado_em: Mapped[CriadoEm]

    # passive_deletes deixa o CASCADE do banco fazer o trabalho. Sem isso o
    # SQLAlchemy tenta anular usuario_id, que e NOT NULL, e a remocao quebra.
    edicoes: Mapped[list["UsuarioEdicao"]] = relationship(
        back_populates="usuario", cascade="all, delete-orphan", passive_deletes=True
    )
    tokens: Mapped[list["TokenAcesso"]] = relationship(
        back_populates="usuario", cascade="all, delete-orphan", passive_deletes=True
    )

    @property
    def tem_senha(self) -> bool:
        return self.senha_hash is not None


class Perfil(Base):
    __tablename__ = "perfis"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    descricao: Mapped[str | None] = mapped_column(String(255))

    permissoes: Mapped[list["Permissao"]] = relationship(
        secondary="perfil_permissoes", back_populates="perfis"
    )


class Permissao(Base):
    __tablename__ = "permissoes"

    id: Mapped[int] = mapped_column(primary_key=True)
    codigo: Mapped[str] = mapped_column(String(60), unique=True, nullable=False, index=True)
    descricao: Mapped[str | None] = mapped_column(String(255))

    perfis: Mapped[list[Perfil]] = relationship(
        secondary="perfil_permissoes", back_populates="permissoes"
    )


class PerfilPermissao(Base):
    """Tabela de ligacao entre perfil e permissao (chave composta)."""

    __tablename__ = "perfil_permissoes"

    perfil_id: Mapped[int] = mapped_column(
        ForeignKey("perfis.id", ondelete="CASCADE"), primary_key=True
    )
    permissao_id: Mapped[int] = mapped_column(
        ForeignKey("permissoes.id", ondelete="CASCADE"), primary_key=True
    )


class UsuarioEdicao(Base):
    """Vinculo do usuario com uma edicao, e o perfil que ele exerce nela.

    E a base de todo o isolamento de dados: as consultas sao filtradas pelas
    edicoes em que o usuario tem vinculo ativo.
    """

    __tablename__ = "usuario_edicao"
    __table_args__ = (
        UniqueConstraint("usuario_id", "edicao_id", name="uq_usuario_edicao"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(
        ForeignKey("usuarios.id", ondelete="CASCADE"), nullable=False, index=True
    )
    edicao_id: Mapped[int] = mapped_column(
        ForeignKey("edicoes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    perfil_id: Mapped[int] = mapped_column(ForeignKey("perfis.id"), nullable=False)

    # O grupo da comunidade pelo qual o comissario responde. So o comissario tem
    # grupo: o monitor responde pela instituicao, e a coordenacao pela edicao
    # inteira. Nulo enquanto ninguem o nomeou — e o grupo nao muda alcance
    # nenhum, e so quem ele e la dentro.
    grupo_id: Mapped[int | None] = mapped_column(
        ForeignKey("grupos.id", ondelete="SET NULL"), index=True
    )

    ativo: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )

    usuario: Mapped[Usuario] = relationship(back_populates="edicoes")
    edicao: Mapped["Edicao"] = relationship(back_populates="usuarios")  # noqa: F821
    perfil: Mapped[Perfil] = relationship()
    grupo: Mapped["Grupo | None"] = relationship()  # noqa: F821
    instituicoes: Mapped[list["UsuarioInstituicao"]] = relationship(
        back_populates="usuario_edicao", cascade="all, delete-orphan", passive_deletes=True
    )


class UsuarioInstituicao(Base):
    """Instituicoes sob responsabilidade de um usuario dentro de uma edicao.

    Comissarios e monitores so alcancam criancas destas instituicoes (o escape e
    a busca por codigo exato, registrada em log). Coordenacao e estrutura veem a
    edicao inteira.

    A ligacao e feita ao vinculo (usuario_edicao) e nao a usuario + edicao
    soltos: assim a atribuicao nao pode existir sem o vinculo, e cai junto com ele.

    Atencao: nao ha FK garantindo que a instituicao seja da mesma cidade da
    edicao — instituicoes pertencem a cidade, edicoes tambem, e uma FK simples
    nao cruza as duas. Isso e validado na aplicacao, no momento da atribuicao.
    """

    __tablename__ = "usuario_instituicao"
    __table_args__ = (
        UniqueConstraint(
            "usuario_edicao_id", "instituicao_id", name="uq_usuario_instituicao"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_edicao_id: Mapped[int] = mapped_column(
        ForeignKey("usuario_edicao.id", ondelete="CASCADE"), nullable=False, index=True
    )
    instituicao_id: Mapped[int] = mapped_column(
        ForeignKey("instituicoes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    ativo: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )

    # O monitor responsavel pela instituicao nesta edicao: entre os monitores
    # atribuidos a ela, o que a coordenacao escolhe na ficha da instituicao. Mora
    # na atribuicao, e nao no cadastro da instituicao, porque so pode ser
    # responsavel quem esta atribuido — e tirar a instituicao do monitor tira a
    # responsabilidade junto, sem sobrar um responsavel que nao responde mais
    # por ela. Um so por instituicao e edicao: garantido em
    # /edicoes/{id}/instituicoes/{id}/monitor-responsavel, que desmarca os outros.
    responsavel: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )

    usuario_edicao: Mapped[UsuarioEdicao] = relationship(back_populates="instituicoes")
    instituicao: Mapped["Instituicao"] = relationship()  # noqa: F821


class TokenAcesso(Base):
    """Token de uso unico para primeiro acesso ou redefinicao de senha.

    Guardado como hash: o valor em claro existe so no link enviado ao voluntario.
    """

    __tablename__ = "tokens_acesso"
    __table_args__ = (
        CheckConstraint(
            "tipo IN " + str(valores(TipoToken)), name="ck_tokens_acesso_tipo"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(
        ForeignKey("usuarios.id", ondelete="CASCADE"), nullable=False, index=True
    )
    token_hash: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    tipo: Mapped[str] = mapped_column(String(20), nullable=False)
    # COM fuso, como todo instante do sistema. Sem isto o prazo era gravado na
    # hora local do servidor e relido como UTC — e um link de 2 horas nascia
    # vencido em qualquer servidor que nao estivesse em UTC.
    expira_em: Mapped[Momento]
    usado_em: Mapped[MomentoOpcional]

    usuario: Mapped[Usuario] = relationship(back_populates="tokens")


class SessaoRevogada(Base):
    """Sessoes encerradas antes de o token expirar.

    O JWT e conferido sozinho, sem consultar a base — e por isso que ele e
    rapido, e tambem por isso que um logout nao o invalidava: o token continuava
    valido nas maos de quem o tivesse copiado. Esta tabela e a excecao: guarda
    os tokens encerrados ate a data em que expirariam, e a partir dai eles caem
    sozinhos.

    Fica pequena de proposito: so os encerrados, e so ate expirarem.
    """

    __tablename__ = "sessoes_revogadas"

    id: Mapped[int] = mapped_column(primary_key=True)
    # jti: identificador unico daquele token, nao do usuario.
    jti: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    usuario_id: Mapped[int | None] = mapped_column(
        ForeignKey("usuarios.id", ondelete="CASCADE"), index=True
    )
    expira_em: Mapped[datetime] = mapped_column(nullable=False, index=True)
    revogada_em: Mapped[CriadoEm]


class LogAtividade(Base):
    """Registro de acoes sensiveis (LGPD).

    usuario_id e nulo de proposito: tentativas de login com email inexistente
    tambem precisam ser registradas.
    """

    __tablename__ = "log_atividades"

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int | None] = mapped_column(
        ForeignKey("usuarios.id", ondelete="SET NULL"), index=True
    )
    acao: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    tabela: Mapped[str | None] = mapped_column(String(60))
    registro_id: Mapped[int | None] = mapped_column(Integer)
    detalhes: Mapped[dict | None] = mapped_column(JSONB)
    criado_em: Mapped[CriadoEm]

    usuario: Mapped[Usuario | None] = relationship()
