import { useEffect, useMemo, useState } from "react";
import FaixaDeAbas from "../components/core/FaixaDeAbas.jsx";
import { ChevronDireita } from "../components/core/icones.jsx";
import Rabisco from "../components/core/Rabisco.jsx";
import { rotuloDoPerfil } from "../components/dados/perfis.js";
import Carregando from "../components/feedback/Carregando.jsx";
import EmptyState from "../components/feedback/EmptyState.jsx";
import Mensagem from "../components/feedback/Mensagem.jsx";
import Progresso from "../components/feedback/Progresso.jsx";
import { useSessao } from "../contexts/useSessao.js";
import {
  EVENTO_FEEDBACK_LIDO,
  listarFeedbacks,
  marcarFeedbacksLidos,
} from "../services/feedback.js";

const TODOS = "todos";

function quando(iso) {
  return new Intl.DateTimeFormat("pt-BR", {
    timeZone: "America/Fortaleza",
    day: "2-digit",
    month: "2-digit",
  }).format(new Date(iso));
}

/** Uma pessoa da lista: nome, equipe e data; clicar abre as duas respostas.
 *
 *  Fechada por padrao: com dezenas de respostas, a pagina inteira aberta era
 *  um paredao de texto. A lista mostra quem respondeu, e le-se uma por vez.
 *  Abrir marca como lida (some o "Novo" e desconta do numero no menu). */
function Resposta({ r, aberta, aoAlternar }) {
  const id = `feedback-${r.id}`;
  return (
    <li className={`feedback-linha ${aberta ? "feedback-linha--aberta" : ""}`}>
      <button
        type="button"
        className="feedback-linha__topo"
        aria-expanded={aberta}
        aria-controls={id}
        onClick={aoAlternar}
      >
        <span className="feedback-linha__quem">
          <span className="feedback-linha__nome">
            {r.nome}
            {!r.lido && <span className="etiqueta etiqueta--ok">Novo</span>}
          </span>
          <span className="feedback-linha__equipe">
            {rotuloDoPerfil(r.perfil)} · {quando(r.criado_em)}
          </span>
        </span>
        <span className="feedback-linha__ver">
          {aberta ? "Fechar" : "Ver"}
          <span className={`feedback-linha__seta ${aberta ? "feedback-linha__seta--aberta" : ""}`}>
            <ChevronDireita t={14} />
          </span>
        </span>
      </button>
      {aberta && (
        <div id={id} className="feedback-linha__corpo">
          <Trecho titulo="O que mais marcou" texto={r.gostou} />
          <Trecho titulo="Onde podemos melhorar" texto={r.melhorar} />
        </div>
      )}
    </li>
  );
}

function Trecho({ titulo, texto }) {
  return (
    <div className="feedback-linha__trecho">
      <h3 className="feedback-linha__pergunta">{titulo}</h3>
      {texto ? (
        <p className="feedback-linha__texto">{texto}</p>
      ) : (
        <p className="feedback-linha__texto feedback-linha__texto--vazio">Deixou em branco.</p>
      )}
    </div>
  );
}

/** O que a equipe contou quando o evento foi finalizado.
 *
 *  So a coordenacao geral e a administracao geral (o backend confere de novo).
 *  Em cima, quantos da equipe ja responderam; as abas separam por perfil; e
 *  embaixo a lista de quem respondeu, cada um fechado ate ser aberto. */
export default function FeedbackEquipe() {
  const { edicaoAtiva, edicao } = useSessao();
  const [dados, definirDados] = useState(null);
  const [erro, definirErro] = useState("");
  const [perfil, definirPerfil] = useState(TODOS);
  const [aberta, definirAberta] = useState(null);

  function alternar(r) {
    const abrindo = aberta !== r.id;
    definirAberta(abrindo ? r.id : null);
    if (!abrindo || r.lido) return;
    // Marca na hora, sem esperar o servidor: quem abriu ja leu.
    definirDados((d) => ({
      ...d,
      respostas: d.respostas.map((x) => (x.id === r.id ? { ...x, lido: true } : x)),
    }));
    marcarFeedbacksLidos(edicaoAtiva, [r.id])
      .then((res) =>
        window.dispatchEvent(new CustomEvent(EVENTO_FEEDBACK_LIDO, { detail: res.nao_lidos })),
      )
      .catch(() => {});
  }

  useEffect(() => {
    if (!edicaoAtiva) return undefined;
    let vivo = true;
    listarFeedbacks(edicaoAtiva)
      .then((r) => vivo && definirDados(r))
      .catch((e) => vivo && definirErro(e.message));
    return () => {
      vivo = false;
    };
  }, [edicaoAtiva]);

  const respostas = useMemo(() => dados?.respostas ?? [], [dados]);
  const perfis = useMemo(() => {
    const contagem = new Map();
    for (const r of respostas) contagem.set(r.perfil, (contagem.get(r.perfil) ?? 0) + 1);
    return [...contagem.entries()].sort((a, b) =>
      rotuloDoPerfil(a[0]).localeCompare(rotuloDoPerfil(b[0])),
    );
  }, [respostas]);
  const visiveis = perfil === TODOS ? respostas : respostas.filter((r) => r.perfil === perfil);
  const novos = respostas.filter((r) => !r.lido).length;

  return (
    <div>
      <div className="pagina__cabecalho">
        <div className="pagina__texto">
          <div className="pagina__eyebrow">Coordenação</div>
          <h1 className="pagina__titulo">Feedback da equipe</h1>
          <Rabisco className="pagina__onda" />
          <p className="pagina__lede">
            O que mais marcou e onde podemos melhorar, nas palavras de quem esteve no
            {edicao ? ` Natal Lumen ${edicao.ano}` : " evento"}.
          </p>
        </div>
      </div>

      <Mensagem tipo="erro">{erro}</Mensagem>

      {!dados && !erro && <Carregando tela>Buscando as respostas...</Carregando>}

      {dados && respostas.length === 0 && (
        <EmptyState
          titulo="Nenhuma resposta ainda"
          corpo={
            edicao?.finalizada
              ? "As respostas aparecem aqui conforme a equipe entra no sistema e responde."
              : "O pedido de feedback aparece para a equipe quando a administração geral finaliza o evento."
          }
        />
      )}

      {respostas.length > 0 && (
        <>
          <div className="feedback-resumo">
            <Progresso rotulo="Já responderam" valor={respostas.length} de={dados.equipe} tom="cesta" />
          </div>

          {perfis.length > 1 && (
            <FaixaDeAbas reiniciarEm={edicaoAtiva}>
              {[[TODOS, respostas.length], ...perfis].map(([p, qtd]) => (
                <button
                  key={p}
                  type="button"
                  role="tab"
                  aria-selected={perfil === p}
                  className={`aba ${perfil === p ? "aba--ativa" : ""}`}
                  onClick={() => definirPerfil(p)}
                >
                  {p === TODOS ? "Todos" : rotuloDoPerfil(p)} ({qtd})
                </button>
              ))}
            </FaixaDeAbas>
          )}

          <section className="cartao feedback-lista">
            <div className="cartao__topo">
              <h2 className="cartao__titulo">Quem respondeu</h2>
              {novos > 0 && (
                <span className="feedback-lista__novos">
                  {novos} {novos === 1 ? "nova" : "novas"}
                </span>
              )}
            </div>
            <ul className="feedback-lista__itens">
              {visiveis.map((r) => (
                <Resposta
                  key={r.id}
                  r={r}
                  aberta={aberta === r.id}
                  aoAlternar={() => alternar(r)}
                />
              ))}
            </ul>
          </section>
        </>
      )}
    </div>
  );
}
