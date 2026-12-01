import { useCallback, useEffect, useState } from "react";
import Button from "../components/core/Button.jsx";
import { Entrada } from "../components/core/Campo.jsx";
import FaixaDeAbas from "../components/core/FaixaDeAbas.jsx";
import Rabisco from "../components/core/Rabisco.jsx";
import Carregando from "../components/feedback/Carregando.jsx";
import EmptyState from "../components/feedback/EmptyState.jsx";
import Mensagem from "../components/feedback/Mensagem.jsx";
import Modal from "../components/feedback/Modal.jsx";
import { useNotificar } from "../contexts/useNotificar.js";
import { useSessao } from "../contexts/useSessao.js";
import useTelaEstreita from "../hooks/useTelaEstreita.js";
import {
  baixarPlanilhaVisitantes,
  baixarQrCode,
  imagemQrCode,
  listarVisitantes,
  salvarLinkFotos,
} from "../services/visitantes.js";
import "./Credenciamento.css";

const ABAS = [
  { chave: "todos", rotulo: "Todos", filtra: () => true },
  { chave: "voluntarios", rotulo: "Voluntários", filtra: (v) => v.voluntario === true },
  { chave: "visitantes", rotulo: "Visitantes", filtra: (v) => v.voluntario !== true },
];

/** Credenciamento do evento: quem leu o QR Code da entrada e fez o check-in,
 *  separado em voluntarios (membros ativos da Obra Lumen) e visitantes.
 *
 * Uma lista so, da edicao inteira: o QR Code da entrada e o mesmo nos dois
 * dias. Os dois QR Codes (entrada e fotos) e o link da galeria ficam numa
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
  const [aba, definirAba] = useState("todos");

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
  const contagem = Object.fromEntries(ABAS.map((a) => [a.chave, todos.filter(a.filtra).length]));
  const lista = todos.filter(ABAS.find((a) => a.chave === aba).filtra);

  return (
    <div>
      <div className="pagina__cabecalho">
        <div className="pagina__texto">
          <div className="pagina__eyebrow">Coordenação</div>
          <h1 className="pagina__titulo">Credenciamento</h1>
          <Rabisco className="pagina__onda" />
          <p className="pagina__lede">
            {dados && n > 0
              ? `${n} ${n === 1 ? "check-in" : "check-ins"} pelo QR Code da entrada: ${contagem.voluntarios} ${contagem.voluntarios === 1 ? "voluntário" : "voluntários"} e ${contagem.visitantes} ${contagem.visitantes === 1 ? "visitante" : "visitantes"}.`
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
            {ABAS.map((a) => (
              <button
                key={a.chave}
                type="button"
                role="tab"
                aria-selected={aba === a.chave}
                className={`aba ${aba === a.chave ? "aba--ativa" : ""}`}
                onClick={() => definirAba(a.chave)}
              >
                <span>{a.rotulo}</span>
                <span className="aba__contagem">
                  {contagem[a.chave]} {contagem[a.chave] === 1 ? "pessoa" : "pessoas"}
                </span>
              </button>
            ))}
          </FaixaDeAbas>

          {lista.length === 0 ? (
            <EmptyState
              titulo={aba === "voluntarios" ? "Nenhum voluntário ainda" : "Nenhum visitante ainda"}
              corpo="Quando alguém deste grupo fizer o check-in, aparece aqui."
            />
          ) : (
            <div className={estreita ? "" : "tabela-rolagem"}>
              <table
                className={`tabela tabela--densa credenciamento__tabela ${estreita ? "credenciamento__tabela--estreita" : ""}`}
              >
                <thead>
                  <tr>
                    <th>Nome</th>
                    {aba === "todos" && <th>Tipo</th>}
                    {!estreita && <th>WhatsApp</th>}
                    {!estreita && <th>Idade</th>}
                    {!estreita && <th>Nascimento</th>}
                    <th>Check-in</th>
                  </tr>
                </thead>
                <tbody>
                  {lista.map((v) => (
                    <tr key={v.id}>
                      <td className="credenciamento__nome" title={v.nome}>
                        {v.nome}
                      </td>
                      {aba === "todos" && (
                        <td className="credenciamento__fixo">{tipo(v.voluntario)}</td>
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
                      <td className="credenciamento__fixo">{v.checkin_em}</td>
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

function tipo(voluntario) {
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
        Dois QR Codes, cada um valendo para os dois dias desta edição. No ano que vem o sistema gera
        outros.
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
