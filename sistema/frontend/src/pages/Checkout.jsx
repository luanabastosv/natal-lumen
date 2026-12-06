import { useCallback, useEffect, useMemo, useState } from "react";
import Rabisco from "../components/core/Rabisco.jsx";
import { Entrada } from "../components/core/Campo.jsx";
import Mensagem from "../components/feedback/Mensagem.jsx";
import { useSessao } from "../contexts/useSessao.js";
import {
  checkoutAberto,
  desfazerCheckout,
  fazerCheckout,
  listaDoCheckout,
} from "../services/logistica.js";
import { MenuCheckout } from "../components/core/icones.jsx";
import Estrelinhas from "../components/feedback/Estrelinhas.jsx";
import AbasInstituicoes from "../components/dados/AbasInstituicoes.jsx";
import EtiquetaDia from "../components/core/EtiquetaDia.jsx";
import { diaDaLista } from "../components/dados/diaDaLista.js";
import TravaDaCoordenacao from "../components/dados/TravaDaCoordenacao.jsx";
import { TODAS, linhasDaAba } from "../components/dados/filtroDaAba.js";
import { formatarData } from "../utils/dinheiro.js";

/** A volta para casa: a monitoria confere, uma a uma, que cada crianca que
 *  fez check-in esta indo embora. Um botao so — toda crianca que chegou tem
 *  de voltar. Mesmo alcance do check-in: o monitor ve a turma dele. */
export default function Checkout() {
  const { usuario, vinculoAtivo, edicaoAtiva } = useSessao();
  const daEdicaoInteira = Boolean(usuario?.admin_geral) || !Array.isArray(vinculoAtivo?.instituicoes);

  const [situacao, definirSituacao] = useState(null);
  const [erroSituacao, definirErroSituacao] = useState("");

  useEffect(() => {
    if (!edicaoAtiva) return;
    let vivo = true;
    checkoutAberto(edicaoAtiva)
      .then((s) => {
        if (!vivo) return;
        definirSituacao(s);
        definirErroSituacao("");
      })
      .catch((e) => vivo && definirErroSituacao(e.message));
    return () => {
      vivo = false;
    };
  }, [edicaoAtiva]);

  let conteudo;
  if (erroSituacao) conteudo = <Mensagem tipo="erro">{erroSituacao}</Mensagem>;
  else if (situacao === null) conteudo = <Estrelinhas />;
  else if (!situacao.aberto) conteudo = <CheckoutFechado situacao={situacao} />;
  else conteudo = <CheckoutPorLista comBusca={daEdicaoInteira} />;

  return (
    <div>
      <div className="pagina__eyebrow">Dia do evento</div>
      <h1 className="pagina__titulo">Check-out</h1>
      <Rabisco className="pagina__onda" />
      <p className="pagina__lede">
        Toque quando a criança estiver indo para casa. Aparecem só as que fizeram check-in.
      </p>

      {conteudo}
    </div>
  );
}

function CheckoutFechado({ situacao }) {
  const { dias, hoje, abre_as: abreAs } = situacao;
  const hojeEDia = dias.some((d) => d.data === hoje);
  const proximos = dias.filter((d) => d.data > hoje);
  const rotulo = (d) =>
    d.descricao ? `${d.descricao} (${formatarData(d.data)})` : formatarData(d.data);

  let texto;
  if (hojeEDia) texto = `Ele abre hoje, às ${abreAs}.`;
  else if (dias.length === 0)
    texto = "Esta edição ainda não tem dias do evento cadastrados. Fale com a coordenação.";
  else if (proximos.length === 0) texto = "Os dias do evento desta edição já passaram.";
  else texto = `Ele abre no dia do evento, às ${abreAs}: ${proximos.map(rotulo).join(", ")}.`;

  return (
    <div className="painel">
      <h2 className="painel__titulo">O check-out ainda não abriu</h2>
      <p style={{ margin: 0 }}>{texto}</p>
    </div>
  );
}

