import { useEffect, useState } from "react";
import Button from "../core/Button.jsx";
import Confete from "./Confete.jsx";
import Modal from "./Modal.jsx";
import { useSessao } from "../../contexts/useSessao.js";
import { buscarMarcos } from "../../services/painel.js";
import { simulaCesta100 } from "../../utils/simulacao.js";

/** O modal que comemora os 100% do apadrinhamento de cesta, e chama para a
 * proxima meta: os 100% da festa.
 *
 * Mora no layout, como o convite de oracao: aparece para todo perfil, por
 * onde a pessoa entrar. Uma vez por pessoa e por edicao, lembrado pelo
 * navegador (a mesma escolha do convite de oracao, com a mesma consequencia:
 * no celular e no computador aparece uma vez em cada).
 *
 * `aoDecidir(true|false)` avisa o layout se o modal vai aparecer: quando
 * aparece, o convite de oracao daquela visita fica de fora, para nao abrir
 * uma janela por cima da outra.
 */

const CHAVE = "nl_cesta100";

function jaViu(usuarioId, edicaoId) {
  try {
    return localStorage.getItem(`${CHAVE}_${edicaoId}_${usuarioId}`) === "1";
  } catch {
    return false;
  }
}

function marcarComoVisto(usuarioId, edicaoId) {
  try {
    localStorage.setItem(`${CHAVE}_${edicaoId}_${usuarioId}`, "1");
  } catch {
    // sem problema: vale so para esta visita
  }
}

export default function ComemoracaoCesta({ aoDecidir }) {
  const { usuario, edicaoAtiva } = useSessao();
  const [criancas, definirCriancas] = useState(null);
  const [aberto, definirAberto] = useState(false);

  useEffect(() => {
    if (!usuario || !edicaoAtiva) {
      aoDecidir(false);
      return undefined;
    }
    const simulando = simulaCesta100();
    if (!simulando && jaViu(usuario.id, edicaoAtiva)) {
      aoDecidir(false);
      return undefined;
    }
    let vivo = true;
    buscarMarcos(edicaoAtiva)
      .then((m) => {
        if (!vivo) return;
        if (simulando || m?.cesta_completa) {
          // Marcado ao aparecer: recarregar a pagina nao traz de volta.
          if (!simulando) marcarComoVisto(usuario.id, edicaoAtiva);
          definirCriancas(m?.criancas ?? null);
          definirAberto(true);
          aoDecidir(true);
        } else {
          aoDecidir(false);
        }
      })
      .catch(() => vivo && aoDecidir(false));
    return () => {
      vivo = false;
    };
  }, [usuario, edicaoAtiva, aoDecidir]);

  if (!aberto) return null;

  const primeiroNome = usuario.nome.trim().split(" ")[0];
  const fechar = () => definirAberto(false);

  return (
    <Modal
      titulo="100% do apadrinhamento de cesta"
      cabecalho={false}
      aoFechar={fechar}
      rodape={
        <Button larguraTotal onClick={fechar}>
          Uhuul! 🎉
        </Button>
      }
    >
      <div className="comemoracao">
        <Confete pecas={30} className="confete--modal" />
        <img src="/acesso/images/mascote-pulo.png" alt="" className="comemoracao__mascote" />
        <p className="comemoracao__olho">{primeiroNome}, que alegria!</p>
        <h2 className="comemoracao__titulo">
          Chegamos aos <span className="comemoracao__numero">100%</span>
          <br />
          do apadrinhamento de cesta!
        </h2>
        <p className="comemoracao__texto">
          {criancas
            ? `Graças à sua ajuda, todas as ${criancas.toLocaleString("pt-BR")} crianças já têm um padrinho de cesta.`
            : "Graças à sua ajuda, todas as crianças já têm um padrinho de cesta."}
        </p>
        <p className="comemoracao__frase">
          Vamos juntos agora buscar os 100% no apadrinhamento da festa! 💙
        </p>
      </div>
    </Modal>
  );
}
