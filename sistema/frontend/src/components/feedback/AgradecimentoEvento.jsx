import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import Button from "../core/Button.jsx";
import { Estrela } from "../core/icones.jsx";
import { AreaTexto } from "../core/Campo.jsx";
import Mensagem from "./Mensagem.jsx";
import Modal from "./Modal.jsx";
import { useNotificar } from "../../contexts/useNotificar.js";
import { useSessao } from "../../contexts/useSessao.js";
import { meuFeedback, responderFeedback } from "../../services/feedback.js";

/** O agradecimento e o feedback de quando o evento termina.
 *
 * Aparece no painel da equipe depois que a administracao geral finaliza a
 * edicao, ate a pessoa responder. Duas perguntas abertas: o que mais marcou
 * e onde podemos melhorar (basta uma). "Responder depois" fecha a janela e
 * deixa no banner do painel o botao "Deixar meu feedback", ate ela responder;
 * na proxima visita a janela abre sozinha de novo. A coordenacao
 * geral e a administracao nao respondem: sao elas que leem.
 *
 * O texto fala como a comunidade fala: agradece, abencoa e lembra para que
 * tudo isso existe.
 */

const CHAVE = "nl_feedback_depois";

/** O rotulo de cada pergunta, com uma estrelinha amarela na frente. */
function Pergunta({ children }) {
  return (
    <span className="agradecimento__pergunta">
      <span className="agradecimento__estrela" aria-hidden="true">
        <Estrela t={14} />
      </span>
      {children}
    </span>
  );
}

function adiouNestaVisita(chave) {
  try {
    return sessionStorage.getItem(chave) === "1";
  } catch {
    return false;
  }
}

export default function AgradecimentoEvento({ larguraTotal = false }) {
  const { usuario, edicaoAtiva, edicao } = useSessao();
  const notificar = useNotificar();
  const chave = `${CHAVE}_${usuario?.id}_${edicaoAtiva}`;
  // `pendente`: o servidor pede a resposta. `aberto`: a janela esta na tela.
  const [pendente, definirPendente] = useState(false);
  const [aberto, definirAberto] = useState(false);
  const [gostou, definirGostou] = useState("");
  const [melhorar, definirMelhorar] = useState("");
  const [tentou, definirTentou] = useState(false);
  const [enviando, definirEnviando] = useState(false);
  const [erro, definirErro] = useState("");

  useEffect(() => {
    if (!usuario || !edicaoAtiva) return undefined;
    let vivo = true;
    meuFeedback(edicaoAtiva)
      .then((r) => {
        if (!vivo) return;
        definirPendente(Boolean(r.pedir));
        // Abre sozinha, a nao ser que ela ja tenha dito "depois" nesta visita.
        definirAberto(Boolean(r.pedir) && !adiouNestaVisita(chave));
      })
      // Um pedido de feedback que nao carregou nao atrapalha ninguem.
      .catch(() => {});
    return () => {
      vivo = false;
    };
  }, [usuario, edicaoAtiva, chave]);

  if (!pendente) return null;

  const vazio = !gostou.trim() && !melhorar.trim();
  const primeiroNome = (usuario?.nome ?? "").trim().split(/\s+/)[0];

  function depois() {
    try {
      sessionStorage.setItem(chave, "1");
    } catch {
      // sem problema: a janela so volta se a pagina recarregar
    }
    definirAberto(false);
  }

  async function enviar(e) {
    e?.preventDefault();
    definirTentou(true);
    definirErro("");
    if (vazio || enviando) return;
    definirEnviando(true);
    try {
      await responderFeedback(edicaoAtiva, { gostou, melhorar });
      definirAberto(false);
      definirPendente(false);
      notificar("Muito obrigada! Deus te abençoe.");
    } catch (err) {
      definirErro(err.message);
    } finally {
      definirEnviando(false);
    }
  }

  // O botao fica no banner do painel; a janela vai para o body, para nao
  // ficar presa dentro do banner.
  const botao = !aberto && (
    <div className="abertura__cta">
      <Button larguraTotal={larguraTotal} onClick={() => definirAberto(true)}>
        Deixar meu feedback
      </Button>
    </div>
  );
  if (!aberto) return botao;

  return createPortal(
    <Modal
      titulo={primeiroNome ? `Muito obrigada, ${primeiroNome}!` : "Muito obrigada!"}
      rotulo={edicao ? `Natal Lumen ${edicao.ano}` : undefined}
      aoFechar={depois}
      tamanho="largo"
      rodape={
        <div className="barra-acoes barra-acoes--pontas">
          <Button variant="ghost" onClick={depois}>
            Responder depois
          </Button>
          <Button onClick={enviar} carregando={enviando}>
            Enviar
          </Button>
        </div>
      }
    >
      <form className="agradecimento" onSubmit={enviar}>
        <p className="agradecimento__texto">
          Cada sorriso deste Natal tem <strong>o seu sim</strong>, <strong>a sua comunhão</strong>{" "}
          e <strong>o seu carinho</strong>. <strong>Que Deus te abençoe!</strong> Conta para a
          gente como foi, para seguirmos <strong>sendo felizes fazendo o outro feliz</strong>.
        </p>

        <div className="agradecimento__par">
          <AreaTexto
            rotulo={<Pergunta>O que mais te marcou este ano?</Pergunta>}
            placeholder="Um momento, um encontro, algo que tocou seu coração... ou uma das novidades deste ano: o sistema, o credenciamento pelo QR Code..."
            linhas={5}
            value={gostou}
            maxLength={2000}
            onChange={(e) => definirGostou(e.target.value)}
          />
          <AreaTexto
            rotulo={<Pergunta>Onde podemos melhorar?</Pergunta>}
            placeholder="Como podemos evangelizar mais? Alcançar mais padrinhos? Chegar a mais crianças? O que foi difícil, o que faltou, uma ideia para o próximo..."
            linhas={5}
            value={melhorar}
            maxLength={2000}
            onChange={(e) => definirMelhorar(e.target.value)}
          />
        </div>

        {tentou && vazio && (
          <Mensagem tipo="erro">Escreva ao menos uma das duas respostas para enviar.</Mensagem>
        )}
        <Mensagem tipo="erro">{erro}</Mensagem>
      </form>
    </Modal>,
    document.body,
  );
}
