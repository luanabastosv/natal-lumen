"""Contexto de acesso: o que este usuario pode ver e fazer, em que edicoes.

E aqui que mora o isolamento de dados exigido pela LGPD. Regras:

  - admin_geral alcanca tudo, em todas as cidades e edicoes;
  - os demais so alcancam as edicoes em que tem vinculo ATIVO;
  - a permissao e por edicao (o mesmo usuario pode ser coordenacao numa e
    comissario noutra), por isso as consultas sao filtradas pelas edicoes em
    que ele tem AQUELA permissao, e nao por todas as suas edicoes;
  - comissarios e monitores ainda sao limitados as instituicoes atribuidas;
  - o comissario e limitado mais uma vez, crianca a crianca: so alcanca as
    que estao atribuidas a ele em criancas.comissario_id;
  - e alcanca tambem as criancas cuja FESTA a coordenacao passou para ele
    (criancas.comissario_festa_id), dentro das mesmas instituicoes.
"""

from dataclasses import dataclass, field

from sqlalchemy import ColumnElement, false, or_, true
from sqlalchemy.orm import Session, selectinload
from sqlalchemy import select

from app.models import Crianca, Perfil, Usuario, UsuarioEdicao
from app.seeds.perfis_permissoes import (
    PERFIL_COORDENACAO,
    PERFIS_COORDENACAO,
    PERFIS_DEPOIS_DO_EVENTO,
    PERFIS_FILTRADOS_POR_CRIANCA,
    PERFIS_FILTRADOS_POR_INSTITUICAO,
    PERMISSOES_DEPOIS_DO_EVENTO,
)


@dataclass(frozen=True)
class Vinculo:
    """O vinculo ativo do usuario com uma edicao."""

    edicao_id: int
    perfil: str
    permissoes: frozenset[str]
    instituicoes: frozenset[int] = field(default_factory=frozenset)
    # A campanha da festa desta edicao esta ligada. Desligada, a festa que a
    # coordenacao passou para o comissario para de valer — as criancas somem
    # da lista dele ate a campanha voltar.
    festa_liberada: bool = False
    # A administracao finalizou a edicao. As permissoes ja vem cortadas (ver
    # `montar_contexto`); isto fica para as telas que olham o perfil pelo nome.
    finalizada: bool = False

    @property
    def depois_do_evento(self) -> bool:
        """Edicao finalizada e um perfil que nao continua: so o painel."""
        return self.finalizada and self.perfil not in PERFIS_DEPOIS_DO_EVENTO

    @property
    def filtrado_por_instituicao(self) -> bool:
        return self.perfil in PERFIS_FILTRADOS_POR_INSTITUICAO

    @property
    def filtrado_por_crianca(self) -> bool:
        return self.perfil in PERFIS_FILTRADOS_POR_CRIANCA


