import { useCallback, useEffect, useMemo, useState } from "react";
import Rabisco from "../components/core/Rabisco.jsx";
import { Entrada } from "../components/core/Campo.jsx";
import FaixaDeAbas from "../components/core/FaixaDeAbas.jsx";
import { Visto } from "../components/core/icones.jsx";
import Mensagem from "../components/feedback/Mensagem.jsx";
import Estrelinhas from "../components/feedback/Estrelinhas.jsx";
import { useSessao } from "../contexts/useSessao.js";
import { desfazerRetirada, marcarRetirada, padrinhosSerFeliz } from "../services/serFeliz.js";

/** O Ser Feliz no evento: o padrinho chega, retira em maos os cartoes das
 *  criancas dele, e a equipe marca aqui. A lista e de TODOS os padrinhos da
 *  edicao; a busca acha pelo nome, pelo WhatsApp ou pela crianca. */
const ABAS = [
  { chave: "todos", nome: "Todos", filtro: () => true },
  { chave: "faltam", nome: "Faltam retirar", filtro: (p) => !p.cartao_retirado_em },
  { chave: "retiraram", nome: "Já retiraram", filtro: (p) => Boolean(p.cartao_retirado_em) },
];

const soDigitos = (s) => (s ?? "").replace(/\D/g, "");

