import { useCallback, useEffect, useState } from "react";
import Button from "../components/core/Button.jsx";
import { Entrada, Selecao } from "../components/core/Campo.jsx";
import FaixaDeAbas from "../components/core/FaixaDeAbas.jsx";
import Rabisco from "../components/core/Rabisco.jsx";
import Carregando from "../components/feedback/Carregando.jsx";
import EmptyState from "../components/feedback/EmptyState.jsx";
import Mensagem from "../components/feedback/Mensagem.jsx";
import Modal from "../components/feedback/Modal.jsx";
import { useNotificar } from "../contexts/useNotificar.js";
import { useSessao } from "../contexts/useSessao.js";
import useTelaEstreita from "../hooks/useTelaEstreita.js";
import { rotuloDia } from "../utils/dinheiro.js";
import { tomDoDia } from "../utils/dias.js";
import {
  baixarPlanilhaVisitantes,
  baixarQrCode,
  imagemQrCode,
  listarVisitantes,
  salvarLinkFotos,
} from "../services/visitantes.js";
import "./Credenciamento.css";

const TIPOS = [
  { chave: "todos", rotulo: "Voluntários e visitantes", filtra: () => true },
  { chave: "voluntarios", rotulo: "Voluntários", filtra: (v) => v.voluntario === true },
  { chave: "visitantes", rotulo: "Visitantes", filtra: (v) => v.voluntario !== true },
];

const TODOS_OS_DIAS = "todos";

/** Credenciamento do evento: quem leu o QR Code da entrada e fez o check-in,
 *  separado em voluntarios (membros ativos da Obra Lumen) e visitantes.
 *
 * Uma aba por dia do evento: o QR Code da entrada e o mesmo nos dois dias,
 * e quem vem no sabado e no domingo faz o check-in nos dois e aparece nas
 * duas abas (uma pessoa so na aba "Os dois dias").
 *
 * Os dois QR Codes (entrada e fotos) e o link da galeria ficam numa
 * janela a parte: sao preparados uma vez, e a tela do dia a dia e a lista.
 *
 * So a coordenacao geral do evento e a administracao geral (o backend
 * confere de novo): e contato de gente de fora.
 */
