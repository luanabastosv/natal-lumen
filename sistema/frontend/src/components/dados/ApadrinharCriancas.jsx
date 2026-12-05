import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import Button from "../core/Button.jsx";
import { AreaTexto, Entrada, Selecao } from "../core/Campo.jsx";
import BotaoIcone from "../core/BotaoIcone.jsx";
import { Baixar, Conversa, Visto, Xis } from "../core/icones.jsx";
import Carregando from "../feedback/Carregando.jsx";
import Mensagem from "../feedback/Mensagem.jsx";
import Modal from "../feedback/Modal.jsx";
import LinkDePagamento from "./LinkDePagamento.jsx";
import EtiquetaDesistente from "../core/EtiquetaDesistente.jsx";
import EtiquetaDia from "../core/EtiquetaDia.jsx";
import { useNotificar } from "../../contexts/useNotificar.js";
import { useSessao } from "../../contexts/useSessao.js";
import { listarCriancas } from "../../services/criancas.js";
import {
  apadrinharComPagamento,
  baixarAgradecimento,
  gerarLinkDePagamento,
  marcarLinkAvisado,
  situacaoMercadoPago,
  subirComprovante,
} from "../../services/padrinhos.js";
import { dinheiro, formatarData } from "../../utils/dinheiro.js";
import { nomeCurto, primeiroNome } from "../../utils/nomes.js";
import { linkWhatsapp } from "../../utils/whatsapp.js";

// Busca por codigo e o "escape" que alcanca qualquer instituicao das edicoes
// do usuario, e cada uma fica registrada em log. Uma busca por codigo, uma
// linha de log — por isso o teto: colar uma lista de duzentos codigos nao
// pode virar duzentas consultas de uma tacada.
const TETO = 20;

const TIPOS = ["cesta", "festa"];
const PASSOS = ["Crianças", "Pagamento", "Confirmar"];
// O padrinho paga por Pix ou em dinheiro (o servidor confere o mesmo). O
// cartao nao e registrado: o sistema gera um link do Mercado Pago, e o
// pagamento entra sozinho quando o padrinho paga. So aparece com o Mercado Pago
// ligado no servidor.
const FORMAS = ["Pix", "Dinheiro"];
const LINK = "Cartão (link)";

/** Separa "SL03, SL04 SL06;SL13" em codigos, sem repetir. */
function separarCodigos(texto) {
  const partes = texto
    .split(/[\s,;]+/)
    .map((c) => c.trim())
    .filter(Boolean);
  return [...new Set(partes.map((c) => c.toUpperCase()))];
}

/** "2 cestas + 1 festa". */
function resumoTipos(escolhas) {
  const conta = { cesta: 0, festa: 0 };
  for (const e of escolhas) conta[e.tipo] += 1;
  const partes = [];
  if (conta.cesta)
    partes.push(`${conta.cesta} ${conta.cesta === 1 ? "cesta" : "cestas"}`);
  if (conta.festa)
    partes.push(`${conta.festa} ${conta.festa === 1 ? "festa" : "festas"}`);
  return partes.join(" + ");
}

/** Apadrinhar uma crianca, passo a passo: escolher, pagar, confirmar.
 *
 * Nao existe mais "reservar" uma crianca para pagar depois — a promessa
 * segurava a crianca para um padrinho que podia nunca pagar. Agora so se grava
 * quando tudo esta na mao, comprovante incluido, e o servidor grava criancas e
 * pagamento juntos, ou nada.
 *
 * Um passo por vez, e nao tudo numa tela: quem esta no telefone com o
 * padrinho resolve uma pergunta de cada vez — quais criancas, como pagou, e
 * so entao confere o resumo antes de gravar. Voltar nao perde nada.
 *
 * O valor nao e digitado: e a soma do preco de cada escolha, que vem da
 * edicao da crianca (cesta e festa custam diferente, e entre cidades o preco
 * e o da cidade dela).
 */