export default function SerFeliz() {
  const { edicaoAtiva } = useSessao();

  const [linhas, definirLinhas] = useState(null);
  const [erro, definirErro] = useState("");
  const [busca, definirBusca] = useState("");
  const [aba, definirAba] = useState("todos");
  const [enviando, definirEnviando] = useState(() => new Set());
  const [errosLinha, definirErrosLinha] = useState({});

  const carregar = useCallback(async () => {
    if (!edicaoAtiva) return;
    try {
      definirLinhas(await padrinhosSerFeliz(edicaoAtiva));
      definirErro("");
    } catch (e) {
      definirErro(e.message);
    }
  }, [edicaoAtiva]);

  useEffect(() => {
    // eslint-disable-next-line react/set-state-in-effect
    carregar();
  }, [carregar]);

  // Mais de um celular na mesa: ao voltar para a aba, traz o que o colega marcou.
  useEffect(() => {
    function aoVoltar() {
      if (document.visibilityState === "visible") carregar();
    }
    document.addEventListener("visibilitychange", aoVoltar);
    return () => document.removeEventListener("visibilitychange", aoVoltar);
  }, [carregar]);

  async function trocar(linha, acao) {
    const id = linha.padrinho_id;
    definirEnviando((s) => new Set(s).add(id));
    definirErrosLinha((er) => {
      const resto = { ...er };
      delete resto[id];
      return resto;
    });
    try {
      const atual = await acao(id, Number(edicaoAtiva));
      definirLinhas((ls) => ls.map((l) => (l.padrinho_id === id ? atual : l)));
    } catch (e) {
      definirErrosLinha((er) => ({ ...er, [id]: e.message }));
    } finally {
      definirEnviando((s) => {
        const novo = new Set(s);
        novo.delete(id);
        return novo;
      });
    }
  }

  const daAba = useMemo(() => {
    const { filtro } = ABAS.find((a) => a.chave === aba);
    return (linhas ?? []).filter(filtro);
  }, [linhas, aba]);

  const visiveis = useMemo(() => {
    const termo = busca.trim().toLowerCase();
    if (!termo) return daAba;
    const digitos = soDigitos(termo);
    return daAba.filter(
      (p) =>
        p.nome.toLowerCase().includes(termo) ||
        (digitos.length >= 3 && soDigitos(p.whatsapp).includes(digitos)) ||
        p.criancas.some(
          (c) => c.nome.toLowerCase().includes(termo) || c.codigo.toLowerCase().includes(termo),
        ),
    );
  }, [daAba, busca]);

  const cabecalho = (
    <>
      <div className="pagina__eyebrow">Dia do evento</div>
      <h1 className="pagina__titulo">Ser Feliz</h1>
      <Rabisco className="pagina__onda" />
      <p className="pagina__lede">
        Toque quando o padrinho retirar os cartões das crianças dele. Busque pelo nome do
        padrinho, pelo WhatsApp ou pela criança.
      </p>
    </>
  );

  if (linhas === null) {
    return (
      <div>
        {cabecalho}
        {erro ? <Mensagem tipo="erro">{erro}</Mensagem> : <Estrelinhas />}
      </div>
    );
  }

  const retiraram = linhas.filter((l) => l.cartao_retirado_em).length;

  return (
    <div>
      {cabecalho}
      <Mensagem tipo="erro">{erro}</Mensagem>

      <FaixaDeAbas reiniciarEm={edicaoAtiva}>
        {ABAS.map((a) => {
          const ativa = aba === a.chave;
          return (
            <button
              key={a.chave}
              type="button"
              role="tab"
              aria-selected={ativa}
              className={`aba ${ativa ? "aba--ativa" : ""}`}
              onClick={() => definirAba(a.chave)}
            >
              <span>{a.nome}</span>
              <span className="aba__contagem">{linhas.filter(a.filtro).length}</span>
            </button>
          );
        })}
      </FaixaDeAbas>

      <div className="checkin-lista__topo">
        <p className="checkin-lista__contagem">
          <strong>{retiraram}</strong> de {linhas.length}{" "}
          {retiraram === 1 ? "padrinho retirou" : "padrinhos retiraram"} · faltam{" "}
          <strong>{linhas.length - retiraram}</strong>
        </p>
        <Entrada
          rotulo="Buscar"
          tipo="search"
          value={busca}
          onChange={(e) => definirBusca(e.target.value)}
          placeholder="Padrinho, WhatsApp ou criança"
        />
      </div>

      <div className="tabela-rolagem">
        <table className="tabela checkin-lista checkin-lista--saida checkin-lista--ser-feliz">
          <thead>
            <tr>
              <th>Padrinho e crianças</th>
              <th className="checkin-lista__coluna-acao">Cartão</th>
            </tr>
          </thead>
          <tbody>
            {visiveis.map((p) => {
              const ocupado = enviando.has(p.padrinho_id);
              return (
                <tr key={p.padrinho_id}>
                  <td>
                    <strong>{p.nome}</strong>
                    {p.whatsapp && <span className="campo__dica">{p.whatsapp}</span>}
                    {p.criancas.length === 0 ? (
                      <span className="campo__dica">Sem criança apadrinhada</span>
                    ) : (
                      <ul className="ser-feliz__criancas">
                        {p.criancas.map((c) => (
                          <li key={`${c.crianca_id}-${c.tipo}`}>
                            <span className="ser-feliz__codigo">{c.codigo}</span> {c.nome}
                            <span className="ser-feliz__tipo"> · {c.tipo} · {c.instituicao}</span>
                          </li>
                        ))}
                      </ul>
                    )}
                    {errosLinha[p.padrinho_id] && (
                      <span className="campo__erro">{errosLinha[p.padrinho_id]}</span>
                    )}
                  </td>
                  <td className="checkin-lista__coluna-acao">
                    {p.cartao_retirado_em ? (
                      <span className="checkin-lista__feito">
                        <span
                          className="checkin-lista__botao checkin-lista__botao--feito checkin-lista__botao--largo"
                          role="img"
                          aria-label={`${p.nome} retirou às ${formatarHora(p.cartao_retirado_em)}`}
                          title={
                            p.cartao_retirado_por_nome
                              ? `Marcado por ${p.cartao_retirado_por_nome}`
                              : undefined
                          }
                        >
                          <Visto t={16} />
                          <span className="checkin-lista__rotulo">
                            {formatarHora(p.cartao_retirado_em)}
                          </span>
                        </span>
                        <button
                          type="button"
                          className="checkin-lista__desfazer"
                          disabled={ocupado}
                          onClick={() => trocar(p, desfazerRetirada)}
                          aria-label={`Desfazer a retirada de ${p.nome}`}
                        >
                          {ocupado ? "..." : "desfazer"}
                        </button>
                      </span>
                    ) : (
                      <button
                        type="button"
                        className="checkin-lista__botao checkin-lista__botao--largo"
                        aria-label={`${p.nome} retirou o cartão`}
                        aria-busy={ocupado || undefined}
                        disabled={ocupado || !edicaoAtiva}
                        onClick={() => trocar(p, marcarRetirada)}
                      >
                        {ocupado ? (
                          <Estrelinhas tamanho={13} />
                        ) : (
                          <>
                            <Visto t={18} />
                            <span className="checkin-lista__rotulo">Retirou</span>
                          </>
                        )}
                      </button>
                    )}
                  </td>
                </tr>
              );
            })}
            {visiveis.length === 0 && (
              <tr>
                <td colSpan={2} className="campo__dica">
                  {linhas.length === 0
                    ? "Nenhum padrinho cadastrado nesta edição."
                    : busca.trim()
                      ? "Nenhum padrinho com essa busca."
                      : "Nenhum padrinho nesta aba."}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function formatarHora(iso) {
  return new Date(iso).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
}