@dataclass(frozen=True)
class ContextoAcesso:
    usuario: Usuario
    vinculos: tuple[Vinculo, ...]

    @property
    def admin_geral(self) -> bool:
        return self.usuario.admin_geral

    # ------------------------------------------------------------ permissoes

    def pode(self, permissao: str) -> bool:
        """Tem a permissao em pelo menos uma edicao (ou e admin_geral)."""
        if self.admin_geral:
            return True
        return any(permissao in v.permissoes for v in self.vinculos)

    @property
    def permissoes(self) -> set[str]:
        """Uniao das permissoes, so para o frontend esconder menus.

        A decisao real acontece sempre no backend, por edicao.
        """
        if self.admin_geral:
            from app.seeds.perfis_permissoes import PERMISSOES

            return set(PERMISSOES)
        return {p for v in self.vinculos for p in v.permissoes}

    def edicoes_com(self, permissao: str) -> list[int]:
        """Edicoes em que o usuario tem esta permissao.

        Lista vazia com admin_geral falso significa: nao alcanca nada.
        Para admin_geral use `alcanca_todas_edicoes` antes de aplicar filtro.
        """
        return [v.edicao_id for v in self.vinculos if permissao in v.permissoes]

    @property
    def alcanca_todas_edicoes(self) -> bool:
        return self.admin_geral

    @property
    def edicoes(self) -> list[int]:
        return [v.edicao_id for v in self.vinculos]

    # --------------------------------------------------------------- filtros

    def filtro_criancas(
        self, permissao: str = "ver_criancas", com_festa: bool = True
    ) -> ColumnElement[bool]:
        """Condicao SQL que limita as criancas que este usuario alcanca.

        Aplica os tres niveis: edicao; para comissario e monitor, tambem as
        instituicoes atribuidas; e, so para o comissario, a propria crianca.
        Usar em toda consulta de criancas.

        `com_festa=False` deixa de fora as criancas que o comissario alcanca so
        pela festa — e a lista da CESTA dele, a que vale para apadrinhar cesta
        e para os numeros de cesta do painel.
        """
        if self.admin_geral:
            return true()

        condicoes = []
        for vinculo in self.vinculos:
            if permissao not in vinculo.permissoes:
                continue

            da_edicao = Crianca.edicao_id == vinculo.edicao_id

            if not vinculo.filtrado_por_instituicao:
                if vinculo.filtrado_por_crianca:
                    # O apadrinhamento online: as criancas atribuidas a ele,
                    # de qualquer instituicao da edicao.
                    condicoes.append(
                        da_edicao & self._so_as_dele(vinculo, com_festa)
                    )
                else:
                    condicoes.append(da_edicao)
                continue

            # Comissario ou monitor sem instituicao atribuida nao ve nenhuma
            # crianca daquela edicao — de proposito: o vinculo existe, mas o
            # coordenador ainda nao definiu por quais instituicoes ele responde.
            if not vinculo.instituicoes:
                continue

            alcance = (Crianca.edicao_id == vinculo.edicao_id) & (
                Crianca.instituicao_id.in_(vinculo.instituicoes)
            )

            # O comissario nao alcanca a lista inteira da instituicao: dentro
            # dela, so as criancas atribuidas a ele. A instituicao continua
            # valendo como cerca externa — atribuicao em instituicao que saiu
            # do vinculo dele para de valer na hora.
            if vinculo.filtrado_por_crianca:
                alcance = alcance & self._so_as_dele(vinculo, com_festa)

            condicoes.append(alcance)

        return or_(*condicoes) if condicoes else false()

    def _so_as_dele(self, vinculo: Vinculo, com_festa: bool) -> ColumnElement[bool]:
        """As criancas com o nome dele: a cesta (criancas.comissario_id) e a
        festa que a coordenacao passou para ele, enquanto a campanha da festa
        estiver ligada."""
        da_cesta = Crianca.comissario_id == self.usuario.id
        if com_festa and vinculo.festa_liberada:
            da_cesta = da_cesta | (Crianca.comissario_festa_id == self.usuario.id)
        return da_cesta

    def depois_do_evento(self, edicao_id: int) -> bool:
        """Nesta edicao, o evento foi finalizado e este usuario so ve o painel."""
        if self.admin_geral:
            return False
        return any(v.edicao_id == edicao_id and v.depois_do_evento for v in self.vinculos)

    def evento_finalizado(self, edicao_id: int) -> bool:
        """A edicao foi finalizada (vista pelo vinculo deste usuario nela)."""
        return any(v.edicao_id == edicao_id and v.finalizada for v in self.vinculos)

    def alcanca_edicao(self, edicao_id: int, permissao: str) -> bool:
        if self.admin_geral:
            return True
        return any(
            v.edicao_id == edicao_id and permissao in v.permissoes for v in self.vinculos
        )

    def e_coordenacao_geral(self, edicao_id: int) -> bool:
        """Se o usuario coordena esta edicao: a coordenacao geral, a coordenacao
        da edicao ou a administracao geral.

        Pelo NOME do perfil, e nao por permissao: a coordenacao da captacao
        tem quase as mesmas permissoes, e ha telas (o lembrete aos padrinhos,
        a lista de cuidados especiais) que sao so de quem responde pelo evento
        inteiro.
        """
        if self.admin_geral:
            return True
        return any(v.edicao_id == edicao_id and v.perfil in PERFIS_COORDENACAO for v in self.vinculos)

    @property
    def coordenacao_geral(self) -> bool:
        """A coordenacao GERAL (a de todas as edicoes), ou a administracao.
        So ela nomeia e mexe na coordenacao de uma edicao."""
        return self.admin_geral or any(v.perfil == PERFIL_COORDENACAO for v in self.vinculos)

    def so_proprias_criancas(self, edicao_id: int) -> bool:
        """Se, nesta edicao, o usuario so alcanca as criancas atribuidas a ele.

        E o comissario. Quem pergunta e o painel, para falar dos numeros DELE
        em vez dos da edicao — sem precisar saber qual perfil e filtrado assim.
        """
        if self.admin_geral:
            return False
        return any(
            v.edicao_id == edicao_id and v.filtrado_por_crianca for v in self.vinculos
        )

    def alcanca_instituicao(self, edicao_id: int, instituicao_id: int) -> bool:
        """Se a instituicao esta no alcance do usuario naquela edicao."""
        if self.admin_geral:
            return True
        for vinculo in self.vinculos:
            if vinculo.edicao_id != edicao_id:
                continue
            if not vinculo.filtrado_por_instituicao:
                return True
            return instituicao_id in vinculo.instituicoes
        return False


def montar_contexto(db: Session, usuario: Usuario) -> ContextoAcesso:
    """Le os vinculos ativos do usuario e monta o contexto."""
    vinculos_db = db.scalars(
        select(UsuarioEdicao)
        .where(UsuarioEdicao.usuario_id == usuario.id, UsuarioEdicao.ativo.is_(True))
        .options(
            # As permissoes vem junto: sem isto seria uma consulta por vinculo.
            selectinload(UsuarioEdicao.perfil).selectinload(Perfil.permissoes),
            selectinload(UsuarioEdicao.instituicoes),
            selectinload(UsuarioEdicao.edicao),
        )
    ).all()

    def permissoes(v: UsuarioEdicao) -> frozenset[str]:
        todas = frozenset(p.codigo for p in v.perfil.permissoes)
        # Evento finalizado: quem nao continua fica so com o painel. Cortar
        # aqui, e nao tela a tela, e o que faz TODA rota recusar sozinha — a
        # lista de criancas, os padrinhos, os cartoes, o check-in.
        if v.edicao.finalizada_em is not None and v.perfil.nome not in PERFIS_DEPOIS_DO_EVENTO:
            return todas & PERMISSOES_DEPOIS_DO_EVENTO
        return todas

    vinculos = tuple(
        Vinculo(
            edicao_id=v.edicao_id,
            perfil=v.perfil.nome,
            permissoes=permissoes(v),
            instituicoes=frozenset(
                i.instituicao_id for i in v.instituicoes if i.ativo
            ),
            festa_liberada=v.edicao.festa_liberada_em is not None,
            finalizada=v.edicao.finalizada_em is not None,
        )
        for v in vinculos_db
    )

    return ContextoAcesso(usuario=usuario, vinculos=vinculos)
