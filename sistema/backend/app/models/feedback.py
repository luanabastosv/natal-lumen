"""O feedback da equipe depois do evento."""

from sqlalchemy import CheckConstraint, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.tipos import CriadoEm


class FeedbackEvento(Base):
    """O que cada pessoa da equipe achou da edicao, respondido na janela que
    aparece no painel quando a administracao finaliza o evento. Um por pessoa
    por edicao. So a coordenacao geral e a administracao leem."""

    __tablename__ = "feedbacks_evento"
    __table_args__ = (
        UniqueConstraint("edicao_id", "usuario_id", name="uq_feedbacks_evento_edicao_usuario"),
        # Duas perguntas abertas, e ao menos uma respondida.
        CheckConstraint(
            "gostou IS NOT NULL OR melhorar IS NOT NULL", name="ck_feedbacks_alguma_resposta"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    edicao_id: Mapped[int] = mapped_column(
        ForeignKey("edicoes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    usuario_id: Mapped[int] = mapped_column(
        ForeignKey("usuarios.id", ondelete="CASCADE"), nullable=False
    )
    # O perfil na hora da resposta: a coordenacao le "o que a monitoria achou".
    perfil: Mapped[str] = mapped_column(String(80), nullable=False)
    # "O que mais te marcou este ano?" e "Onde podemos melhorar?"
    gostou: Mapped[str | None] = mapped_column(Text)
    melhorar: Mapped[str | None] = mapped_column(Text)
    criado_em: Mapped[CriadoEm]


class FeedbackLido(Base):
    """Quem da coordenacao ja abriu cada resposta. O que falta abrir vira o
    numerozinho ao lado de "Feedback da equipe" no menu. Um por leitor: a
    coordenacao geral e a administracao leem cada uma no seu tempo."""

    __tablename__ = "feedbacks_lidos"

    feedback_id: Mapped[int] = mapped_column(
        ForeignKey("feedbacks_evento.id", ondelete="CASCADE"), primary_key=True
    )
    usuario_id: Mapped[int] = mapped_column(
        ForeignKey("usuarios.id", ondelete="CASCADE"), primary_key=True
    )
    lido_em: Mapped[CriadoEm]
