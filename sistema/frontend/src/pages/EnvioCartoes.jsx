import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import Rabisco from "../components/core/Rabisco.jsx";
import Button from "../components/core/Button.jsx";
import { Entrada, Selecao } from "../components/core/Campo.jsx";
import FaixaDeAbas from "../components/core/FaixaDeAbas.jsx";
import MenuAcoes from "../components/core/MenuAcoes.jsx";
import Carregando from "../components/feedback/Carregando.jsx";
import EmptyState from "../components/feedback/EmptyState.jsx";
import Mensagem from "../components/feedback/Mensagem.jsx";
import Modal from "../components/feedback/Modal.jsx";
import { useSessao } from "../contexts/useSessao.js";
import useTelaEstreita from "../hooks/useTelaEstreita.js";
import {
  enderecoDaPrevia,
  enviarLembretes,
  listarLembretes,
  testarLembrete,
} from "../services/lembretes.js";
import { rotuloDia } from "../utils/dinheiro.js";
import { tomDoDia } from "../utils/dias.js";

/** "2026-12-19" -> "sábado, 19 de dezembro". Montada pelas partes, e nao com
 *  new Date("2026-12-19"): essa le a data como meia-noite em UTC, e no Brasil
 *  ela vira o dia anterior. */
function diaPorExtenso(iso) {
  const [ano, mes, dia] = iso.split("-").map(Number);
  return new Date(ano, mes - 1, dia).toLocaleDateString("pt-BR", {
    weekday: "long",
    day: "numeric",
    month: "long",
  });
}

/** "Sábado, 5 de dezembro": o mesmo formato que o servidor grava no nl_dia. */
function diaDoConvite(iso) {
  const texto = diaPorExtenso(iso).replace("-feira", "");
  return texto.charAt(0).toUpperCase() + texto.slice(1);
}

/** O texto do convite, como o padrinho vai le-lo.
 *
 *  E o modelo "Convite Padrinhos 2026" do BotConversa, na voz da crianca. O
 *  que muda de padrinho para padrinho e o nome e o dia; o botao "Abrir meu
 *  cartão!" traz a imagem com os cartoes (ver docs/LEMBRETE_DO_EVENTO.md).
 */
function textoDoLembrete(nome, data) {
  return [
    `Querido(a) ${nome}, meu padrinho de Natal! ✨❤️`,
    "Fiz um cartão especial para você! Toque no botão aqui embaixo para abrir 🎁",
    "Obrigado por me apadrinhar! Vem me conhecer, buscar o seu presente e viver comigo esse encontro com Jesus nos que mais precisam?",
    `📅 ${diaDoConvite(data)}\n🕗 8h às 16h\n📍 Colégio Christus, Barão de Studart (Rua Silva Paulet, 1655)`,
    "Seu afilhado(a) de Natal ❤️",
    "[ Abrir meu cartão! ]",
  ].join("\n\n");
}

// Quantos padrinhos por pedido ao servidor. Pouco de proposito: cada um sao
// seis chamadas ao BotConversa, e assim a tela mostra o andamento e nenhum
// pedido estoura o tempo limite.
const POR_PEDIDO = 5;
// Quantos convites saem por vez no botao principal. Em levas, para o
// atendimento do BotConversa nao receber todas as respostas ao mesmo tempo, e
// pequenas quando o numero esta sob limite da Meta (o 131048 de 02/12/2026).
// A escolha fica guardada no navegador.
const LEVAS = [10, 20, 40];
const CHAVE_LEVA = "nl_envio_leva";
const CHAVE_TELEFONE = "nl_telefone_teste";
// Por onde o convite sai. Cada numero tem a sua cota diaria na Meta: acabou a
// do BotConversa, troca para o ManyChat. A escolha fica guardada no navegador.
const CANAIS = {
  botconversa: "BotConversa (85 9172-2385)",
  manychat: "ManyChat (85 9124-0810)",
};
const CHAVE_CANAL = "nl_envio_canal";

