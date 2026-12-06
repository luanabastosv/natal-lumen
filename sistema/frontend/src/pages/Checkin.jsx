import { useCallback, useEffect, useMemo, useState } from "react";
import Rabisco from "../components/core/Rabisco.jsx";
import Button from "../components/core/Button.jsx";
import { AreaTexto, Entrada } from "../components/core/Campo.jsx";
import Mensagem from "../components/feedback/Mensagem.jsx";
import Modal from "../components/feedback/Modal.jsx";
import { useSessao } from "../contexts/useSessao.js";
import {
  checkinAberto,
  desfazerCheckin,
  fazerCheckin,
  listaDoCheckin,
  marcarFalta,
} from "../services/logistica.js";
import { Visto, Xis } from "../components/core/icones.jsx";
import Estrelinhas from "../components/feedback/Estrelinhas.jsx";
import AbasInstituicoes from "../components/dados/AbasInstituicoes.jsx";
import EtiquetaDia from "../components/core/EtiquetaDia.jsx";
import { diaDaLista } from "../components/dados/diaDaLista.js";
import TravaDaCoordenacao from "../components/dados/TravaDaCoordenacao.jsx";
import { TODAS, linhasDaAba } from "../components/dados/filtroDaAba.js";
import { formatarData } from "../utils/dinheiro.js";