function CheckoutPorLista({ comBusca = false }) {
  const { edicaoAtiva, vinculoAtivo } = useSessao();

  const [linhas, definirLinhas] = useState(null);
  const [erro, definirErro] = useState("");
  const [busca, definirBusca] = useState("");
  // A aba da instituicao: so existe quando a lista tem mais de uma.
  const [aba, definirAba] = useState(TODAS);
  // A coordenacao (quem ve a edicao inteira) abre com os botoes travados:
  // quem marca e o monitor. "Editar" destrava. Ver TravaDaCoordenacao.
  const [travado, definirTravado] = useState(comBusca);
  const [enviando, definirEnviando] = useState(() => new Set());
  const [errosLinha, definirErrosLinha] = useState({});

  const carregar = useCallback(async () => {
    if (!edicaoAtiva) return;
    try {
      definirLinhas(await listaDoCheckout(edicaoAtiva));
      definirErro("");
    } catch (e) {
      definirErro(e.message);
    }
  }, [edicaoAtiva]);

  useEffect(() => {
    // eslint-disable-next-line react/set-state-in-effect
    carregar();
  }, [carregar]);

  // Como no check-in: o colega pode ter marcado do celular dele.
  useEffect(() => {
    function aoVoltar() {
      if (document.visibilityState === "visible") carregar();
    }
    document.addEventListener("visibilitychange", aoVoltar);
    return () => document.removeEventListener("visibilitychange", aoVoltar);
  }, [carregar]);

  async function trocar(linha, acao) {
    definirEnviando((s) => new Set(s).add(linha.crianca_id));
    definirErrosLinha((er) => {
      const resto = { ...er };
      delete resto[linha.crianca_id];
      return resto;
    });
    try {
      const atual = await acao(linha.crianca_id, Number(edicaoAtiva));
      definirLinhas((ls) =>
        ls.map((l) => (l.crianca_id === linha.crianca_id ? { ...l, saida_em: atual.saida_em } : l)),
      );
    } catch (e) {
      definirErrosLinha((er) => ({ ...er, [linha.crianca_id]: e.message }));
    } finally {
      definirEnviando((s) => {
        const novo = new Set(s);
        novo.delete(linha.crianca_id);
        return novo;
      });
    }
  }

  const variasInstituicoes = useMemo(
    () => new Set((linhas ?? []).map((l) => l.instituicao_id)).size > 1,
    [linhas],
  );

  const daAba = useMemo(() => linhasDaAba(linhas ?? [], aba), [linhas, aba]);

  const visiveis = useMemo(() => {
    const termo = busca.trim().toLowerCase();
    if (!termo) return daAba;
    return daAba.filter(
      (l) => l.nome.toLowerCase().includes(termo) || l.codigo.toLowerCase().includes(termo),
    );
  }, [daAba, busca]);

  if (vinculoAtivo?.instituicoes?.length === 0) {
    return (
      <Mensagem tipo="aviso">
        Nenhuma instituição foi atribuída a você nesta edição ainda. Fale com a coordenação.
      </Mensagem>
    );
  }

  if (linhas === null) {
    return erro ? <Mensagem tipo="erro">{erro}</Mensagem> : <Estrelinhas />;
  }

  // A conta acompanha a aba: na aba de uma instituicao, so as dela.
  const diaDoTopo = diaDaLista(daAba);
  const sairam = daAba.filter((l) => l.saida_em).length;

  return (
    <>
      <Mensagem tipo="erro">{erro}</Mensagem>

      {comBusca && (
        <TravaDaCoordenacao travado={travado} definirTravado={definirTravado} oQue="check-out" />
      )}

      <AbasInstituicoes
        linhas={linhas}
        aba={aba}
        definirAba={definirAba}
        contar={(ls) => `${ls.filter((l) => l.saida_em).length} de ${ls.length} saíram`}
        reiniciarEm={edicaoAtiva}
      />

      <div className="checkin-lista__topo">
        <p className="checkin-lista__contagem">
          {diaDoTopo && (
            <>
              <EtiquetaDia data={diaDoTopo.data} descricao={diaDoTopo.descricao} />{" "}
            </>
          )}
          <strong>{sairam}</strong> de {daAba.length}{" "}
          {sairam === 1 ? "foi para casa" : "foram para casa"} · faltam{" "}
          <strong>{daAba.length - sairam}</strong>
        </p>
        {comBusca && (
          <Entrada
            rotulo="Buscar"
            tipo="search"
            value={busca}
            onChange={(e) => definirBusca(e.target.value)}
            placeholder="Nome ou código"
          />
        )}
      </div>

      <div className="tabela-rolagem">
        <table className={`tabela checkin-lista checkin-lista--saida ${travado ? "checkin-lista--travada" : ""}`.trim()}>
          <thead>
            <tr>
              <th className="checkin-lista__coluna-codigo">Código</th>
              <th>Nome</th>
              <th className="checkin-lista__coluna-acao">Saída</th>
            </tr>
          </thead>
          <tbody>
            {visiveis.map((l) => {
              const ocupado = enviando.has(l.crianca_id);
              return (
                <tr key={l.crianca_id}>
                  <td>{l.codigo}</td>
                  <td>
                    {l.nome}
                    {variasInstituicoes && aba === TODAS && <span className="campo__dica">{l.instituicao}</span>}
                    {errosLinha[l.crianca_id] && (
                      <span className="campo__erro">{errosLinha[l.crianca_id]}</span>
                    )}
                  </td>
                  <td className="checkin-lista__coluna-acao">
                    {l.saida_em ? (
                      <span className="checkin-lista__feito">
                        <span
                          className="checkin-lista__botao checkin-lista__botao--feito checkin-lista__botao--largo"
                          role="img"
                          aria-label={`${l.nome}: foi para casa às ${formatarHora(l.saida_em)}`}
                        >
                          <MenuCheckout t={16} />
                          <span className="checkin-lista__rotulo">{formatarHora(l.saida_em)}</span>
                        </span>
                        {!travado && (
                          <button
                            type="button"
                            className="checkin-lista__desfazer"
                            disabled={ocupado}
                            onClick={() => trocar(l, desfazerCheckout)}
                            aria-label={`Desfazer a saída de ${l.nome}`}
                          >
                            {ocupado ? "..." : "desfazer"}
                          </button>
                        )}
                      </span>
                    ) : (
                      <button
                        type="button"
                        className="checkin-lista__botao checkin-lista__botao--largo"
                        aria-label={`${l.nome} foi para casa`}
                        aria-busy={ocupado || undefined}
                        disabled={ocupado || !edicaoAtiva || travado}
                        onClick={() => trocar(l, fazerCheckout)}
                      >
                        {ocupado ? (
                          <Estrelinhas tamanho={13} />
                        ) : (
                          <>
                            <MenuCheckout t={18} />
                            <span className="checkin-lista__rotulo">Foi para casa</span>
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
                <td colSpan={3} className="campo__dica">
                  {linhas.length === 0
                    ? "Nenhuma criança fez check-in ainda."
                    : "Nenhuma criança com esse nome ou código."}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </>
  );
}

function formatarHora(iso) {
  return new Date(iso).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
}
