import { useEffect, useMemo, useState } from "react";
import FaixaDeAbas from "../components/core/FaixaDeAbas.jsx";
import Rabisco from "../components/core/Rabisco.jsx";
import { rotuloDoPerfil } from "../components/dados/perfis.js";
import Carregando from "../components/feedback/Carregando.jsx";
import EmptyState from "../components/feedback/EmptyState.jsx";
import Mensagem from "../components/feedback/Mensagem.jsx";
import Progresso from "../components/feedback/Progresso.jsx";
import { useSessao } from "../contexts/useSessao.js";
import { listarFeedbacks } from "../services/feedback.js";

const TODOS = "todos";

function quando(iso) {
  return new Intl.DateTimeFormat("pt-BR", {
    timeZone: "America/Fortaleza",
    day: "2-digit",
    month: "2-digit",
  }).format(new Date(iso));
}

/** Uma das duas perguntas, com as respostas que ela recebeu.
 *
 *  A leitura e por PERGUNTA, e nao por pessoa: quem coordena quer saber o que
 *  deu certo e o que precisa mudar, e as respostas de cada um lado a lado,
 *  misturadas, obrigavam a ler tudo duas vezes. Quem disse vem embaixo, miudo. */
function Coluna({ titulo, tom, respostas, campo }) {
  const comTexto = respostas.filter((r) => r[campo]);
  return (
    <section className={`cartao feedback-coluna feedback-coluna--${tom}`}>
      <div className="cartao__topo">
        <h3 className="cartao__titulo">{titulo}</h3>
        <span className="feedback-coluna__qtd">{comTexto.length}</span>
      </div>
      {comTexto.length === 0 ? (
        <p className="cartao__lede">Ninguém respondeu esta ainda.</p>
      ) : (
        <ul className="feedback-coluna__lista">
          {comTexto.map((r) => (
            <li key={r.id} className="feedback-coluna__item">
              <p className="feedback-coluna__texto">{r[campo]}</p>
              <span className="feedback-coluna__autor">
                {r.nome} · {rotuloDoPerfil(r.perfil)} · {quando(r.criado_em)}
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

/** O que a equipe contou quando o evento foi finalizado.
 *
 *  So a coordenacao geral e a administracao geral (o backend confere de novo).
 *  Em cima, quantos da equipe ja responderam; as abas separam por perfil; e as
 *  duas perguntas ficam lado a lado. */
export default function FeedbackEquipe() {
  const { edicaoAtiva, edicao } = useSessao();
  const [dados, definirDados] = useState(null);
  const [erro, definirErro] = useState("");
  const [perfil, definirPerfil] = useState(TODOS);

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

          <div className="feedback-colunas">
            <Coluna titulo="O que mais marcou" tom="bem" respostas={visiveis} campo="gostou" />
            <Coluna
              titulo="Onde podemos melhorar"
              tom="melhorar"
              respostas={visiveis}
              campo="melhorar"
            />
          </div>
        </>
      )}
    </div>
  );
}