function canalGuardado() {
  try {
    return localStorage.getItem(CHAVE_CANAL) ?? "botconversa";
  } catch {
    return "botconversa";
  }
}

function levaGuardada() {
  try {
    const n = Number(localStorage.getItem(CHAVE_LEVA));
    return LEVAS.includes(n) ? n : 10;
  } catch {
    return 10;
  }
}

function telefoneGuardado() {
  try {
    return localStorage.getItem(CHAVE_TELEFONE) ?? "";
  } catch {
    return "";
  }
}

/* A ordem e a da lista: quem ja pode sair vem primeiro, e o que ainda depende
   de alguem vem depois. */
const SITUACOES = {
  pronto: { rotulo: "Pronto", plural: "prontos", classe: "etiqueta--ok", ordem: 0 },
  sem_whatsapp: { rotulo: "Sem WhatsApp", plural: "sem WhatsApp", classe: "etiqueta--parado", ordem: 1 },
  // Outro padrinho tem o mesmo WhatsApp: os dois seriam o MESMO contato no
  // BotConversa, e o segundo convite trocaria o cartao do primeiro. Nao sai
  // ate sobrar um cadastro so no numero.
  numero_repetido: { rotulo: "Número repetido", plural: "com número repetido", classe: "etiqueta--parado", ordem: 4 },
  // Os cartoes subiram, mas a coordenacao da monitoria ainda nao conferiu
  // todos: so sai o que ja foi conferido.
  a_conferir: { rotulo: "A conferir", plural: "a conferir", classe: "etiqueta--espera", ordem: 2 },
  em_progresso: { rotulo: "Faltam cartões", plural: "faltam cartões", classe: "etiqueta--espera", ordem: 3 },
  // A coordenacao da monitoria sinalizou um cartao deste padrinho na
  // conferencia (tela de cartoes). Nao sai pelo envio.
  nao_enviar: { rotulo: "Não enviar", plural: "não enviar", classe: "etiqueta--parado", ordem: 5 },
};

/* Os filtros do topo, um botao por estado. Cada padrinho cai em UM so, por
   isso os numeros somam o total do dia: quem ja recebeu conta so como "ja
   receberam", mesmo que a situacao dele hoje seja outra. Antes eram etiquetas
   soltas que se sobrepunham ("275 prontos" e "0 prontos" para enviar ao mesmo
   tempo), mais um seletor de situacao que dizia a mesma coisa. */
const ESTADOS = [
  ["pronto", "Prontos para enviar"],
  // Pronto, mas a ultima tentativa falhou. Continua indo no envio (no fim da
  // fila), mas fica a vista: o padrinho que deu erro precisa de alguem.
  ["falhou", "Deu erro"],
  ["em_progresso", "Faltam cartões"],
  ["a_conferir", "A conferir"],
  ["sem_whatsapp", "Sem WhatsApp"],
  ["numero_repetido", "Número repetido"],
  ["nao_enviar", "Não enviar"],
  ["enviado", "Já receberam"],
];

const estadoDe = (p) =>
  p.enviado_em ? "enviado" : p.situacao === "pronto" && p.erro_envio ? "falhou" : p.situacao;

/** A ultima coluna diz, em uma linha, o que falta para o convite sair: a
 *  mesma informacao que antes so aparecia passando o mouse na etiqueta. */
function pendencia(p) {
  if (p.enviado_em) return "";
  switch (p.situacao) {
    case "em_progresso":
      return `Falta subir: ${oQueFalta(p)}`;
    case "a_conferir":
      return `Falta conferir: ${p.cartoes
        .filter((c) => c.cartao_id && !c.conferido)
        .map((c) => `${c.crianca_codigo} ${c.tipo}`)
        .join(", ")}`;
    case "sem_whatsapp":
      return "Cadastrar o WhatsApp do padrinho";
    case "numero_repetido":
      return `Mesmo número de ${p.mesmo_numero.join(", ")}: deixar um cadastro só`;
    case "nao_enviar":
      return `Sinalizado na conferência: ${sinalizados(p)}`;
    default:
      return p.erro_envio ? `Erro: ${p.erro_envio}` : "";
  }
}