export default function ApadrinharCriancas({
  padrinho,
  aoMudar,
  aoFechar,
  // Pagina inteira em vez de janela — o caminho do celular.
  comoPagina = false,
}) {
  const { usuario } = useSessao();
  const notificar = useNotificar();
  const [passo, definirPasso] = useState(0);
  // Depois de gravar: o padrinho atualizado e as criancas que acabaram de
  // entrar, para o fim do fluxo — o agradecimento. No celular e uma pagina,
  // no computador a mesma janela.
  const [concluido, definirConcluido] = useState(null);
  const [baixando, definirBaixando] = useState(false);
  // Os dois gestos do fim, para a tela dizer o que ja foi feito e o que falta.
  const [baixou, definirBaixou] = useState(false);
  const [enviou, definirEnviou] = useState(false);

  const [texto, definirTexto] = useState("");
  const [procurando, definirProcurando] = useState(false);
  const [erro, definirErro] = useState("");

  // Um item por codigo procurado, na ordem em que foi escrito.
  const [resultados, definirResultados] = useState([]);
  // As escolhas: "idDaCrianca:tipo".
  const [marcadas, definirMarcadas] = useState([]);

  const [data, definirData] = useState(() =>
    new Date().toISOString().slice(0, 10),
  );
  const [forma, definirForma] = useState(FORMAS[0]);
  const [observacoes, definirObservacoes] = useState("");
  const [arquivo, definirArquivo] = useState(null);
  const [salvando, definirSalvando] = useState(false);

  // O link do cartao: se o servidor oferece, e o link que acabou de nascer.
  const [mercadoPago, definirMercadoPago] = useState({ ligado: false, minutos: 30 });
  const [gerado, definirGerado] = useState(null);
  const porLink = forma === LINK;
  const formas = mercadoPago.ligado ? [...FORMAS, LINK] : FORMAS;

  useEffect(() => {
    let valido = true;
    situacaoMercadoPago()
      .then((r) => valido && definirMercadoPago(r))
      .catch(() => {});
    return () => {
      valido = false;
    };
  }, []);

  /** Por que este tipo desta crianca nao pode ser escolhido — ou "" se pode.
   *
   *  A promessa antiga ainda conta: ela segura o lugar no banco, que e unico
   *  por (crianca, tipo). Se a tela a ignorasse, ofereceria uma escolha que o
   *  servidor vai recusar. */
  function bloqueio(crianca, tipo) {
    if (crianca[`tem_padrinho_${tipo}`]) return "já apadrinhada";
    if (crianca[`promessa_${tipo}`]) return "reservada, a pagar";
    // A festa so abre quando a coordenacao geral comeca a campanha dela.
    if (tipo === "festa" && !crianca.festa_liberada) return "ainda não liberada";
    // Cesta e festa tem responsaveis diferentes: o comissario pode ter uma
    // e nao a outra da mesma crianca.
    if (tipo === "cesta" && foraDaCesta(crianca)) {
      return crianca.comissario ? `é de ${nomeCurto(crianca.comissario)}` : "sem responsável";
    }
    if (tipo === "festa" && foraDaFesta(crianca)) {
      return crianca.comissario_festa
        ? `com ${nomeCurto(crianca.comissario_festa)}`
        : "com a coordenação";
    }
    return "";
  }

  /** Ja tem padrinho (ou promessa) neste tipo — o lugar esta tomado. */
  function tomado(crianca, tipo) {
    return Boolean(crianca[`tem_padrinho_${tipo}`] || crianca[`promessa_${tipo}`]);
  }

  /** Esta crianca nao e da lista de quem esta olhando?
   *
   *  A busca por codigo ACHA crianca de qualquer instituicao das suas
   *  edicoes, mas achar nao e poder ligar: o comissario so apadrinha as
   *  atribuidas a ele, e o backend recusa as outras. Vale so para quem e
   *  filtrado crianca a crianca. */
  function soAtribuidas(crianca) {
    if (!crianca || usuario.admin_geral) return false;
    return Boolean(
      usuario.vinculos.find((v) => v.edicao_id === crianca.edicao_id)
        ?.so_criancas_atribuidas,
    );
  }

  /** A cesta desta crianca nao e de quem olha. */
  function foraDaCesta(crianca) {
    return soAtribuidas(crianca) && crianca.comissario_id !== usuario.id;
  }

  /** A festa desta crianca nao e de quem olha: ela e de quem a coordenacao
   *  escolheu, e enquanto ninguem foi escolhido, da coordenacao. */
  function foraDaFesta(crianca) {
    return soAtribuidas(crianca) && crianca.comissario_festa_id !== usuario.id;
  }

  /** Nem a cesta nem a festa desta crianca sao de quem olha. */
  function foraDaMinhaLista(crianca) {
    return foraDaCesta(crianca) && foraDaFesta(crianca);
  }

  /** A crianca inteira esta fora: nao e da lista, ou desistiu. */
  function barrada(crianca) {
    return (
      !crianca || foraDaMinhaLista(crianca) || Boolean(crianca.desistiu_em)
    );
  }

  const soMinhaLista =
    !usuario.admin_geral &&
    usuario.vinculos.some((v) => v.so_criancas_atribuidas);

  /* O comissario nao procura por codigo: ele ESCOLHE da propria lista. Ele
     so pode apadrinhar as criancas atribuidas a ele, entao a lista inteira
     cabe na tela, e digitar codigo era trabalho a toa — e porta para errar.
     Quem coordena continua com a busca, porque alcanca a edicao inteira. */
  const modoLista =
    !usuario.admin_geral &&
    Boolean(
      usuario.vinculos.find((v) => v.edicao_id === padrinho.edicao_id)
        ?.so_criancas_atribuidas,
    );
  /* Quem coordena tambem pode ter criancas atribuidas a si (02/12/2026): a
     coordenacao capta como qualquer comissario. Essas aparecem prontas na
     lista, como para o comissario, e a busca por codigo continua em cima para
     o resto da edicao. Sem nenhuma atribuida, fica so a busca. */
  const [carregandoLista, definirCarregandoLista] = useState(true);
  // Os codigos que vieram da lista atribuida: nao saem com o X, porque nao
  // foram procurados.
  const [daMinhaLista, definirDaMinhaLista] = useState(() => new Set());

  useEffect(() => {
    let valido = true;
    (async () => {
      try {
        // Pagina a pagina ate o fim: a lista de um comissario e curta, mas o
        // servidor entrega no maximo 200 por vez. Para o comissario o
        // servidor ja recorta as dele; para quem coordena, o filtro pede as
        // atribuidas a ele (cesta ou festa).
        const todas = [];
        for (let pagina = 1; ; pagina += 1) {
          const r = await listarCriancas({
            edicao_id: padrinho.edicao_id,
            ...(modoLista ? {} : { comissario_id: usuario.id }),
            pagina,
            por_pagina: 200,
          });
          todas.push(...r.itens);
          if (todas.length >= r.total || r.itens.length === 0) break;
        }
        if (!valido) return;
        todas.sort((a, b) => a.codigo.localeCompare(b.codigo, "pt-BR", { numeric: true }));
        definirDaMinhaLista(new Set(todas.map((c) => c.codigo)));
        // Por cima do que ja tiver sido procurado enquanto a lista carregava.
        definirResultados((atual) => {
          const ja = new Set(todas.map((c) => c.codigo));
          return [
            ...todas.map((c) => ({ codigo: c.codigo, crianca: c })),
            ...atual.filter((r) => !ja.has(r.codigo)),
          ];
        });
      } catch (e) {
        // Para quem coordena a lista e uma ajuda: sem ela, fica a busca.
        if (valido && modoLista) definirErro(e.message);
      } finally {
        if (valido) definirCarregandoLista(false);
      }
    })();
    return () => {
      valido = false;
    };
  }, [modoLista, padrinho.edicao_id, usuario.id]);
  const temMinhaLista = daMinhaLista.size > 0;

  const achadas = resultados.filter((r) => r.crianca);
  const escolhas = achadas.flatMap((r) =>
    TIPOS.filter((t) => marcadas.includes(`${r.crianca.id}:${t}`)).map((t) => ({
      crianca: r.crianca,
      tipo: t,
      valor: Number(r.crianca[`valor_${t}`] ?? 0),
    })),
  );
  const total = escolhas.reduce((s, e) => s + e.valor, 0);

  // O que ainda impede de seguir, em cada passo. Vira a frase do rodape e o
  // motivo de o botao estar inativo — os dois saem daqui.
  const falta = [
    escolhas.length === 0 ? "Procure as crianças e marque cesta ou festa." : "",
    !arquivo && !porLink ? "Escolha o comprovante para continuar." : "",
    "",
  ][passo];

  function alternar(crianca, tipo) {
    const chave = `${crianca.id}:${tipo}`;
    definirMarcadas((atual) =>
      atual.includes(chave)
        ? atual.filter((x) => x !== chave)
        : [...atual, chave],
    );
  }

  /** O atalho de quem leva "a cesta de todas": marca o tipo onde ele cabe. */
  function marcarTodas(tipo) {
    const livres = achadas
      .filter((r) => !barrada(r.crianca) && !bloqueio(r.crianca, tipo))
      .map((r) => `${r.crianca.id}:${tipo}`);
    const todasJa = livres.every((c) => marcadas.includes(c));
    definirMarcadas((atual) =>
      todasJa
        ? atual.filter((c) => !livres.includes(c))
        : [...new Set([...atual, ...livres])],
    );
  }

  async function procurar() {
    const codigos = separarCodigos(texto);
    definirErro("");
    if (codigos.length === 0) return;
    if (codigos.length > TETO) {
      definirErro(`Procure no máximo ${TETO} códigos por vez.`);
      return;
    }

    definirProcurando(true);
    try {
      // Em paralelo: sao consultas independentes e pequenas.
      const achados = await Promise.all(
        codigos.map(async (codigo) => {
          try {
            const { itens } = await listarCriancas({ codigo });
            return itens.length
              ? { codigo, crianca: itens[0] }
              : { codigo, crianca: null, estado: "nao-encontrada" };
          } catch (e) {
            return { codigo, crianca: null, estado: "falhou", erro: e.message };
          }
        }),
      );
      // Uma nova busca SOMA a lista, e nao a substitui: o padrinho lembra de
      // mais uma crianca no meio da conversa, e o que ja foi marcado fica.
      definirResultados((atual) => {
        const ja = new Set(atual.map((r) => r.codigo));
        return [...atual, ...achados.filter((r) => !ja.has(r.codigo))];
      });
      definirTexto("");
    } finally {
      definirProcurando(false);
    }
  }

  function tirar(codigo, crianca) {
    definirResultados((atual) => atual.filter((r) => r.codigo !== codigo));
    if (crianca) {
      definirMarcadas((atual) =>
        atual.filter((c) => !c.startsWith(`${crianca.id}:`)),
      );
    }
  }

  /** Pagou pelo link: as criancas do link estao pagas, e o fluxo segue para
   *  o agradecimento, igual ao Pix. */
  function linkPago(atualizado) {
    aoMudar?.(atualizado);
    if (atualizado.ultimo_link?.status !== "pago") {
      // Cancelado ou vencido: o link sai da tela.
      if (atualizado.ultimo_link?.status !== "aguardando") aoFechar();
      return;
    }
    const pagamento = atualizado.ultimo_link.pagamento_id;
    // A pessoa esta vendo o agradecimento aqui mesmo: o aviso do canto da
    // tela, para este link, ja nao tem o que dizer.
    marcarLinkAvisado(atualizado.ultimo_link.id).catch(() => {});
    const novas = new Set(escolhas.map((e) => e.crianca.id));
    const porCrianca = new Map();
    for (const a of atualizado.apadrinhamentos) {
      if (a.pago && novas.has(a.crianca_id) && !porCrianca.has(a.crianca_id)) {
        porCrianca.set(a.crianca_id, a);
      }
    }
    definirGerado(null);
    definirConcluido({
      padrinho: atualizado,
      apadrinhamentos: [...porCrianca.values()],
      pagamento,
    });
  }

  async function confirmarPorLink() {
    definirErro("");
    definirSalvando(true);
    try {
      const atualizado = await gerarLinkDePagamento(padrinho.id, {
        criancas: escolhas.map((e) => ({ crianca_id: e.crianca.id, tipo: e.tipo })),
      });
      aoMudar?.(atualizado);
      definirGerado(atualizado);
    } catch (e) {
      definirErro(e.message);
    } finally {
      definirSalvando(false);
    }
  }

  async function confirmar() {
    if (porLink) return confirmarPorLink();
    definirErro("");
    definirSalvando(true);
    try {
      const atualizado = await apadrinharComPagamento(padrinho.id, {
        criancas: escolhas.map((e) => ({
          crianca_id: e.crianca.id,
          tipo: e.tipo,
        })),
        data,
        forma,
        observacoes: observacoes.trim() || null,
      });
      aoMudar?.(atualizado);

      // O comprovante vem depois e em separado: se ele falhar, o apadrinhamento
      // e o pagamento ja estao gravados, e o arquivo entra pela aba Pagamentos.
      try {
        await subirComprovante(atualizado.ultimo_pagamento_id, arquivo);
        // A tela final ja diz que deu certo; o recado so cobriria o botao
        // de concluir.
      } catch (e) {
        notificar(
          `Apadrinhado e pago, mas o comprovante não subiu: ${e.message} ` +
            "Envie o arquivo pela aba Pagamentos.",
        );
      }
      // O fluxo nao acaba aqui: o comissario esta com o padrinho na conversa,
      // e o agradecimento e o proximo gesto — no celular e no computador. Um
      // por crianca: cesta e festa da mesma crianca sao o mesmo agradecimento.
      const novas = new Set(escolhas.map((e) => e.crianca.id));
      const porCrianca = new Map();
      for (const a of atualizado.apadrinhamentos) {
        if (a.pago && novas.has(a.crianca_id) && !porCrianca.has(a.crianca_id)) {
          porCrianca.set(a.crianca_id, a);
        }
      }
      definirConcluido({ padrinho: atualizado, apadrinhamentos: [...porCrianca.values()] });
    } catch (e) {
      definirErro(e.message);
    } finally {
      definirSalvando(false);
    }
  }

  // No celular os botoes crescem para o tamanho do dedo, e o Continuar perde
  // o valor e encurta o rotulo final: lado a lado com o Voltar, numa tela de
  // 360px, o texto longo nao cabia.
  const tamanho = comoPagina ? "md" : "sm";
  const rodape = (
    <div className="passos__rodape">
      {passo === 0 ? (
        <Button size={tamanho} variant="ghost" onClick={aoFechar}>
          Cancelar
        </Button>
      ) : (
        <Button
          size={tamanho}
          variant="ghost"
          onClick={() => definirPasso(passo - 1)}
          disabled={salvando}
        >
          Voltar
        </Button>
      )}
      {falta && <span className="pagamento__falta">{falta}</span>}
      {passo < PASSOS.length - 1 ? (
        <Button
          size={tamanho}
          variant="secondary"
          disabled={Boolean(falta)}
          onClick={() => definirPasso(passo + 1)}
        >
          {passo === 0 && escolhas.length > 0 && !comoPagina
            ? `Continuar · ${dinheiro(total)}`
            : "Continuar"}
        </Button>
      ) : (
        <Button
          size={tamanho}
          variant="secondary"
          onClick={confirmar}
          carregando={salvando}
        >
          {porLink
            ? "Gerar link de pagamento"
            : comoPagina
              ? "Apadrinhar e pagar"
              : "Apadrinhar e registrar pagamento"}
        </Button>
      )}
    </div>
  );

  /* Onde se esta e o que vem depois. So mostra; quem anda e o rodape. */
  const faixaDePassos = (
    <ol className="passos" aria-label="Passos">
      {PASSOS.map((nome, i) => (
        <li
          key={nome}
          className={`passos__item ${i === passo ? "passos__item--atual" : ""} ${
            i < passo ? "passos__item--feito" : ""
          }`}
          aria-current={i === passo ? "step" : undefined}
        >
          <span className="passos__numero">{i < passo ? <Visto t={12} /> : i + 1}</span>
          {nome}
        </li>
      ))}
    </ol>
  );

  const conteudo = (
    <>
      <Mensagem tipo="erro">{erro}</Mensagem>

      {passo === 0 && passoCriancas()}
      {passo === 1 && passoPagamento()}
      {passo === 2 && passoConfirmar()}
    </>
  );

  /* No celular o passo a passo e uma PAGINA, e nao uma janela: o modal
     espremia a lista de criancas e o teclado aberto cobria o rodape. Ela
     cobre a tela inteira em tres faixas — os passos fixos em cima, os botoes
     fixos embaixo, e so o meio rola. Assim, com vinte criancas na lista, o
     Continuar e o "onde estou" continuam a vista. */
  if (comoPagina && concluido) {
    return createPortal(telaFinal(), document.body);
  }

  if (gerado) {
    const meio = meioDoLink();
    const pe = (
      <div className="passos__rodape">
        <Button size={tamanho} variant="ghost" onClick={aoFechar}>
          Fechar
        </Button>
      </div>
    );
    if (comoPagina) {
      return createPortal(
        <div className="apadrinhar-pagina">
          <header className="apadrinhar-pagina__topo">
            <div className="pagina__eyebrow">Apadrinhar com {padrinho.nome}</div>
            <h1 className="pagina__titulo">Link de pagamento</h1>
          </header>
          <div className="apadrinhar-pagina__meio">{meio}</div>
          <div className="apadrinhar-pagina__rodape">{pe}</div>
        </div>,
        document.body,
      );
    }
    return (
      <Modal
        rotulo={`Apadrinhar com ${padrinho.nome.split(" ")[0]}:`}
        titulo="Link de pagamento"
        aoFechar={aoFechar}
        tamanho="largo"
        rodape={pe}
      >
        {meio}
      </Modal>
    );
  }

  if (comoPagina) {
    // Por portal, direto no <body>: dentro da arvore do layout, qualquer
    // ancestral com transform ou overflow vira a referencia do `fixed` e
    // corta a pagina.
    return createPortal(
      <div className="apadrinhar-pagina">
        <header className="apadrinhar-pagina__topo">
          <button
            type="button"
            className="pasta-aberta__voltar"
            onClick={() => !salvando && aoFechar()}
          >
            ← {padrinho.nome.split(" ")[0]}
          </button>
          <div className="pagina__eyebrow">Apadrinhar com {padrinho.nome}</div>
          <h1 className="pagina__titulo">{PASSOS[passo]}</h1>
          {faixaDePassos}
        </header>
        <div className="apadrinhar-pagina__meio">{conteudo}</div>
        <div className="apadrinhar-pagina__rodape">{rodape}</div>
      </div>,
      document.body,
    );
  }

  if (concluido) {
    return (
      <Modal
        rotulo={`Apadrinhar com ${padrinho.nome.split(" ")[0]}:`}
        titulo="Apadrinhado!"
        aoFechar={aoFechar}
        rodape={rodapeFinal()}
      >
        {meioFinal()}
      </Modal>
    );
  }

  return (
    <Modal
      rotulo={`Apadrinhar com ${padrinho.nome.split(" ")[0]}:`}
      titulo={PASSOS[passo]}
      aoFechar={() => !salvando && aoFechar()}
      tamanho="grande"
      rodape={rodape}
    >
      {faixaDePassos}
      {conteudo}
    </Modal>
  );

  /** Baixa o agradecimento de cada crianca nova, um arquivo por vez. Em
   *  serie e com pausa: disparados juntos, o navegador descarta parte. */
  async function baixarAgradecimentos() {
    definirErro("");
    definirBaixando(true);
    try {
      for (const a of concluido.apadrinhamentos) {
        await baixarAgradecimento(a.id);
        await new Promise((pronto) => setTimeout(pronto, 400));
      }
      definirBaixou(true);
    } catch (e) {
      definirErro(e.message);
    } finally {
      definirBaixando(false);
    }
  }

  /** O que o fim do fluxo diz e oferece: o mesmo no celular e no
   *  computador. Muda so onde a imagem cai (galeria ou downloads). */
  function dadosFinais() {
    const { padrinho: atual, apadrinhamentos } = concluido;
    const nomes = apadrinhamentos.map((a) => a.crianca_primeiro_nome);
    const criancas =
      nomes.length > 1 ? `${nomes.slice(0, -1).join(", ")} e ${nomes.at(-1)}` : nomes[0];
    const zap = linkWhatsapp(
      atual.whatsapp,
      `Oi, ${primeiroNome(atual.nome)}! Obrigado por apadrinhar ${criancas} no Natal Lumen. ` +
        "Segue o nosso agradecimento.",
    );
    return { atual, apadrinhamentos, criancas, zap };
  }

  /** Depois de gerar o link: manda-lo ao padrinho e esperar. A tela confere
   *  sozinha de tempos em tempos; quando o pagamento cai, vira o fim normal,
   *  com o agradecimento. */
  function meioDoLink() {
    return (
      <LinkDePagamento
        link={gerado.ultimo_link}
        padrinho={gerado}
        aoMudar={linkPago}
        vigiar
      />
    );
  }

  /** O fim do fluxo: deu certo, e o agradecimento a um toque. */
  function meioFinal() {
    const { atual, apadrinhamentos, criancas, zap } = dadosFinais();
    const ondeCai = comoPagina ? "na galeria do seu celular" : "na pasta de downloads";
    return (
      <>
        <Mensagem tipo="erro">{erro}</Mensagem>
        <p className="apadrinhar-final__texto">
          <Visto t={16} /> {primeiroNome(atual.nome)} apadrinhou {criancas}.{" "}
          {concluido.pagamento
            ? "O pagamento no cartão foi aprovado e já está registrado."
            : "O pagamento já está registrado."}
        </p>

        {/* Os dois gestos, na ordem, como dois passos grandes que chamam o
            dedo — e nao dois botoes comuns no fim da tela, que quem acabou
            de apadrinhar passava sem perceber que ainda faltava o
            agradecimento. O passo da vez fica destacado; o feito ganha o
            visto. O link do WhatsApp so leva texto: a imagem vai pela
            galeria, e por isso baixar vem primeiro. */}
        <h2 className="apadrinhar-final__chamada">
          {baixou && enviou ? "Tudo certo!" : "Agora, agradeça ao padrinho"}
        </h2>
        <div className="passo-final__lista">
          <button
            type="button"
            className={`passo-final ${!baixou ? "passo-final--vez" : "passo-final--feito"}`}
            onClick={baixarAgradecimentos}
            disabled={baixando}
          >
            <span className="passo-final__icone" aria-hidden="true">
              {baixou ? <Visto t={24} /> : <Baixar t={24} />}
            </span>
            <span className="passo-final__texto">
              <span className="passo-final__numero">Passo 1</span>
              <strong>
                {baixando
                  ? "Baixando..."
                  : apadrinhamentos.length === 1
                    ? "Baixe o agradecimento"
                    : `Baixe os ${apadrinhamentos.length} agradecimentos`}
              </strong>
              <span>
                {baixou
                  ? comoPagina
                    ? "Salvo no celular."
                    : "Salvo no computador."
                  : `A imagem fica ${ondeCai}.`}
              </span>
              {/* A "pilula" de acao: e o que faz o cartao ler como botao, e
                  nao como aviso. */}
              <span className="passo-final__acao">
                <Baixar t={16} />
                {baixou ? "Baixar de novo" : "Baixar agora"}
              </span>
            </span>
          </button>

          <button
            type="button"
            className={`passo-final ${
              enviou ? "passo-final--feito" : baixou ? "passo-final--vez" : ""
            }`}
            disabled={!zap}
            onClick={() => {
              window.open(zap, "_blank", "noopener");
              definirEnviou(true);
            }}
          >
            <span className="passo-final__icone" aria-hidden="true">
              {enviou ? <Visto t={24} /> : <Conversa t={24} />}
            </span>
            <span className="passo-final__texto">
              <span className="passo-final__numero">Passo 2</span>
              <strong>Envie no WhatsApp de {primeiroNome(atual.nome)}</strong>
              <span>
                {!zap
                  ? "Este padrinho não tem WhatsApp válido cadastrado."
                  : enviou
                    ? `Conversa aberta. Anexe a imagem ${ondeCai} e envie.`
                    : "A conversa abre com a mensagem pronta. Anexe a imagem que você baixou."}
              </span>
              {zap && (
                <span className="passo-final__acao">
                  <Conversa t={16} />
                  {enviou ? "Abrir de novo" : "Abrir o WhatsApp"}
                </span>
              )}
            </span>
          </button>
        </div>
      </>
    );
  }

  function rodapeFinal() {
    return (
      <div className="passos__rodape">
        {/* Concluir antes de agradecer e possivel — o padrinho pode ter
            WhatsApp errado —, mas o botao diz que ficou faltando. */}
        <Button variant={baixou && enviou ? "primary" : "ghost"} onClick={aoFechar}>
          {baixou && enviou ? "Concluir" : "Concluir sem agradecer"}
        </Button>
      </div>
    );
  }

  function telaFinal() {
    const { atual } = dadosFinais();
    return (
      <div className="apadrinhar-pagina">
        <header className="apadrinhar-pagina__topo">
          <div className="pagina__eyebrow">Apadrinhar com {atual.nome}</div>
          <h1 className="pagina__titulo">Apadrinhado!</h1>
        </header>
        <div className="apadrinhar-pagina__meio">{meioFinal()}</div>
        <div className="apadrinhar-pagina__rodape">{rodapeFinal()}</div>
      </div>
    );
  }

  /* Funcoes que devolvem JSX, e nao componentes: declarados aqui dentro,
     nasceriam diferentes a cada render e os campos perderiam o foco. */

  function passoCriancas() {
    if (modoLista) {
      return (
        <>
          <p className="campo__dica" style={{ marginTop: 0 }}>
            As crianças da sua lista. Marque cesta ou festa nas que este padrinho vai
            apadrinhar.
          </p>
          {carregandoLista ? (
            <Carregando>Buscando as suas crianças...</Carregando>
          ) : resultados.length === 0 ? (
            <p className="campo__dica">
              Nenhuma criança atribuída a você nesta edição. Fale com a coordenação.
            </p>
          ) : (
            listaDeCriancas()
          )}
        </>
      );
    }
    return (
      <>
        <p className="campo__dica" style={{ marginTop: 0 }}>
          {temMinhaLista
            ? "As crianças da sua lista estão abaixo. Para outra criança, busque pelo código, várias de uma vez separadas por vírgula."
            : "Busque pelo código da criança, várias de uma vez separadas por vírgula."}
          {soMinhaLista && " Você apadrinha só as crianças da sua lista."}
        </p>

        <div className="ficha__acao">
          <Entrada
            classe="campo--cresce"
            aria-label="Códigos das crianças"
            placeholder="SL03, SL04, SL06"
            value={texto}
            onChange={(e) => definirTexto(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                procurar();
              }
            }}
          />
          <Button
            variant="ghost"
            size={tamanho}
            onClick={procurar}
            disabled={!texto.trim()}
            carregando={procurando}
          >
            Procurar
          </Button>
        </div>

        {carregandoLista && resultados.length === 0 ? (
          <Carregando>Buscando as suas crianças...</Carregando>
        ) : (
          resultados.length > 0 && listaDeCriancas()
        )}
      </>
    );
  }

  function passoPagamento() {
    return (
      <div className="formulario-compacto">
        {/* O valor em cima: e o numero que se confere contra o comprovante. */}
        <div className="pagamento__soma passos__total">
          <span className="pagamento__valor">{dinheiro(total)}</span>
          <span className="pagamento__tipos">{resumoTipos(escolhas)}</span>
        </div>

        <div className="linha-campos">
          {!porLink && (
            <Entrada
              rotulo="Data"
              tipo="date"
              value={data}
              onChange={(e) => definirData(e.target.value)}
            />
          )}
          <Selecao
            rotulo="Forma"
            value={forma}
            onChange={(e) => definirForma(e.target.value)}
          >
            {formas.map((f) => (
              <option key={f} value={f}>
                {f}
              </option>
            ))}
          </Selecao>
        </div>

        {porLink ? (
          <p className="campo__dica" style={{ margin: 0 }}>
            O sistema gera um link do Mercado Pago para o padrinho pagar no cartão. As
            crianças ficam reservadas por {mercadoPago.minutos} minutos. Se ele não pagar
            nesse prazo, elas voltam a ficar livres. Não precisa de comprovante: o
            pagamento entra sozinho quando for aprovado.
          </p>
        ) : (
          <>
        <label className={`arquivo ${arquivo ? "arquivo--cheio" : ""}`}>
          <span className="arquivo__rotulo">
            {arquivo && <Visto t={14} />}
            Comprovante
            {!arquivo && <span className="arquivo__exigido">obrigatório</span>}
          </span>
          <input
            type="file"
            accept="image/jpeg,image/png,application/pdf"
            onChange={(e) => definirArquivo(e.target.files?.[0] ?? null)}
          />
          <span className="arquivo__estado">
            {arquivo
              ? arquivo.name
              : "Foto do Pix, print ou PDF do banco. Sem ele não há como conferir o valor depois."}
          </span>
        </label>

        <AreaTexto
          rotulo="Observação"
          linhas={2}
          value={observacoes}
          onChange={(e) => definirObservacoes(e.target.value)}
          dica="O que este dinheiro tem de diferente. Opcional, e aparece na linha dele no Financeiro."
        />
          </>
        )}
      </div>
    );
  }

  /* O resumo antes de gravar: o total em cima (e o numero que se confere com
     o padrinho), as criancas numa lista simples, e embaixo so o que ainda nao
     foi dito. Uma escala de letra so: rotulo pequeno, texto de leitura, e o
     total como unico destaque. */
  function passoConfirmar() {
    return (
      <div className="resumo">
        <div className="resumo__total">
          <span className="resumo__rotulo">Total</span>
          <span className="resumo__valor">{dinheiro(total)}</span>
          <span className="resumo__detalhe">{resumoTipos(escolhas)}</span>
        </div>

        <ul className="resumo__criancas">
          {escolhas.map((e) => (
            <li key={`${e.crianca.id}:${e.tipo}`}>
              <span className="resumo__codigo">{e.crianca.codigo}</span>
              <span className="resumo__nome">
                {e.crianca.nome}, {e.crianca.idade}
              </span>
              <span className="resumo__tipo">
                {e.tipo} · {dinheiro(e.valor)}
              </span>
            </li>
          ))}
        </ul>

        <dl className="resumo__dados">
          <dt>Pagamento</dt>
          <dd>
            {porLink ? "Cartão, pelo link do Mercado Pago" : `${forma} em ${formatarData(data)}`}
            {/* A regra da reserva junto do pagamento a que ela pertence, e nao
                solta no fim da tela. */}
            {porLink && (
              <span className="resumo__nota">
                O link vale {mercadoPago.minutos} minutos. Sem pagamento nesse prazo, as
                crianças voltam a ficar livres.
              </span>
            )}
          </dd>
          {!porLink && (
            <>
              <dt>Comprovante</dt>
              <dd>{arquivo?.name}</dd>
            </>
          )}
          {!porLink && observacoes.trim() && (
            <>
              <dt>Observação</dt>
              <dd>{observacoes.trim()}</dd>
            </>
          )}
        </dl>

      </div>
    );
  }

  function listaDeCriancas() {
    return (
      <div className="ficha__lista" style={{ marginTop: "var(--space-4)" }}>
        {/* Na lista do comissario, "em todas" marcaria a lista inteira dele
            para um padrinho so — nunca e o que se quer. */}
        {achadas.length > 1 && !modoLista && !temMinhaLista && (
          <div className="ficha__linha ficha__linha--cabecalho">
            <span className="ficha__linha-nome">{achadas.length} crianças</span>
            <span className="ficha__linha-acoes apadrinhar__escolhas">
              {TIPOS.filter(
                (t) => t !== "festa" || achadas.some((r) => r.crianca.festa_liberada),
              ).map((t) => (
                <button
                  key={t}
                  type="button"
                  className="link-conferir"
                  onClick={() => marcarTodas(t)}
                >
                  {t} em todas
                </button>
              ))}
            </span>
          </div>
        )}

        {resultados.map((r) => {
          const c = r.crianca;
          const fora = c && foraDaMinhaLista(c);
          // Cesta e festa ja tomadas: a crianca esta apadrinhada, e a linha
          // fica a vista mas sem nada para tocar.
          // Ou nada mais a escolher agora: a cesta tomada e a festa ainda
          // fechada. A etiqueta e que diz qual dos dois casos e.
          const completa = c && TIPOS.every((t) => bloqueio(c, t));
          return (
            <div
              key={r.codigo}
              className={`ficha__linha ${completa ? "apadrinhar__linha--completa" : ""}`}
            >
              <span
                className="ficha__linha-nome"
                title={c ? c.instituicao : undefined}
              >
                {c ? (
                  <>
                    <span className="ficha__linha-codigo">{c.codigo}</span>
                    {c.nome}, {c.idade}
                  </>
                ) : (
                  <span className="celula--vazia">{r.codigo}</span>
                )}
              </span>

              <span className="ficha__linha-etiquetas">
                {/* O dia da crianca no evento: o padrinho que vai ao evento
                    escolhe pelo dia em que pode ir. */}
                {c?.dia_evento && (
                  <EtiquetaDia data={c.dia_evento} descricao={c.dia_evento_descricao} />
                )}
                {c?.desistiu_em && <EtiquetaDesistente />}
                {completa && !c.desistiu_em && (
                  /* Reservada por um link ainda nao e apadrinhada: diz que o
                     pagamento esta para entrar, e nao que ja entrou. */
                  <span className="etiqueta etiqueta--ok">
                    {TIPOS.some((t) => c[`promessa_${t}`])
                      ? "aguardando pagamento"
                      : TIPOS.every((t) => tomado(c, t))
                        ? "apadrinhada"
                        : "cesta apadrinhada"}
                  </span>
                )}
                {fora && (
                  <span
                    className="etiqueta etiqueta--parado"
                    title={
                      c.comissario
                        ? `${c.nome} está na lista de ${c.comissario}. ` +
                          "Cada comissário apadrinha as crianças atribuídas a ele."
                        : `${c.nome} ainda não tem comissário responsável. ` +
                          "Fale com a coordenação para recebê-la na sua lista."
                    }
                  >
                    {c.comissario
                      ? `é de ${nomeCurto(c.comissario)}`
                      : "sem responsável"}
                  </span>
                )}
                {r.estado === "nao-encontrada" && (
                  <span className="etiqueta etiqueta--parado">
                    não encontrada
                  </span>
                )}
                {r.estado === "falhou" && (
                  <span className="etiqueta etiqueta--parado" title={r.erro}>
                    erro na busca
                  </span>
                )}
              </span>

              <span className="ficha__linha-acoes apadrinhar__escolhas">
                {/* Cesta e festa lado a lado, cada uma com o preco: o
                        padrinho escolhe uma, a outra ou as duas. O tipo ja
                        tomado aparece travado, com o motivo escrito. */}
                {c &&
                  !barrada(c) &&
                  !completa &&
                  TIPOS.map((t) => {
                    const motivo = bloqueio(c, t);
                    return (
                      <label
                        key={t}
                        className="marcavel"
                        title={motivo ? `${t}: ${motivo}` : undefined}
                        style={motivo ? { opacity: 0.5 } : undefined}
                      >
                        <input
                          type="checkbox"
                          disabled={Boolean(motivo)}
                          checked={marcadas.includes(`${c.id}:${t}`)}
                          onChange={() => alternar(c, t)}
                        />
                        {t} {motivo ? `· ${motivo}` : dinheiro(c[`valor_${t}`])}
                      </label>
                    );
                  })}
                {/* Tirar so faz sentido no que foi procurado: a lista do
                    comissario e a lista dele, e nao uma busca. */}
                {!modoLista && !daMinhaLista.has(r.codigo) && (
                  <BotaoIcone
                    titulo={`Tirar ${c ? c.nome : r.codigo} da lista`}
                    tamanho={comoPagina ? "md" : "sm"}
                    onClick={() => tirar(r.codigo, c)}
                  >
                    <Xis t={14} />
                  </BotaoIcone>
                )}
              </span>
            </div>
          );
        })}
      </div>
    );
  }
}
