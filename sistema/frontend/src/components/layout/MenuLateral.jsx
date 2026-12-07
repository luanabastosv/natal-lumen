import { useEffect, useState } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { ChevronDireita } from "../core/icones.jsx";
import { useSessao } from "../../contexts/useSessao.js";
import { menuVisivel } from "./menu.js";
import { checkoutAberto } from "../../services/logistica.js";
import { EVENTO_FEEDBACK_LIDO, feedbacksNaoLidos } from "../../services/feedback.js";

function Destino({ item, aoNavegar, recolhida, sub = false, novos = 0 }) {
  const rotulo = sub ? (item.rotuloMenu ?? item.rotulo) : item.rotulo;
  const dica = novos ? `${rotulo} (${novos} ${novos === 1 ? "novo" : "novos"})` : rotulo;
  return (
    <NavLink
      to={item.para}
      onClick={aoNavegar}
      className={({ isActive }) =>
        `menu__item ${sub ? "menu__item--sub" : ""} ${isActive ? "menu__item--ativo" : ""}`
      }
      /* Na lateral recolhida o rotulo some, e a dica do mouse e o
         aria-label passam a dizer o nome do destino. */
      title={recolhida ? dica : undefined}
      aria-label={recolhida || novos ? dica : undefined}
    >
      {/* No grupo aberto o subitem vai sem icone, recuado: o icone e o do
          grupo. Recolhida, cada um precisa do seu — e so o que se ve. */}
      {item.Icone && (!sub || recolhida) && <item.Icone t={18} />}
      <span className="menu__rotulo">{rotulo}</span>
      {novos > 0 && (
        <span className="menu__novos" aria-hidden="true">
          {novos > 99 ? "99+" : novos}
        </span>
      )}
    </NavLink>
  );
}

/** Um grupo da lateral (Criancas, Configuracoes): abre e fecha, e nasce
 *  aberto quando a pagina atual e um dos destinos dele. */
function Grupo({ grupo, aoNavegar, recolhida }) {
  const { pathname } = useLocation();
  const dentro = grupo.itens.some((i) => pathname.startsWith(i.para));
  const [aberto, definirAberto] = useState(dentro);
  const [ultimoDentro, definirUltimoDentro] = useState(dentro);
  // Navegou para dentro do grupo por outro caminho (um link no painel): abre.
  if (dentro !== ultimoDentro) {
    definirUltimoDentro(dentro);
    if (dentro) definirAberto(true);
  }

  // Recolhida nao ha onde mostrar um titulo de grupo: os destinos aparecem
  // soltos, cada um com o seu icone.
  if (recolhida) {
    return grupo.itens.map((item) => (
      <Destino key={item.para} item={item} aoNavegar={aoNavegar} recolhida sub />
    ));
  }

  return (
    <div className="menu__grupo">
      <button
        type="button"
        className={`menu__item menu__grupo-titulo ${dentro && !aberto ? "menu__item--ativo" : ""}`}
        aria-expanded={aberto}
        onClick={() => definirAberto((a) => !a)}
      >
        <grupo.Icone t={18} />
        <span className="menu__rotulo">{grupo.grupo}</span>
        <span className={`menu__seta ${aberto ? "menu__seta--aberta" : ""}`} aria-hidden="true">
          <ChevronDireita t={14} />
        </span>
      </button>
      {aberto && (
        <div className="menu__subitens">
          {grupo.itens.map((item) => (
            <Destino key={item.para} item={item} aoNavegar={aoNavegar} recolhida={false} sub />
          ))}
        </div>
      )}
    </div>
  );
}

/** Se o checkout ja abriu, para o item aparecer no menu. Pergunta ao backend
 *  (que sabe os dias do evento e a hora) e, enquanto estiver fechado, de novo
 *  a cada 5 minutos: o menu fica aberto o dia todo e o item tem de surgir
 *  sozinho na hora. A administracao geral ve o item sempre e nao pergunta. */
function useCheckoutAberto(edicaoAtiva, perguntar) {
  const [aberto, definirAberto] = useState(false);
  useEffect(() => {
    if (!perguntar || !edicaoAtiva) return;
    let vivo = true;
    let espera;
    function conferir() {
      checkoutAberto(edicaoAtiva)
        .then((s) => {
          if (!vivo) return;
          definirAberto(s.aberto);
          if (!s.aberto) espera = setTimeout(conferir, 5 * 60 * 1000);
        })
        .catch(() => {
          if (vivo) espera = setTimeout(conferir, 5 * 60 * 1000);
        });
    }
    conferir();
    return () => {
      vivo = false;
      clearTimeout(espera);
    };
  }, [edicaoAtiva, perguntar]);
  return aberto;
}

/** Quantos feedbacks da equipe esta pessoa ainda nao abriu: o numero ao lado
 *  do item no menu. Confere ao entrar, a cada 2 minutos (as respostas chegam
 *  aos poucos, conforme a equipe entra no sistema) e na hora em que a tela de
 *  feedback marca algum como lido. */
function useFeedbacksNovos(edicaoAtiva, perguntar) {
  const [novos, definirNovos] = useState(0);
  useEffect(() => {
    if (!perguntar || !edicaoAtiva) return undefined;
    let vivo = true;
    function conferir() {
      feedbacksNaoLidos(edicaoAtiva)
        .then((r) => vivo && definirNovos(r.nao_lidos))
        .catch(() => {});
    }
    function aoLer(e) {
      if (typeof e.detail === "number") definirNovos(e.detail);
      else conferir();
    }
    conferir();
    const relogio = setInterval(conferir, 2 * 60 * 1000);
    window.addEventListener(EVENTO_FEEDBACK_LIDO, aoLer);
    return () => {
      vivo = false;
      clearInterval(relogio);
      window.removeEventListener(EVENTO_FEEDBACK_LIDO, aoLer);
    };
  }, [edicaoAtiva, perguntar]);
  return perguntar && edicaoAtiva ? novos : 0;
}

export default function MenuLateral({ aoNavegar, recolhida = false }) {
  const { pode, usuario, vinculoAtivo, edicaoAtiva, eventoFinalizado } = useSessao();
  const checkout = useCheckoutAberto(
    edicaoAtiva,
    pode("fazer_checkin") && !usuario?.admin_geral,
  );
  const entradas = menuVisivel(pode, {
    usuario,
    vinculoAtivo,
    checkoutAberto: checkout,
    eventoFinalizado,
  });
  const novosFeedbacks = useFeedbacksNovos(
    edicaoAtiva,
    entradas.some((e) => e.para === "/feedback"),
  );

  return (
    <nav className="menu" aria-label="Menu principal">
      {entradas.map((e) =>
        e.grupo ? (
          <Grupo key={e.grupo} grupo={e} aoNavegar={aoNavegar} recolhida={recolhida} />
        ) : (
          <Destino
            key={e.para}
            item={e}
            aoNavegar={aoNavegar}
            recolhida={recolhida}
            novos={e.para === "/feedback" ? novosFeedbacks : 0}
          />
        ),
      )}
    </nav>
  );
}