/** Os cartoes sinalizados, para o titulo da etiqueta: "EE10 cesta (pediu um celular)". */
function sinalizados(p) {
  return p.cartoes
    .filter((c) => c.nao_enviar)
    .map((c) => `${c.crianca_codigo} ${c.tipo}${c.nao_enviar_motivo ? ` (${c.nao_enviar_motivo})` : ""}`)
    .join(", ");
}

/** Os cartoes que faltam, do jeito que se procura na pilha: "EE10 festa". */
function oQueFalta(p) {
  return p.cartoes
    .filter((c) => !c.cartao_id)
    .map((c) => `${c.crianca_codigo} ${c.tipo}`)
    .join(", ");
}

/* A tela parte dos DIAS, e nao dos padrinhos: o lembrete e um convite para um
   dia, e o padrinho com criancas no sabado e no domingo recebe dois — um em
   cada aba, cada um com os cartoes das criancas daquele dia. */
export default function EnvioCartoes() {
  const { edicaoAtiva } = useSessao();
  const navegar = useNavigate();
  const estreita = useTelaEstreita();

  const [dias, definirDias] = useState([]);
  const [abaAtiva, definirAbaAtiva] = useState(0);
  const [instituicao, definirInstituicao] = useState("");
  const [situacao, definirSituacao] = useState("");
  const [carregando, definirCarregando] = useState(true);
  const [erro, definirErro] = useState("");
  // O dia cuja mensagem esta aberta na janela. Fora dela, null.
  const [mensagemDe, definirMensagemDe] = useState(null);
  // O envio em lote: confirmar -> andamento -> resultado.
  // null, ou quantos padrinhos o envio confirmado vai alcancar
  const [confirmando, definirConfirmando] = useState(null);
  const [andamento, definirAndamento] = useState(null);
  const [resultado, definirResultado] = useState(null);
  // O padrinho cuja imagem esta aberta, e o do teste.
  const [previaDe, definirPreviaDe] = useState(null);
  const [testeDe, definirTesteDe] = useState(null);
  const [telefoneTeste, definirTelefoneTeste] = useState(telefoneGuardado);
  const [leva, definirLeva] = useState(levaGuardada);
  const [canalEscolhido, definirCanal] = useState(canalGuardado);

  function escolherCanal(c) {
    definirCanal(c);
    try {
      localStorage.setItem(CHAVE_CANAL, c);
    } catch {
      // Sem guardar, vale so para esta visita.
    }
  }

  function escolherLeva(n) {
    definirLeva(n);
    try {
      localStorage.setItem(CHAVE_LEVA, String(n));
    } catch {
      // Sem guardar, vale so para esta visita.
    }
  }
  const [testando, definirTestando] = useState(false);
  const [erroTeste, definirErroTeste] = useState("");
  const [testeOk, definirTesteOk] = useState(false);

  const buscar = useCallback(async () => {
    definirErro("");
    try {
      definirDias(await listarLembretes(edicaoAtiva));
    } catch (e) {
      definirErro(e.message);
    } finally {
      definirCarregando(false);
    }
  }, [edicaoAtiva]);

  useEffect(() => {
    // Buscar no servidor e justamente o que este efeito existe para fazer.
    // eslint-disable-next-line react/set-state-in-effect
    if (edicaoAtiva) buscar();
  }, [edicaoAtiva, buscar]);

  // Trocar de edicao recomeca a tela: as abas eram os dias da anterior.
  const [ultimaEdicao, definirUltimaEdicao] = useState(edicaoAtiva);
  if (edicaoAtiva !== ultimaEdicao) {
    definirUltimaEdicao(edicaoAtiva);
    definirAbaAtiva(0);
    definirInstituicao("");
  }

  const dia = dias[abaAtiva] ?? null;
  const semDia = dia && !dia.dia_id;

  // O filtro so oferece as instituicoes que tem crianca NESTE dia.
  const instituicoes = new Map();
  for (const p of dia?.padrinhos ?? []) {
    for (const c of p.cartoes) instituicoes.set(String(c.instituicao_id), c.instituicao);
  }

  // O padrinho entra inteiro quando tem ao menos uma crianca da instituicao: o
  // lembrete dele e um so, e mostrar metade dos cartoes enganaria sobre o que
  // vai sair.
  const daInstituicao = (dia?.padrinhos ?? []).filter(
    (p) => !instituicao || p.cartoes.some((c) => String(c.instituicao_id) === instituicao),
  );
  const contagem = (s) => daInstituicao.filter((p) => estadoDe(p) === s).length;
  // Quem falhou vai para o fim da fila: assim uma leva nao fica tentando os
  // mesmos numeros com problema e travando quem ainda nem foi tentado.
  const aEnviar = daInstituicao
    .filter((p) => p.situacao === "pronto" && !p.enviado_em)
    .sort((a, b) => Number(Boolean(a.erro_envio)) - Number(Boolean(b.erro_envio)));
  const proximaLeva = Math.min(leva, aEnviar.length);
  const disparoLigado = Boolean(dia?.disparo_ligado);
  const canais = dia?.canais ?? [];
  // O canal guardado pode ter sido desligado no servidor: cai no primeiro ligado.
  const canal = canais.includes(canalEscolhido) ? canalEscolhido : (canais[0] ?? "botconversa");
  // O lote so vale na producao; aqui no computador de testes, so o teste.
  const emLote = Boolean(dia?.envio_em_lote);

  async function enviar(quantos) {
    const ids = aEnviar.slice(0, quantos).map((p) => p.padrinho_id);
    definirConfirmando(null);
    definirAndamento({ feitos: 0, total: ids.length });
    const soma = { enviados: 0, falhas: [], pulados: 0 };
    try {
      for (let i = 0; i < ids.length; i += POR_PEDIDO) {
        const r = await enviarLembretes(edicaoAtiva, dia.dia_id, ids.slice(i, i + POR_PEDIDO), canal);
        soma.enviados += r.enviados.length;
        soma.falhas.push(...r.falhas);
        soma.pulados += r.pulados.length;
        definirAndamento({ feitos: Math.min(i + POR_PEDIDO, ids.length), total: ids.length });
      }
    } catch (e) {
      soma.interrompido = e.message;
    } finally {
      definirAndamento(null);
      definirResultado(soma);
      buscar();
    }
  }

  async function enviarTeste(e) {
    e.preventDefault();
    definirErroTeste("");
    definirTestando(true);
    try {
      await testarLembrete(edicaoAtiva, dia.dia_id, testeDe.padrinho_id, telefoneTeste, canal);
      try {
        localStorage.setItem(CHAVE_TELEFONE, telefoneTeste);
      } catch {
        // Sem armazenamento, a pessoa so digita de novo da proxima vez.
      }
      definirTesteOk(true);
    } catch (erro) {
      definirErroTeste(erro.message);
    } finally {
      definirTestando(false);
    }
  }
  const linhas = daInstituicao
    .filter((p) => !situacao || estadoDe(p) === situacao)
    .sort(
      (a, b) =>
        Number(Boolean(a.enviado_em)) - Number(Boolean(b.enviado_em)) ||
        SITUACOES[a.situacao].ordem - SITUACOES[b.situacao].ordem,
    );

  return (
    <div>
      <button
        type="button"
        className="pasta-aberta__voltar"
        style={{ marginBottom: "var(--space-3)" }}
        onClick={() => navegar("/padrinhos")}
      >
        ← Padrinhos
      </button>
      <div className="pagina__eyebrow">Captação</div>
      <h1 className="pagina__titulo">Envio de cartões</h1>
      <Rabisco className="pagina__onda" />
      <p className="pagina__lede">
        Um lembrete por padrinho <strong>e por dia</strong>. Só sai com todos os cartões do dia.
      </p>

      <Mensagem tipo="erro">{erro}</Mensagem>

      {carregando ? (
        <Carregando tela>Montando os lembretes...</Carregando>
      ) : dias.length === 0 ? (
        <EmptyState
          titulo="Nenhum dia do evento cadastrado"
          corpo="Os lembretes são separados por dia. Cadastre os dias da edição e defina o dia de cada instituição."
        />
      ) : (
        <>
          <FaixaDeAbas reiniciarEm={edicaoAtiva}>
            {dias.map((d, i) => (
              /* Os pontinhos sao IRMAOS do botao da aba, e nao filhos: botao
                 dentro de botao e HTML invalido, e um clique viraria o outro. O
                 CSS os posiciona por cima da borda direita da aba. */
              <div key={d.dia_id ?? "sem-dia"} className="aba-com-menu">
                <button
                  type="button"
                  role="tab"
                  aria-selected={abaAtiva === i}
                  className={`aba ${abaAtiva === i ? "aba--ativa" : ""} ${d.dia_id ? "aba--com-menu" : ""}`}
                  onClick={() => {
                    definirAbaAtiva(i);
                    definirInstituicao("");
                    definirSituacao("");
                  }}
                >
                  <span>
                    {d.dia_id ? rotuloDia(d.data, d.descricao) : "Sem dia definido"}
                    {/* Depois do nome, como nas abas de criancas: a cor do dia
                        e a mesma nas duas telas. */}
                    {d.dia_id && <span className={`aba__ponto dia--${tomDoDia(d.descricao)}`} />}
                  </span>
                  <span className="aba__contagem">
                    {d.dia_id
                      ? `${d.padrinhos.filter((p) => p.enviado_em).length} de ${d.padrinhos.length} já receberam`
                      : `${d.padrinhos.length} padrinho(s)`}
                  </span>
                </button>
                {/* Sem dia nao ha mensagem: ela diz justamente qual e o dia. */}
                {d.dia_id && (
                  <span
                    className={`aba-com-menu__menu ${abaAtiva === i ? "aba-com-menu__menu--ativa" : ""}`}
                  >
                    <MenuAcoes
                      titulo={`Ações de ${rotuloDia(d.data, d.descricao)}`}
                      itens={[{ rotulo: "Ver mensagem", aoEscolher: () => definirMensagemDe(d) }]}
                    />
                  </span>
                )}
              </div>
            ))}
          </FaixaDeAbas>

          {dia && (
            <div className="barra-acoes">
              <Selecao value={instituicao} onChange={(e) => definirInstituicao(e.target.value)}>
                <option value="">Todas as instituições</option>
                {[...instituicoes].map(([id, nome]) => (
                  <option key={id} value={id}>{nome}</option>
                ))}
              </Selecao>

              {!semDia && (
                <div className="barra-acoes__ponta barra-acoes__ponta--cheia-no-celular">
                  {!andamento && aEnviar.length > leva && (
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={!emLote}
                      onClick={() => definirConfirmando(aEnviar.length)}
                    >
                      Enviar todos ({aEnviar.length})
                    </Button>
                  )}
                  {canais.length > 1 && (
                    <Selecao
                      aria-label="Enviar por"
                      value={canal}
                      disabled={Boolean(andamento)}
                      onChange={(e) => escolherCanal(e.target.value)}
                    >
                      {canais.map((c) => (
                        <option key={c} value={c}>
                          Por {CANAIS[c] ?? c}
                        </option>
                      ))}
                    </Selecao>
                  )}
                  <Selecao
                    aria-label="Quantos por vez"
                    value={leva}
                    disabled={Boolean(andamento)}
                    onChange={(e) => escolherLeva(Number(e.target.value))}
                  >
                    {LEVAS.map((n) => (
                      <option key={n} value={n}>
                        {n} por vez
                      </option>
                    ))}
                  </Selecao>
                  <Button
                    size="sm"
                    disabled={!emLote || aEnviar.length === 0 || Boolean(andamento)}
                    titulo={
                      emLote
                        ? undefined
                        : disparoLigado
                          ? "Fora da produção o envio aos padrinhos fica desligado. Use “Enviar teste para mim” no menu de cada padrinho."
                          : "O envio pelo BotConversa não está configurado neste servidor."
                    }
                    onClick={() => definirConfirmando(proximaLeva)}
                  >
                    {andamento
                      ? `Enviando ${andamento.feitos} de ${andamento.total}...`
                      : aEnviar.length > leva
                        ? `Enviar os próximos ${leva}`
                        : `Enviar a ${aEnviar.length} padrinho${aEnviar.length === 1 ? "" : "s"}`}
                  </Button>
                </div>
              )}
            </div>
          )}

          {dia && !semDia && (
            <div className="filtro-estados" role="group" aria-label="Filtrar por situação">
              <button
                type="button"
                className={`filtro-estados__item ${!situacao ? "filtro-estados__item--ativo" : ""}`}
                aria-pressed={!situacao}
                onClick={() => definirSituacao("")}
              >
                <strong>{daInstituicao.length}</strong> todos
              </button>
              {ESTADOS.filter(([id]) => id === situacao || contagem(id) > 0).map(([id, rotulo]) => (
                <button
                  key={id}
                  type="button"
                  className={`filtro-estados__item ${situacao === id ? "filtro-estados__item--ativo" : ""}`}
                  aria-pressed={situacao === id}
                  onClick={() => definirSituacao(situacao === id ? "" : id)}
                >
                  <strong>{contagem(id)}</strong> {rotulo.toLowerCase()}
                </button>
              ))}
            </div>
          )}

          {semDia && (
            <Mensagem tipo="aviso">
              Instituições ainda sem dia do evento. O lembrete destas crianças só sai depois que
              o dia for definido em Instituições.
            </Mensagem>
          )}

          {dia && linhas.length === 0 ? (
            <EmptyState
              titulo="Nenhum lembrete aqui"
              corpo={
                instituicao || situacao
                  ? "Nenhum padrinho com esse filtro."
                  : "Nenhuma criança deste dia tem apadrinhamento pago ainda."
              }
            />
          ) : (
            dia && (
              <div className="tabela-rolagem">
                <table
                  className={`tabela tabela--densa tabela--ancorada ${
                    estreita ? "tabela--compacta" : ""
                  }`}
                >
                  <colgroup>
                    <col />
                    {!estreita && <col style={{ width: 150 }} />}
                    <col style={{ width: estreita ? 68 : 80 }} />
                    {!estreita && <col />}
                    {!semDia && <col style={{ width: estreita ? 112 : 120 }} />}
                    {!semDia && <col style={{ width: 44 }} />}
                  </colgroup>
                  <thead>
                    <tr>
                      <th>Padrinho</th>
                      {!estreita && <th>WhatsApp</th>}
                      <th title="Cartões já subidos, do total deste dia">Cartões</th>
                      {!estreita && <th>O que falta</th>}
                      {!semDia && <th>Situação</th>}
                      {!semDia && <th aria-label="Ações" />}
                    </tr>
                  </thead>
                  <tbody>
                    {linhas.map((p) => {
                      const falta = pendencia(p);
                      return (
                        <tr key={p.padrinho_id}>
                          <td>
                            {p.padrinho_nome}
                            {p.outros_dias > 0 && (
                              <span
                                className="etiqueta etiqueta--neutra lembrete__dias"
                                title="Tem crianças em mais de um dia do evento: recebe um lembrete por dia."
                              >
                                {p.outros_dias + 1} dias
                              </span>
                            )}
                            {/* No celular o que falta desce para baixo do nome:
                                e a unica informacao da linha que diz o que fazer. */}
                            {estreita && falta && (
                              <>
                                <br />
                                <span className="campo__dica lembrete__falta--celular">{falta}</span>
                              </>
                            )}
                          </td>
                          {!estreita && <td>{p.whatsapp || "—"}</td>}
                          <td>
                            {p.cartoes.length - p.faltam}/{p.cartoes.length}
                          </td>
                          {!estreita && (
                            <td className="lembrete__falta" title={falta || undefined}>
                              {falta || "—"}
                            </td>
                          )}
                          {!semDia && (
                            <td>
                              {p.enviado_em ? (
                                <span
                                  className="etiqueta etiqueta--neutra"
                                  title={`Convite enviado em ${new Date(p.enviado_em).toLocaleString("pt-BR")}${p.enviado_por === "manychat" ? ", pelo ManyChat" : ", pelo BotConversa"}`}
                                >
                                  Enviado
                                </span>
                              ) : p.situacao === "nao_enviar" ? (
                                <span
                                  className="etiqueta etiqueta--parado"
                                  title={`Cartão sinalizado na conferência: ${sinalizados(p)}`}
                                >
                                  Não enviar
                                </span>
                              ) : p.situacao === "numero_repetido" ? (
                                <span
                                  className="etiqueta etiqueta--parado"
                                  title={`Mesmo WhatsApp de: ${p.mesmo_numero.join(", ")}. Deixe um cadastro só neste número.`}
                                >
                                  Número repetido
                                </span>
                              ) : p.situacao === "a_conferir" ? (
                                <span
                                  className="etiqueta etiqueta--espera"
                                  title={`Falta conferir: ${p.cartoes
                                    .filter((c) => c.cartao_id && !c.conferido)
                                    .map((c) => `${c.crianca_codigo} ${c.tipo}`)
                                    .join(", ")}`}
                                >
                                  A conferir
                                </span>
                              ) : p.erro_envio ? (
                                <span className="etiqueta etiqueta--parado" title={p.erro_envio}>
                                  Deu erro
                                </span>
                              ) : (
                                <span className={`etiqueta ${SITUACOES[p.situacao].classe}`}>
                                  {SITUACOES[p.situacao].rotulo}
                                </span>
                              )}
                            </td>
                          )}
                          {!semDia && (
                            <td>
                              <MenuAcoes
                                titulo={`Ações de ${p.padrinho_nome}`}
                                itens={[
                                  p.faltam < p.cartoes.length && {
                                    rotulo: "Ver imagem dos cartões",
                                    aoEscolher: () => definirPreviaDe(p),
                                  },
                                  disparoLigado &&
                                    p.faltam < p.cartoes.length && {
                                      rotulo: "Enviar teste para mim",
                                      aoEscolher: () => {
                                        definirErroTeste("");
                                        definirTesteOk(false);
                                        definirTesteDe(p);
                                      },
                                    },
                                  p.erro_envio && {
                                    rotulo: "Ver o erro",
                                    aoEscolher: () =>
                                      definirResultado({
                                        enviados: 0,
                                        pulados: 0,
                                        falhas: [{ padrinho_id: p.padrinho_id, padrinho_nome: p.padrinho_nome, erro: p.erro_envio }],
                                      }),
                                  },
                                ]}
                              />
                            </td>
                          )}
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )
          )}

          {mensagemDe && (
            <Modal
              rotulo="Mensagem do dia"
              titulo={rotuloDia(mensagemDe.data, mensagemDe.descricao)}
              aoFechar={() => definirMensagemDe(null)}
            >
              <p className="lembretes__texto">
                {textoDoLembrete(
                  mensagemDe.padrinhos.find((p) => p.situacao === "pronto")?.padrinho_nome.split(" ")[0] ??
                    "Maria",
                  mensagemDe.data,
                )}
              </p>
              <p className="campo__dica">
                Sai do número do apadrinhamento online, pelo BotConversa. Quando o padrinho toca em
                "Abrir meu cartão!", chega a imagem com os cartões das crianças dele neste dia, e
                depois "Te espero lá! 🥰".
              </p>
            </Modal>
          )}

          {confirmando !== null && (
            <Modal
              rotulo="Enviar convite"
              titulo={rotuloDia(dia.data, dia.descricao)}
              aoFechar={() => definirConfirmando(null)}
              rodape={
                <>
                  <Button variant="ghost" onClick={() => definirConfirmando(null)}>
                    Cancelar
                  </Button>
                  <Button onClick={() => enviar(confirmando)}>Enviar a {confirmando}</Button>
                </>
              }
            >
              <p>
                O convite vai para <strong>{confirmando} padrinho(s)</strong> deste dia
                {instituicao ? ", só da instituição escolhida" : ""}, pelo{" "}
                <strong>{CANAIS[canal] ?? canal}</strong>.
                {confirmando < aEnviar.length &&
                  ` Depois desta leva, ainda faltam ${aEnviar.length - confirmando}.`}
              </p>
              <p className="campo__dica">
                Não dá para desfazer depois de enviado. Quem já recebeu não recebe de novo. Deixe
                esta tela aberta até terminar.
              </p>
            </Modal>
          )}

          {resultado && (
            <Modal
              rotulo="Envio do convite"
              titulo={
                resultado.enviados
                  ? `${resultado.enviados} convite(s) enviado(s)`
                  : resultado.falhas.length
                    ? "Não foi enviado"
                    : "Nada enviado"
              }
              aoFechar={() => definirResultado(null)}
            >
              {resultado.interrompido && (
                <Mensagem tipo="erro">
                  O envio parou no meio: {resultado.interrompido} Recarregue e envie de novo: quem
                  já recebeu não recebe outra vez.
                </Mensagem>
              )}
              {resultado.pulados > 0 && (
                <p className="campo__dica">
                  {resultado.pulados} pulado(s): já tinham recebido ou deixaram de estar prontos.
                </p>
              )}
              {resultado.falhas.length > 0 && (
                <>
                  <p>Não chegou a sair para:</p>
                  <ul>
                    {resultado.falhas.map((f) => (
                      <li key={f.padrinho_id}>
                        <strong>{f.padrinho_nome}</strong>: {f.erro}
                      </li>
                    ))}
                  </ul>
                  <p className="campo__dica">
                    Corrija o que for preciso (o número na ficha do padrinho, por exemplo) e clique
                    em enviar de novo: só sai para quem ainda não recebeu.
                  </p>
                </>
              )}
            </Modal>
          )}

          {previaDe && (
            <Modal
              rotulo="Imagem do convite"
              titulo={previaDe.padrinho_nome}
              tamanho="largo"
              aoFechar={() => definirPreviaDe(null)}
            >
              <img
                src={enderecoDaPrevia(edicaoAtiva, dia.dia_id, previaDe.padrinho_id)}
                alt={`Cartões das crianças de ${previaDe.padrinho_nome}`}
                style={{ width: "100%", height: "auto", borderRadius: "var(--radius-2, 8px)" }}
              />
              <p className="campo__dica">
                É esta imagem que chega quando o padrinho toca em "Abrir meu cartão!".
                {previaDe.faltam > 0 && ` Ainda faltam ${previaDe.faltam} cartão(ões), que não aparecem aqui.`}
              </p>
            </Modal>
          )}

          {testeDe && (
            <Modal
              rotulo="Enviar teste"
              titulo={testeDe.padrinho_nome}
              aoFechar={() => definirTesteDe(null)}
            >
              {testeOk ? (
                <>
                  <Mensagem tipo="sucesso">
                    Enviado para {telefoneTeste}. Toque em "Abrir meu cartão!" para ver a imagem.
                  </Mensagem>
                  <p className="campo__dica">O padrinho não recebeu nada, e continua como estava.</p>
                </>
              ) : (
                <form onSubmit={enviarTeste}>
                  <p>
                    O convite deste padrinho, com o nome, o dia e os cartões dele, vai para o
                    <strong> seu</strong> WhatsApp, pelo {CANAIS[canal] ?? canal}. Ele não recebe
                    nada.
                  </p>
                  <Entrada
                    rotulo="Seu WhatsApp"
                    tipo="tel"
                    value={telefoneTeste}
                    onChange={(e) => definirTelefoneTeste(e.target.value)}
                    placeholder="(85) 99999-9999"
                    obrigatorio
                  />
                  <Mensagem tipo="erro">{erroTeste}</Mensagem>
                  <div className="barra-acoes">
                    <Button type="submit" carregando={testando}>
                      Enviar teste
                    </Button>
                  </div>
                </form>
              )}
            </Modal>
          )}
        </>
      )}
    </div>
  );
}