export default function Checkin() {
  const { usuario, vinculoAtivo, edicaoAtiva } = useSessao();

  // Uma tela so: a lista. Nao ha leitor de QR no evento — a tela da porta,
  // com o codigo do cracha, saiu. O monitor ve a turma das instituicoes dele;
  // quem alcanca a edicao inteira ve todas, com a busca por nome ou codigo,
  // porque mil nomes sem busca nao se percorrem. Quem separa os dois e o
  // alcance (`instituicoes` so vem preenchido para quem e filtrado por elas).
  const daEdicaoInteira = Boolean(usuario?.admin_geral) || !Array.isArray(vinculoAtivo?.instituicoes);

  // O check-in so abre nos dias do evento da edicao. Quem decide e o backend
  // (ele recusa o registro fora do dia); a tela so pergunta antes, para nao
  // mostrar uma lista que daria erro a cada toque.
  const [situacao, definirSituacao] = useState(null);
  const [erroSituacao, definirErroSituacao] = useState("");

  useEffect(() => {
    if (!edicaoAtiva) return;
    let vivo = true;
    checkinAberto(edicaoAtiva)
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
  else if (!situacao.aberto) conteudo = <CheckinFechado dias={situacao.dias} hoje={situacao.hoje} />;
  else conteudo = <CheckinPorLista comBusca={daEdicaoInteira} />;

  return (
    <div>
      {/* O mesmo cabecalho das outras telas, no mesmo lugar: sem a cena do
          onibus, que empurrava o conteudo e so existia aqui. */}
      <div className="pagina__eyebrow">Dia do evento</div>
      <h1 className="pagina__titulo">Check-in</h1>
      <Rabisco className="pagina__onda" />
      <p className="pagina__lede">
        Toque para confirmar a presença ou a falta de cada criança.
      </p>

      {conteudo}
    </div>
  );
}

/** Fora do dia do evento: diz quando o check-in abre. */
function CheckinFechado({ dias, hoje }) {
  const proximos = dias.filter((d) => d.data > hoje);
  const rotulo = (d) =>
    d.descricao ? `${d.descricao} (${formatarData(d.data)})` : formatarData(d.data);

  return (
    <div className="painel">
      <h2 className="painel__titulo">O check-in abre no dia do evento</h2>
      <p style={{ margin: 0 }}>
        {dias.length === 0
          ? "Esta edição ainda não tem dias do evento cadastrados. Fale com a coordenação."
          : proximos.length === 0
            ? "Os dias do evento desta edição já passaram."
            : `Ele fica disponível em: ${proximos.map(rotulo).join(", ")}.`}
      </p>
    </div>
  );
}

/** A lista do monitor: cada crianca com o botao de confirmar presenca. */
/** `comBusca`: o campo de busca por nome ou codigo. O monitor nao precisa —
 *  a turma dele cabe na tela, e ele confere de cima para baixo. Fica para a
 *  administracao, que ve a edicao inteira. */
function CheckinPorLista({ comBusca = false }) {
  const { edicaoAtiva, vinculoAtivo } = useSessao();

  const [linhas, definirLinhas] = useState(null);
  const [erro, definirErro] = useState("");
  const [busca, definirBusca] = useState("");
  // A aba da instituicao: so existe quando a lista tem mais de uma.
  const [aba, definirAba] = useState(TODAS);
  // A coordenacao (quem ve a edicao inteira) abre com os botoes travados:
  // quem marca e o monitor. "Editar" destrava. Ver TravaDaCoordenacao.
  const [travado, definirTravado] = useState(comBusca);
  // Por crianca, e nao um so para a tela: no onibus o monitor toca a fila
  // inteira sem esperar a resposta de cada um, e a rede ali e lenta.
  const [enviando, definirEnviando] = useState(() => new Set());
  const [errosLinha, definirErrosLinha] = useState({});

  const carregar = useCallback(async () => {
    if (!edicaoAtiva) return;
    try {
      definirLinhas(await listaDoCheckin(edicaoAtiva));
      definirErro("");
    } catch (e) {
      definirErro(e.message);
    }
  }, [edicaoAtiva]);

  useEffect(() => {
    // Buscar no servidor e justamente o que este efeito existe para fazer.
    // eslint-disable-next-line react/set-state-in-effect
    carregar();
  }, [carregar]);

  // Monitor costuma ir em dupla ou trio, cada um no seu celular. Ao voltar
  // para a tela (depois de trocar de app, ou de bloquear o celular), a lista
  // e buscada de novo para trazer o que o colega ja confirmou.
  useEffect(() => {
    function aoVoltar() {
      if (document.visibilityState === "visible") carregar();
    }
    document.addEventListener("visibilitychange", aoVoltar);
    return () => document.removeEventListener("visibilitychange", aoVoltar);
  }, [carregar]);

  async function confirmar(linha) {
    definirEnviando((s) => new Set(s).add(linha.crianca_id));
    definirErrosLinha((er) => {
      const resto = { ...er };
      delete resto[linha.crianca_id];
      return resto;
    });
    try {
      // Os avisos que o servidor devolve (dia errado, cartao faltando) nao
      // aparecem aqui: na lista o monitor so marca presente ou falta, e o
      // aviso embaixo de cada nome so empurrava a lista.
      const entrada = await fazerCheckin(linha.codigo, Number(edicaoAtiva));
      definirLinhas((ls) =>
        ls.map((l) =>
          l.crianca_id === linha.crianca_id
            ? { ...l, checkin_em: entrada.checkin_em, falta_em: null, falta_motivo: null }
            : l,
        ),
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

  /** Faltou ou desfazer: as duas devolvem a linha atualizada do servidor.
   *  Sem janela de confirmacao — o erro que isto corrige e um toque, e
   *  desfazer e refazer custam um toque cada. Devolve se deu certo. */
  async function trocar(linha, acao, ...extra) {
    definirEnviando((s) => new Set(s).add(linha.crianca_id));
    try {
      const atual = await acao(linha.crianca_id, Number(edicaoAtiva), ...extra);
      definirLinhas((ls) =>
        ls.map((l) =>
          l.crianca_id === linha.crianca_id
            ? {
                ...l,
                checkin_em: atual.checkin_em,
                falta_em: atual.falta_em,
                falta_motivo: atual.falta_motivo,
              }
            : l,
        ),
      );
      return true;
    } catch (e) {
      definirErrosLinha((er) => ({ ...er, [linha.crianca_id]: e.message }));
      return false;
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

  // A crianca com a janela do motivo da falta aberta.
  const [faltando, definirFaltando] = useState(null);
  const linhaFaltando = (linhas ?? []).find((l) => l.crianca_id === faltando) ?? null;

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
  const confirmadas = daAba.filter((l) => l.checkin_em).length;
  const faltas = daAba.filter((l) => l.falta_em).length;

  return (
    <>
      <Mensagem tipo="erro">{erro}</Mensagem>

      {comBusca && (
        <TravaDaCoordenacao travado={travado} definirTravado={definirTravado} oQue="check-in" />
      )}

      <AbasInstituicoes
        linhas={linhas}
        aba={aba}
        definirAba={definirAba}
        contar={(ls) => `${ls.filter((l) => l.checkin_em).length} de ${ls.length} presentes`}
        reiniciarEm={edicaoAtiva}
      />

      <div className="checkin-lista__topo">
        <p className="checkin-lista__contagem">
          {diaDoTopo && (
            <>
              <EtiquetaDia data={diaDoTopo.data} descricao={diaDoTopo.descricao} />{" "}
            </>
          )}
          <strong>{confirmadas}</strong> {confirmadas === 1 ? "presente" : "presentes"} ·{" "}
          <strong>{faltas}</strong> {faltas === 1 ? "falta" : "faltas"} · de {daAba.length}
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
        <table className={`tabela checkin-lista ${travado ? "checkin-lista--travada" : ""}`.trim()}>
          <thead>
            <tr>
              <th className="checkin-lista__coluna-codigo">Código</th>
              <th>Nome</th>
              <th className="checkin-lista__coluna-acao">Presença</th>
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
                    {/* Os cuidados (necessidade especial, alergia) nao
                        aparecem aqui de proposito: o check-in so precisa do
                        nome e dos dois botoes. */}
                    {variasInstituicoes && aba === TODAS && (
                      <span className="campo__dica">{l.instituicao}</span>
                    )}
                    {l.falta_em && l.falta_motivo && (
                      <span className="checkin-lista__motivo-falta" title={l.falta_motivo}>
                        Faltou: {l.falta_motivo}
                      </span>
                    )}
                    {errosLinha[l.crianca_id] && (
                      <span className="campo__erro">{errosLinha[l.crianca_id]}</span>
                    )}
                  </td>
                  {/* Quem desistiu nao vem na lista (o backend ja tira). */}
                  <td className="checkin-lista__coluna-acao">
                    {l.checkin_em || l.falta_em ? (
                      <span className="checkin-lista__feito">
                        {l.checkin_em ? (
                          <span
                            className="checkin-lista__botao checkin-lista__botao--feito"
                            role="img"
                            aria-label={`${l.nome}: presente desde ${formatarHora(l.checkin_em)}`}
                          >
                            <Visto t={16} />
                            <span className="checkin-lista__rotulo">{formatarHora(l.checkin_em)}</span>
                          </span>
                        ) : (
                          <span
                            className="checkin-lista__botao checkin-lista__botao--faltou"
                            role="img"
                            aria-label={`${l.nome}: faltou`}
                          >
                            <Xis t={16} />
                            <span className="checkin-lista__rotulo">Faltou</span>
                          </span>
                        )}
                        {/* Pequeno e embaixo, e nao no lugar do botao:
                            desfazer e o gesto raro, e nao pode estar onde o
                            dedo bate para marcar. */}
                        {!travado && (
                          <button
                            type="button"
                            className="checkin-lista__desfazer"
                            disabled={ocupado}
                            onClick={() => trocar(l, desfazerCheckin)}
                            aria-label={`Desfazer a marcação de ${l.nome}`}
                          >
                            {ocupado ? "..." : "desfazer"}
                          </button>
                        )}
                      </span>
                    ) : (
                      /* Duas respostas, lado a lado: o monitor fecha a turma
                         dele dizendo quem chegou E quem faltou. "Sem marcacao"
                         passa a ser so quem ainda nao foi conferido. */
                      <span className="checkin-lista__escolha">
                        <button
                          type="button"
                          className="checkin-lista__botao"
                          aria-label={`${l.nome} presente`}
                          aria-busy={ocupado || undefined}
                          disabled={ocupado || !edicaoAtiva || travado}
                          onClick={() => confirmar(l)}
                        >
                          {ocupado ? (
                            <Estrelinhas tamanho={13} />
                          ) : (
                            <>
                              <Visto t={18} />
                              <span className="checkin-lista__rotulo">Presente</span>
                            </>
                          )}
                        </button>
                        <button
                          type="button"
                          className="checkin-lista__botao checkin-lista__botao--falta"
                          aria-label={`${l.nome} faltou`}
                          disabled={ocupado || !edicaoAtiva || travado}
                          onClick={() => definirFaltando(l.crianca_id)}
                        >
                          <Xis t={18} />
                          <span className="checkin-lista__rotulo">Faltou</span>
                        </button>
                      </span>
                    )}
                  </td>
                </tr>
              );
            })}
            {visiveis.length === 0 && (
              <tr>
                <td colSpan={3} className="campo__dica">
                  {linhas.length === 0
                    ? "Nenhuma criança na sua instituição nesta edição."
                    : "Nenhuma criança com esse nome ou código."}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {/* O motivo da falta numa janela pequena: a lista nao muda de tamanho
          no celular. */}
      {linhaFaltando && (
        <MotivoDaFalta
          nome={linhaFaltando.nome}
          ocupado={enviando.has(linhaFaltando.crianca_id)}
          erro={errosLinha[linhaFaltando.crianca_id]}
          aoCancelar={() => definirFaltando(null)}
          aoSalvar={async (motivo) => {
            if (await trocar(linhaFaltando, marcarFalta, motivo)) definirFaltando(null);
          }}
        />
      )}
    </>
  );
}

function formatarHora(iso) {
  return new Date(iso).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
}

const MOTIVOS = ["Doente", "Viajou", "Sem transporte", "A família não deixou"];

/** O motivo da falta: obrigatorio, porque a estrutura ve na lista dos kits
 *  por que a caixa ficou na pilha. Os motivos comuns sao um toque; qualquer
 *  outro, se escreve. */
function MotivoDaFalta({ nome, ocupado, erro: erroServidor, aoCancelar, aoSalvar }) {
  const [motivo, definirMotivo] = useState("");
  const [tentou, definirTentou] = useState(false);
  const limpo = motivo.trim().replace(/\s+/g, " ");
  const erro = tentou && limpo.length < 3 ? "Escreva por que faltou." : "";

  function salvar(e) {
    e.preventDefault();
    definirTentou(true);
    if (limpo.length >= 3) aoSalvar(limpo);
  }

  return (
    <Modal rotulo={nome} titulo="Por que faltou?" aoFechar={aoCancelar}>
      <form className="checkin-motivo" onSubmit={salvar}>
        <div className="checkin-motivo__sugestoes" role="group" aria-label="Motivos comuns">
          {MOTIVOS.map((m) => (
            <button
              key={m}
              type="button"
              className={`chip ${limpo === m ? "chip--ativo" : ""}`}
              aria-pressed={limpo === m}
              onClick={() => definirMotivo(m)}
            >
              {m}
            </button>
          ))}
        </div>
        <AreaTexto
          rotulo="Motivo"
          placeholder="Toque num motivo ou escreva"
          linhas={2}
          maxLength={500}
          value={motivo}
          onChange={(e) => definirMotivo(e.target.value)}
          erro={erro || erroServidor}
          obrigatorio
        />
        <div className="checkin-motivo__botoes">
          {/* No celular, o botao de salvar ocupa a largura toda e vem
              primeiro: e o toque que a pessoa vai dar. */}
          <Button size="lg" type="submit" carregando={ocupado} larguraTotal>
            Marcar falta
          </Button>
          <Button variant="ghost" type="button" onClick={aoCancelar} larguraTotal>
            Cancelar
          </Button>
        </div>
      </form>
    </Modal>
  );
}
