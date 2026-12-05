"""Modelos de apadrinhamento: padrinhos, apadrinhamentos e pagamentos."""

from datetime import date

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.tipos import (
    CriadoEm,
    Dinheiro,
    Momento,
    MomentoOpcional,
    TipoApadrinhamento,
    valores,
)


class Padrinho(Base):
    """Pertence a uma edicao (cidade + ano): todo ano sao padrinhos novos.

    O mesmo doador que participa em 2026 e 2027 tem dois registros, um por
    edicao, sem historico ligando os dois. A cidade vem por edicao -> cidade.
    """

    __tablename__ = "padrinhos"
    __table_args__ = (
        CheckConstraint(
            "interesse_mensal IN ('sim', 'nao', 'ja_contribui')",
            name="ck_padrinhos_interesse_mensal",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    edicao_id: Mapped[int] = mapped_column(
        ForeignKey("edicoes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    nome: Mapped[str] = mapped_column(String(180), nullable=False, index=True)
    whatsapp: Mapped[str | None] = mapped_column(String(30), index=True)
    email: Mapped[str | None] = mapped_column(String(180))
    observacoes: Mapped[str | None] = mapped_column(Text)

    # Duas perguntas da captacao, respondidas na conversa com o doador.
    #
    # Aceitam NULO de proposito, e nulo nao e "nao": e "ninguem perguntou".
    # Todo padrinho cadastrado antes destes campos existirem esta nesse caso, e
    # grava-los como `false` afirmaria que eles nao sao membros e nao querem
    # contribuir — duas coisas que ninguem apurou. A diferenca importa porque e
    # justamente a lista dos "ainda nao perguntei" que a captacao precisa
    # reaproveitar no ano seguinte.
    membro_ser_feliz: Mapped[bool | None] = mapped_column(Boolean)
    # Tres respostas, e nao sim/nao: "sim" (quer comecar), "nao", e
    # "ja_contribui" — quem ja e doador mensal. Este ultimo nao e lead para a
    # captacao, e mistura-lo com o "sim" mandaria a equipe oferecer de novo o
    # que a pessoa ja faz. Nulo continua sendo "ninguem perguntou".
    interesse_mensal: Mapped[str | None] = mapped_column(String(12))

    # Ver `chave_envio` em Pagamento.
    chave_envio: Mapped[str | None] = mapped_column(String(64), unique=True)

    # No evento o Ser Feliz entrega o cartao da crianca ao padrinho, em maos.
    # Fica no PADRINHO, e nao no cartao: ele retira os de todas as criancas
    # dele de uma vez. Ver routers/ser_feliz.py.
    cartao_retirado_em: Mapped[MomentoOpcional]
    cartao_retirado_por: Mapped[int | None] = mapped_column(
        ForeignKey("usuarios.id", ondelete="SET NULL")
    )

    criado_por: Mapped[int | None] = mapped_column(
        ForeignKey("usuarios.id", ondelete="SET NULL")
    )
    criado_em: Mapped[CriadoEm]

    edicao: Mapped["Edicao"] = relationship(back_populates="padrinhos")  # noqa: F821
    # Quem cadastrou o padrinho no sistema, para a ficha mostrar o nome. Pode
    # nao ser quem registrou cada apadrinhamento (ver Apadrinhamento.comissario).
    criador: Mapped["Usuario | None"] = relationship(  # noqa: F821
        foreign_keys=[criado_por]
    )
    apadrinhamentos: Mapped[list["Apadrinhamento"]] = relationship(
        back_populates="padrinho"
    )
    pagamentos: Mapped[list["Pagamento"]] = relationship(back_populates="padrinho")
    cobrancas: Mapped[list["CobrancaCartao"]] = relationship(back_populates="padrinho")


class Pagamento(Base):
    """Um pagamento pode quitar varios apadrinhamentos."""

    __tablename__ = "pagamentos"

    id: Mapped[int] = mapped_column(primary_key=True)
    padrinho_id: Mapped[int] = mapped_column(
        ForeignKey("padrinhos.id", ondelete="CASCADE"), nullable=False, index=True
    )
    valor: Mapped[Dinheiro] = mapped_column(nullable=False)
    data: Mapped[date] = mapped_column(Date, nullable=False)
    forma: Mapped[str | None] = mapped_column(String(40))

    # O que aconteceu naquele dinheiro e nao cabe nos campos acima. Mesmo campo
    # de `recebimentos`: na lista do financeiro as duas origens sao linhas da
    # mesma tabela, e as duas precisam poder se explicar.
    observacoes: Mapped[str | None] = mapped_column(Text)

    # Caminho relativo dentro de ARQUIVOS_DIR; nunca servido publicamente.
    comprovante_arquivo: Mapped[str | None] = mapped_column(String(500))

    # Copia no Drive Compartilhado do evento. O disco continua sendo o
    # original: estes dois campos ficam vazios se o Drive nao estiver ligado,
    # ou se o envio falhar — e o comprovante segue valendo do mesmo jeito.
    comprovante_drive_id: Mapped[str | None] = mapped_column(String(120))
    comprovante_drive_link: Mapped[str | None] = mapped_column(String(500))

    registrado_por: Mapped[int | None] = mapped_column(
        ForeignKey("usuarios.id", ondelete="SET NULL")
    )
    conferido: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )

    # Gerada pela tela, uma por tentativa de registrar. Se a internet cai depois
    # que o servidor gravou e antes de a resposta chegar, a pessoa clica de novo
    # — e o mesmo pedido chega duas vezes. Com a chave, o segundo devolve o que
    # o primeiro gravou em vez de registrar o dinheiro em dobro (ou, no
    # apadrinhar, responder "ja tem padrinho" para quem acabou de apadrinhar).
    chave_envio: Mapped[str | None] = mapped_column(String(64), unique=True)

    # O numero do pagamento no Mercado Pago, quando o dinheiro entrou pelo link
    # do cartao. Faz as vezes do comprovante: com ele a coordenacao acha a
    # transacao no painel do Mercado Pago. Unico: o aviso do Mercado Pago chega
    # mais de uma vez, e o mesmo pagamento nao pode entrar duas vezes no caixa.
    mercadopago_id: Mapped[str | None] = mapped_column(String(40), unique=True)

    # O lote de onde este pagamento saiu, quando um grupo apadrinhou junto
    # (ver LoteApadrinhamento). Nulo para tudo o que foi registrado um a um.
    lote_id: Mapped[int | None] = mapped_column(
        ForeignKey("lotes_apadrinhamento.id", ondelete="SET NULL"), index=True
    )

    padrinho: Mapped[Padrinho] = relationship(back_populates="pagamentos")
    lote: Mapped["LoteApadrinhamento | None"] = relationship(back_populates="pagamentos")
    apadrinhamentos: Mapped[list["Apadrinhamento"]] = relationship(
        back_populates="pagamento"
    )


class Apadrinhamento(Base):
    """Liga uma crianca a um padrinho, num dos dois tipos.

    A restricao unica e do lado da crianca: ela tem no maximo um padrinho de
    cesta e um de festa. Um mesmo padrinho pode apadrinhar varias criancas.

    O padrinho pode ser de outra edicao/cidade: apadrinhamento entre cidades e
    permitido, e o registro fica visivel pela edicao do padrinho ou da crianca.
    """

    __tablename__ = "apadrinhamentos"
    __table_args__ = (
        UniqueConstraint("crianca_id", "tipo", name="uq_apadrinhamentos_crianca_tipo"),
        CheckConstraint(
            "tipo IN " + str(valores(TipoApadrinhamento)),
            name="ck_apadrinhamentos_tipo",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    crianca_id: Mapped[int] = mapped_column(
        ForeignKey("criancas.id", ondelete="CASCADE"), nullable=False, index=True
    )
    padrinho_id: Mapped[int] = mapped_column(
        ForeignKey("padrinhos.id", ondelete="CASCADE"), nullable=False, index=True
    )
    tipo: Mapped[str] = mapped_column(String(10), nullable=False)

    # Copiado da edicao no momento do registro: se o valor da edicao mudar
    # depois, o que ja foi combinado com o padrinho nao muda.
    valor: Mapped[Dinheiro] = mapped_column(nullable=False)

    pagamento_id: Mapped[int | None] = mapped_column(
        ForeignKey("pagamentos.id", ondelete="SET NULL"), index=True
    )
    # Quem REGISTROU este apadrinhamento — na pratica o comissario que captou
    # o padrinho. Nao e o mesmo que criancas.comissario_id (quem responde pela
    # crianca), ainda que hoje os dois coincidam: um comissario so apadrinha as
    # criancas da propria lista. Fica aqui porque um padrinho e captado por
    # varios comissarios ao longo da campanha, e na ficha dele e preciso saber
    # quem trouxe qual crianca — senao dois comissarios cobram o mesmo doador
    # pela mesma cesta, ou nenhum cobra.
    comissario_id: Mapped[int | None] = mapped_column(
        ForeignKey("usuarios.id", ondelete="SET NULL")
    )
    vai_ao_evento: Mapped[bool | None] = mapped_column(Boolean)
    # O link de pagamento que segura esta crianca enquanto o padrinho nao paga.
    # Com ele preenchido e sem pagamento, o apadrinhamento e uma reserva com
    # prazo, e nao a promessa antiga: vence sozinha (ver servicos/cobrancas.py).
    cobranca_id: Mapped[int | None] = mapped_column(
        ForeignKey("cobrancas_cartao.id", ondelete="SET NULL"), index=True
    )
    criado_em: Mapped[CriadoEm]

    # A crianca a que este apadrinhamento era ligado antes de ela desistir.
    # Quando uma crianca apadrinhada desiste, a coordenacao passa o
    # apadrinhamento (o mesmo pagamento, o mesmo valor) para outra crianca, e
    # a desistente fica livre: se voltar, volta sem padrinho. Guardado aqui, e
    # nao so no log, porque a ficha do padrinho mostra a troca e e por ela que
    # se sabe que o padrinho ainda precisa ser avisado.
    trocado_de_id: Mapped[int | None] = mapped_column(
        ForeignKey("criancas.id", ondelete="SET NULL")
    )
    trocado_em: Mapped[MomentoOpcional]
    # Quando a mensagem da troca foi aberta para o padrinho (o WhatsApp de quem
    # coordena, com o agradecimento da crianca nova). Vazio com `trocado_em`
    # preenchido = o padrinho ainda nao sabe da troca: e pendencia.
    troca_avisada_em: Mapped[MomentoOpcional]

    crianca: Mapped["Crianca"] = relationship(  # noqa: F821
        back_populates="apadrinhamentos", foreign_keys=[crianca_id]
    )
    trocado_de: Mapped["Crianca | None"] = relationship(  # noqa: F821
        foreign_keys=[trocado_de_id]
    )
    # Sem back_populates: ninguem pergunta a um usuario a lista de
    # apadrinhamentos que ele registrou, e o caminho existe so para a ficha
    # mostrar o nome. `foreign_keys` e obrigatorio porque a tabela tem outras
    # chaves para usuarios.
    comissario: Mapped["Usuario | None"] = relationship(  # noqa: F821
        foreign_keys=[comissario_id]
    )
    padrinho: Mapped[Padrinho] = relationship(back_populates="apadrinhamentos")
    pagamento: Mapped[Pagamento | None] = relationship(back_populates="apadrinhamentos")
    cobranca: Mapped["CobrancaCartao | None"] = relationship(back_populates="apadrinhamentos")
    envios: Mapped[list["EnvioCartao"]] = relationship(
        back_populates="apadrinhamento", cascade="all, delete-orphan"
    )


class LoteApadrinhamento(Base):
    """Um grupo que apadrinhou junto: uma planilha de padrinhos, um comprovante.

    O grupo junta o dinheiro e faz UMA transferencia, mas cada pessoa do grupo
    e um padrinho de verdade, com a sua crianca e o seu agradecimento. O lote
    guarda o que liga os pagamentos dessa planilha, para o ZIP de
    agradecimentos do grupo poder ser baixado de novo quando for preciso.

    So a administracao geral cria lote (routers/lotes.py).
    """

    __tablename__ = "lotes_apadrinhamento"

    id: Mapped[int] = mapped_column(primary_key=True)
    edicao_id: Mapped[int] = mapped_column(
        ForeignKey("edicoes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # O nome do grupo, como a coordenacao chama ("Grupo Elyon").
    nome: Mapped[str] = mapped_column(String(160), nullable=False)
    criado_por: Mapped[int | None] = mapped_column(
        ForeignKey("usuarios.id", ondelete="SET NULL")
    )
    criado_em: Mapped[CriadoEm]
    # Ver `chave_envio` em Pagamento.
    chave_envio: Mapped[str | None] = mapped_column(String(64), unique=True)

    pagamentos: Mapped[list[Pagamento]] = relationship(back_populates="lote")


class CobrancaCartao(Base):
    """Um link de pagamento do Mercado Pago, para o padrinho pagar no cartao.

    Nasce junto com os apadrinhamentos que ele cobra, ainda sem pagamento: as
    criancas ficam reservadas para o padrinho ate `expira_em`. Quando o Mercado
    Pago aprova, o sistema cria o Pagamento e liga as criancas a ele, sem
    ninguem digitar nada. Vencido sem pagamento, as criancas voltam a ficar
    livres.

    Estados:
      aguardando        o link esta valendo, as criancas reservadas
      pago              o Mercado Pago aprovou; o Pagamento existe
      expirado          venceu sem pagamento; as criancas foram liberadas
      cancelado         alguem desistiu do link; as criancas foram liberadas
      pago_apos_vencer  o pagamento chegou depois de as criancas serem
                        liberadas: o dinheiro entrou, sem crianca, e a
                        coordenacao decide o destino
    """

    __tablename__ = "cobrancas_cartao"
    __table_args__ = (
        CheckConstraint(
            "status IN ('aguardando', 'pago', 'expirado', 'cancelado', 'pago_apos_vencer')",
            name="ck_cobrancas_cartao_status",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    padrinho_id: Mapped[int] = mapped_column(
        ForeignKey("padrinhos.id", ondelete="CASCADE"), nullable=False, index=True
    )
    valor: Mapped[Dinheiro] = mapped_column(nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="aguardando", server_default="aguardando"
    )
    # O que liga o pagamento do Mercado Pago a esta linha. Aleatoria, e nao o
    # id: e o que viaja para fora, e nao precisa dizer quantas cobrancas existem.
    referencia: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    preferencia_id: Mapped[str | None] = mapped_column(String(80))
    link: Mapped[str | None] = mapped_column(String(500))
    expira_em: Mapped[Momento]
    # O ultimo estado que o Mercado Pago informou (pending, in_process,
    # rejected...). So para quem olha entender o que esta acontecendo.
    status_mercadopago: Mapped[str | None] = mapped_column(String(30))
    pagamento_id: Mapped[int | None] = mapped_column(
        ForeignKey("pagamentos.id", ondelete="SET NULL")
    )
    chave_envio: Mapped[str | None] = mapped_column(String(64), unique=True)
    criado_por: Mapped[int | None] = mapped_column(
        ForeignKey("usuarios.id", ondelete="SET NULL")
    )
    criado_em: Mapped[CriadoEm]
    encerrada_em: Mapped[MomentoOpcional]
    # Quando quem gerou o link viu o aviso de que ele foi pago. Vazio num link
    # pago = o aviso ainda aparece na tela dele, onde ele estiver no sistema:
    # o cartao demora, e ninguem fica parado na janela esperando.
    avisado_em: Mapped[MomentoOpcional]

    padrinho: Mapped[Padrinho] = relationship(back_populates="cobrancas")
    pagamento: Mapped[Pagamento | None] = relationship()
    criador: Mapped["Usuario | None"] = relationship(  # noqa: F821
        foreign_keys=[criado_por]
    )
    apadrinhamentos: Mapped[list[Apadrinhamento]] = relationship(back_populates="cobranca")


class EnvioCartao(Base):
    """Cada tentativa de mandar o agradecimento pelo WhatsApp.

    Guarda tambem o que falhou, e de proposito: sem isso ninguem descobre que
    o numero de um padrinho esta errado, nem da para saber quem ficou sem
    receber. Uma linha por TENTATIVA — reenviar acrescenta, nao substitui.
    """

    __tablename__ = "envios_cartao"
    __table_args__ = (
        CheckConstraint(
            "status IN ('enviado', 'falhou')", name="ck_envios_cartao_status"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    apadrinhamento_id: Mapped[int] = mapped_column(
        ForeignKey("apadrinhamentos.id", ondelete="CASCADE"), nullable=False, index=True
    )

    # Copiado no momento do envio: se o cadastro do padrinho mudar depois,
    # continua sabendo para qual numero aquele cartao foi.
    telefone: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False)
    # wamid... devolvido pela Meta; vazio quando falhou.
    mensagem_id: Mapped[str | None] = mapped_column(String(120))
    erro: Mapped[str | None] = mapped_column(Text)

    criado_em: Mapped[CriadoEm]
    enviado_por: Mapped[int | None] = mapped_column(
        ForeignKey("usuarios.id", ondelete="SET NULL")
    )

    apadrinhamento: Mapped["Apadrinhamento"] = relationship(back_populates="envios")


class EnvioLembrete(Base):
    """Cada tentativa de mandar o convite do evento ("Convite - Padrinhos").

    O convite e por padrinho E por dia: quem tem criancas no sabado e no
    domingo recebe dois. Sai pelo BotConversa (servicos/botconversa.py), do
    numero do apadrinhamento online, e leva a imagem com os cartoes das
    criancas daquele dia.

    Uma linha por TENTATIVA, como em envios_cartao: o que falhou fica, para se
    saber quem ficou sem receber e por que. `teste` marca o envio que foi para o
    numero de quem testou, e nao para o padrinho: ele nao conta como enviado.
    """

    __tablename__ = "envios_lembrete"
    __table_args__ = (
        CheckConstraint(
            "status IN ('enviado', 'falhou')", name="ck_envios_lembrete_status"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    padrinho_id: Mapped[int] = mapped_column(
        ForeignKey("padrinhos.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dia_evento_id: Mapped[int] = mapped_column(
        ForeignKey("dias_evento.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Para onde foi, copiado no envio (no teste, o numero de quem testou).
    telefone: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False)
    erro: Mapped[str | None] = mapped_column(Text)
    # Id do contato no BotConversa.
    contato_id: Mapped[str | None] = mapped_column(String(40))
    teste: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))

    criado_em: Mapped[CriadoEm]
    enviado_por: Mapped[int | None] = mapped_column(
        ForeignKey("usuarios.id", ondelete="SET NULL")
    )