export default function Credenciamento() {
  const { edicaoAtiva } = useSessao();
  const estreita = useTelaEstreita();
  const [dados, definirDados] = useState(null);
  const [erro, definirErro] = useState("");
  const [preparando, definirPreparando] = useState(false);
  const [baixando, definirBaixando] = useState(false);
  const [tipoAtivo, definirTipo] = useState("todos");
  const [diaEscolhido, definirDia] = useState(null);

  const carregar = useCallback(() => {
    if (!edicaoAtiva) return;
    listarVisitantes(edicaoAtiva)
      .then((r) => {
        definirDados(r);
        definirErro("");
      })
      .catch((e) => definirErro(e.message));
  }, [edicaoAtiva]);

  useEffect(() => {
    carregar();
  }, [carregar]);

  async function exportar() {
    definirBaixando(true);
    try {
      await baixarPlanilhaVisitantes(edicaoAtiva);
    } catch (e) {
      definirErro(e.message);
    } finally {
      definirBaixando(false);
    }
  }

  const todos = dados?.visitantes ?? [];
  const n = todos.length;
  const dias = dados?.dias ?? [];
  // Sem escolha, abre no dia de hoje, se hoje e dia do evento.
  const dia =
    diaEscolhido ?? (dias.some((d) => d.data === dados?.hoje) ? dados.hoje : TODOS_OS_DIAS);
  const doDia = (d) => todos.filter((v) => v.dias.some((x) => x.data === d));
  const doAba = dia === TODOS_OS_DIAS ? todos : doDia(dia);
  const tipo = TIPOS.find((t) => t.chave === tipoAtivo);
  const lista = doAba.filter(tipo.filtra);
  const voluntarios = todos.filter((v) => v.voluntario === true).length;
  // Na aba de um dia, a hora e a do check-in daquele dia.
  const horaDoCheckin = (v) =>
    dia === TODOS_OS_DIAS ? v.checkin_em : v.dias.find((x) => x.data === dia)?.checkin_em;
  const nomeDia = (data) => {
    const d = dias.find((x) => x.data === data);
    return rotuloDia(data, d?.descricao);
  };

  return (
    <div>
      <div className="pagina__cabecalho">
        <div className="pagina__texto">
          <div className="pagina__eyebrow">Coordenação</div>
          <h1 className="pagina__titulo">Credenciamento</h1>
          <Rabisco className="pagina__onda" />
          <p className="pagina__lede">
            {dados && n > 0
              ? `${n} ${n === 1 ? "pessoa" : "pessoas"} pelo QR Code da entrada: ${voluntarios} ${voluntarios === 1 ? "voluntário" : "voluntários"} e ${n - voluntarios} ${n - voluntarios === 1 ? "visitante" : "visitantes"}. Quem veio nos dois dias aparece nos dois.`
              : "Quem leu o QR Code da entrada e fez o check-in no evento."}
          </p>
        </div>
        <div className="pagina__acoes">
          <Button
            size="sm"
            variant="secondary"
            onClick={() => definirPreparando(true)}
            disabled={!dados}
          >
            QR Codes e fotos
          </Button>
          <Button size="sm" onClick={exportar} carregando={baixando} disabled={!n}>
            Exportar planilha
          </Button>
        </div>
      </div>

      <Mensagem tipo="erro">{erro}</Mensagem>

      {preparando && dados && (
        <PrepararQrCodes
          edicaoId={edicaoAtiva}
          dados={dados}
          aoFechar={() => definirPreparando(false)}
          aoSalvar={carregar}
        />
      )}

      {dados === null ? (
        erro ? null : <Carregando tela>Buscando o credenciamento...</Carregando>
      ) : n === 0 ? (
        <EmptyState
          titulo="Ninguém por aqui ainda"
          corpo="Quando alguém ler o QR Code da entrada e fizer o check-in, aparece nesta lista."
        />
      ) : (
        <>
          <FaixaDeAbas reiniciarEm={edicaoAtiva}>
            {[...dias.map((d) => d.data), TODOS_OS_DIAS].map((d) => {
              const qtd = d === TODOS_OS_DIAS ? n : doDia(d).length;
              const info = dias.find((x) => x.data === d);
              return (
                <button
                  key={d}
                  type="button"
                  role="tab"
                  aria-selected={dia === d}
                  className={`aba ${dia === d ? "aba--ativa" : ""}`}
                  onClick={() => definirDia(d)}
                >
                  <span>
                    {d !== TODOS_OS_DIAS
                      ? nomeDia(d)
                      : dias.length === 2
                        ? "Os dois dias"
                        : "Todos os dias"}
                    {d !== TODOS_OS_DIAS && (
                      <span className={`aba__ponto dia--${tomDoDia(info?.descricao)}`} />
                    )}
                  </span>
                  <span className="aba__contagem">
                    {qtd} {qtd === 1 ? "pessoa" : "pessoas"}
                  </span>
                </button>
              );
            })}
          </FaixaDeAbas>

          <div className="barra-acoes">
            <Selecao
              aria-label="Voluntários ou visitantes"
              value={tipoAtivo}
              onChange={(e) => definirTipo(e.target.value)}
            >
              {TIPOS.map((t) => (
                <option key={t.chave} value={t.chave}>
                  {t.rotulo} ({doAba.filter(t.filtra).length})
                </option>
              ))}
            </Selecao>
          </div>

          {lista.length === 0 ? (
            <EmptyState
              titulo={
                tipoAtivo === "voluntarios"
                  ? "Nenhum voluntário ainda"
                  : tipoAtivo === "visitantes"
                    ? "Nenhum visitante ainda"
                    : "Ninguém neste dia ainda"
              }
              corpo="Quando alguém fizer o check-in neste dia, aparece aqui."
            />
          ) : (
            <div className={estreita ? "" : "tabela-rolagem"}>
              <table
                className={`tabela tabela--densa credenciamento__tabela ${estreita ? "credenciamento__tabela--estreita" : ""}`}
              >
                <thead>
                  <tr>
                    <th>Nome</th>
                    {tipoAtivo === "todos" && <th>Tipo</th>}
                    {!estreita && <th>WhatsApp</th>}
                    {!estreita && <th>Idade</th>}
                    {!estreita && <th>Nascimento</th>}
                    {!estreita && dias.length > 1 && <th>Dias</th>}
                    <th>Check-in</th>
                  </tr>
                </thead>
                <tbody>
                  {lista.map((v) => (
                    <tr key={v.id}>
                      <td className="credenciamento__nome" title={v.nome}>
                        {v.nome}
                      </td>
                      {tipoAtivo === "todos" && (
                        <td className="credenciamento__fixo">{tipoDe(v.voluntario)}</td>
                      )}
                      {!estreita && <td className="credenciamento__fixo">{v.celular}</td>}
                      {!estreita && (
                        <td className="credenciamento__fixo">
                          {v.idade == null ? "—" : `${v.idade} ${v.idade === 1 ? "ano" : "anos"}`}
                        </td>
                      )}
                      {!estreita && (
                        <td className="credenciamento__fixo">{v.nascimento ?? "—"}</td>
                      )}
                      {!estreita && dias.length > 1 && (
                        <td className="credenciamento__fixo">
                          {v.dias.map((x) => nomeDia(x.data)).join(" e ") || "—"}
                        </td>
                      )}
                      <td className="credenciamento__fixo">{horaDoCheckin(v)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </div>
  );
}

function tipoDe(voluntario) {
  if (voluntario === null || voluntario === undefined) return "—";
  return voluntario ? "Voluntário" : "Visitante";
}

const QRS = [
  {
    qual: "credenciamento",
    titulo: "QR Code da entrada (credenciamento)",
    texto:
      "Para imprimir e colar no evento. Quem chega lê, responde nome, nascimento, WhatsApp e se é membro ativo, e mostra na entrada a tela amarela (voluntário) ou azul (visitante).",
    endereco: (d) => d.endereco_credenciamento,
  },
  {
    qual: "fotos",
    titulo: "QR Code das fotos",
    texto:
      "Não pergunta nada: agradece a presença, diz quantos apadrinhamentos faltam e mostra os botões de ajudar mais e de ver as fotos.",
    endereco: (d) => d.endereco_fotos,
  },
];

/** O credenciamento abre sozinho nos dias do evento da edicao. */
function situacaoDoCredenciamento({ situacao, dias_evento: dias }) {
  if (!dias?.length) {
    return "Cadastre os dias do evento desta edição: o QR da entrada só abre neles.";
  }
  const lista = dias.length === 1 ? dias[0] : `${dias.slice(0, -1).join(", ")} e ${dias.at(-1)}`;
  if (situacao === "aberto") return `O QR da entrada está aberto hoje (dias do evento: ${lista}).`;
  if (situacao === "encerrado") return `O QR da entrada já fechou: o evento foi em ${lista}.`;
  return `O QR da entrada abre sozinho em ${lista}, e fecha depois.`;
}

/** A janela dos dois QR Codes e do link da galeria. */
function PrepararQrCodes({ edicaoId, dados, aoFechar, aoSalvar }) {
  const notificar = useNotificar();
  const [link, definirLink] = useState(dados.link_fotos ?? "");
  const [salvando, definirSalvando] = useState(false);
  const [erro, definirErro] = useState("");
  const mudou = (link.trim() || null) !== (dados.link_fotos ?? null);

  async function salvar(e) {
    e.preventDefault();
    definirSalvando(true);
    definirErro("");
    try {
      await salvarLinkFotos(edicaoId, link.trim());
      notificar(link.trim() ? "Link das fotos salvo." : "Link das fotos removido.");
      aoSalvar();
    } catch (err) {
      definirErro(err.message);
    } finally {
      definirSalvando(false);
    }
  }

  async function baixar(qual, formato) {
    try {
      await baixarQrCode(edicaoId, qual, formato);
    } catch (err) {
      definirErro(err.message);
    }
  }

  return (
    <Modal titulo="QR Codes e fotos" aoFechar={aoFechar}>
      <p className="credenciamento__explica">
        Os QR Codes de <strong>{dados.edicao}</strong>. Cada edição tem os seus: o de uma não abre
        a outra. {situacaoDoCredenciamento(dados)}
      </p>
      {QRS.map((q) => (
        <section key={q.qual} className="credenciamento__bloco">
          <img
            className="credenciamento__qr"
            src={imagemQrCode(edicaoId, q.qual)}
            alt={q.titulo}
          />
          <div>
            <h3 className="credenciamento__qr-titulo">{q.titulo}</h3>
            <p className="credenciamento__qr-texto">{q.texto}</p>
            <code className="credenciamento__endereco">
              {q.endereco(dados).replace(/^https:\/\//, "")}
            </code>
            <div className="credenciamento__botoes">
              <Button size="sm" variant="secondary" onClick={() => baixar(q.qual, "png")}>
                Baixar PNG
              </Button>
              <Button size="sm" variant="secondary" onClick={() => baixar(q.qual, "svg")}>
                Baixar SVG
              </Button>
              <Button size="sm" variant="ghost" as="a" href={q.endereco(dados)}>
                Testar
              </Button>
            </div>
          </div>
        </section>
      ))}
      <form className="credenciamento__link" onSubmit={salvar}>
        <Entrada
          rotulo="Link da galeria de fotos"
          tipo="url"
          placeholder="https://..."
          value={link}
          onChange={(e) => definirLink(e.target.value)}
          erro={erro}
          dica={
            dados.link_fotos
              ? "Liberado: o QR das fotos mostra o botão das fotos."
              : "Vazio: a Estrelinha avisa que as fotos ainda estão sendo preparadas. Pode colar depois, sem mudar o QR."
          }
        />
        <Button size="sm" type="submit" carregando={salvando} disabled={!mudou}>
          Salvar
        </Button>
      </form>
    </Modal>
  );
}
