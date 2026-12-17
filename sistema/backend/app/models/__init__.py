"""Todos os modelos, reunidos para o Alembic enxergar o esquema completo."""

from app.models.acesso import (
    LogAtividade,
    Perfil,
    PerfilPermissao,
    Permissao,
    SessaoRevogada,
    TokenAcesso,
    Usuario,
    UsuarioEdicao,
    UsuarioInstituicao,
)
from app.models.apadrinhamento import (
    Apadrinhamento,
    CobrancaCartao,
    EnvioCartao,
    EnvioLembrete,
    LoteApadrinhamento,
    Padrinho,
    Pagamento,
)
from app.models.feedback import FeedbackEvento, FeedbackLido
from app.models.financeiro import Compra, Recebimento
from app.models.lojinha import LojinhaItem, LojinhaPedido, LojinhaResumoDiario
from app.models.logistica import Autorizacao, Cartao, Kit
from app.models.oracao import AveMaria, Intercessao
from app.models.operacao import (
    Cidade,
    Crianca,
    DiaEvento,
    Edicao,
    Grupo,
    Instituicao,
    InstituicaoDia,
    EdicaoInstituicao,
    Programacao,
)
from app.models.visitantes import Visitante, VisitanteDia

__all__ = [
    # operacao
    "Cidade",
    "Edicao",
    "DiaEvento",
    "Instituicao",
    "InstituicaoDia",
    "EdicaoInstituicao",
    "Programacao",
    "Grupo",
    "Crianca",
    # apadrinhamento
    "Padrinho",
    "Apadrinhamento",
    "EnvioCartao",
    "EnvioLembrete",
    "Pagamento",
    "CobrancaCartao",
    "LoteApadrinhamento",
    # logistica
    "Cartao",
    "Autorizacao",
    "Kit",
    # feedback
    "FeedbackEvento",
    "FeedbackLido",
    # visitantes
    "Visitante",
    "VisitanteDia",
    # oracao
    "AveMaria",
    "Intercessao",
    # financeiro
    "Compra",
    "Recebimento",
    # lojinha (arquivo do Shopify)
    "LojinhaPedido",
    "LojinhaItem",
    "LojinhaResumoDiario",
    # acesso
    "Usuario",
    "Perfil",
    "Permissao",
    "PerfilPermissao",
    "UsuarioEdicao",
    "UsuarioInstituicao",
    "TokenAcesso",
    "SessaoRevogada",
    "LogAtividade",
]
