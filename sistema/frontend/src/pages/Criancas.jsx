import { useCallback, useEffect, useState } from "react";
import Rabisco from "../components/core/Rabisco.jsx";
import BotaoIcone from "../components/core/BotaoIcone.jsx";
import Button from "../components/core/Button.jsx";
import { Entrada, Selecao } from "../components/core/Campo.jsx";
import FaixaDeAbas from "../components/core/FaixaDeAbas.jsx";
import { Cuidado, Importar, Imprimir, Olho, Oracao, Xis } from "../components/core/icones.jsx";
import CelulaEditavel from "../components/dados/CelulaEditavel.jsx";
import CelulaIntercessao from "../components/dados/CelulaIntercessao.jsx";
import { VIVENCIAS } from "../services/intercessao.js";
import FichaCrianca from "../components/dados/FichaCrianca.jsx";
import FichaInstituicao from "../components/dados/FichaInstituicao.jsx";
import ImprimirLista from "../components/dados/ImprimirLista.jsx";
import { rotuloDoPerfil } from "../components/dados/perfis.js";
import Carregando from "../components/feedback/Carregando.jsx";
import ConfirmarExclusao from "../components/feedback/ConfirmarExclusao.jsx";
import EmptyState from "../components/feedback/EmptyState.jsx";
import Mensagem from "../components/feedback/Mensagem.jsx";
import Modal from "../components/feedback/Modal.jsx";
import { useNotificar } from "../contexts/useNotificar.js";
import { useSessao } from "../contexts/useSessao.js";
import useTelaEstreita from "../hooks/useTelaEstreita.js";
import { listarInstituicoes } from "../services/cadastros.js";
import {
  apagarCrianca,
  criarCrianca,
  dependenciasDaCrianca,
  editarCrianca,
  editarEmLote,
  listarComissarios,
  listarCriancas,
  resumoInstituicoes,
  salvarObservacaoComissario,
} from "../services/criancas.js";
import EtiquetaDia from "../components/core/EtiquetaDia.jsx";
import { tomDoDia } from "../utils/dias.js";
import { rotuloDia } from "../utils/dinheiro.js";
import ImportarLista from "./ImportarLista.jsx";
import { nomeCurto } from "../utils/nomes.js";

/** Como um responsavel se escreve nas listas desta tela.
 *
 *  A lista e quase toda de comissarios, e para eles o nome basta. Coordenacao e
 *  administracao geral tambem podem ficar com uma crianca no nome — mas sao
 *  poucas pessoas e alcancam a cidade inteira, entao aparecer ali sem aviso
 *  faria parecer que sao mais um comissario do time daquela escola.
 */
function comoAparece(membro) {
  return membro.papel === "Comissarios - comissario"
    ? membro.nome
    : `${membro.nome} · ${rotuloDoPerfil(membro.papel)}`;
}

/** O marcador de cesta ou de festa na linha da crianca.
 *
 *  Tres estados, e nao dois, desde que promessa deixou de ser apadrinhamento:
 *
 *  - cheio  — tem padrinho e o pagamento esta registrado;
 *  - ambar  — alguem prometeu e o dinheiro ainda nao entrou. NAO conta como
 *             apadrinhada em conta nenhuma, mas o lugar dela esta preso: e por
 *             isso que precisa de um estado proprio, e nao pode se parecer com
 *             a crianca que nao tem ninguem;
 *  - apagado — nao tem ninguem.
 */
function Marcador({ letra, tipo, feito, prometido, fechado }) {
  const estado = feito ? "marcador--feito" : prometido ? "marcador--parcial" : "";
  // A festa antes da campanha dela: apagada, e o porque na dica.
  const titulo = fechado && !feito && !prometido
    ? "A campanha da festa ainda não foi liberada"
    : feito
    ? `Tem padrinho de ${tipo}`
    : prometido
      ? `Padrinho de ${tipo} prometido, esperando o pagamento — ainda não conta como apadrinhada`
      : `Sem padrinho de ${tipo}`;
  return (
    <span className={`marcador ${estado} ${fechado ? "festa-fechada" : ""}`.trim()} title={titulo}>
      {letra}
    </span>
  );
}

const POR_PAGINA = 100;
// O teto que o servidor aceita por pagina. A impressao anda de pagina em
// pagina ate o fim, porque o papel tem de sair com a lista inteira.
const POR_PAGINA_MAXIMO = 200;
const TODAS = "todas";
const SEM_RESPONSAVEL = "sem";
// No lote da festa: cada crianca vai para quem responde pela cesta dela.
const FESTA_DA_CESTA = "cesta";
// O minimo que a coluna do nome guarda antes de a lista passar a rolar.
const LARGURA_MINIMA_DO_NOME = 200;

const NOVA = { instituicao_id: "", codigo: "", nome: "", idade: "", sexo: "F" };

/** Cesta ou festa no papel: o mesmo tres-estados do Marcador, em palavra. */
function padrinhoNoPapel(feito, prometido) {
  return feito ? "Sim" : prometido ? "Prometido" : "—";
}

/* O que a janela de exclusao diz alem da conta. Desistencia e quase sempre o
   caminho certo: guarda o cadastro e so tira a crianca do evento — e da para
   voltar atras ate a vespera. */
const NOTA_CRIANCA =
  "Se a criança apenas não vai ao evento, marque desistência na ficha dela em " +
  "vez de apagar — isso guarda o histórico e dá para voltar atrás.";

const SEXOS = [
  { valor: "F", rotulo: "F" },
  { valor: "M", rotulo: "M" },
];

export default function Criancas() {
  // A edicao vem da lateral: e a mesma para o sistema inteiro.
  const { usuario, pode, edicaoAtiva, edicao, vinculoAtivo } = useSessao();

  const [instituicoes, definirInstituicoes] = useState([]);
  const [abas, definirAbas] = useState([]);
  // De que edicao sao as abas carregadas: distingue "ainda nao chegaram" de
  // "chegaram vazias" (o comissario sem nenhuma instituicao atribuida).
  const [abasDaEdicao, definirAbasDaEdicao] = useState(null);
  const [abaAtiva, definirAbaAtiva] = useState(TODAS);
  // A ficha da instituicao da aba aberta: cadastro, dia, nucleo e equipe.
  const [vendoInstituicao, definirVendoInstituicao] = useState(false);

  const [criancas, definirCriancas] = useState({ itens: [], total: 0 });
  // Um campo so, por nome ou por codigo (o servidor procura nos dois). A
  // lista acompanha a digitacao, sem botao: `termo` e o que ja foi enviado,
  // um instante depois de a pessoa parar de digitar.
  const [busca, definirBusca] = useState("");
  const [termo, definirTermo] = useState("");
  const [pagina, definirPagina] = useState(1);
  // A busca vai ao servidor um instante depois de a pessoa parar de digitar.
  useEffect(() => {
    const espera = setTimeout(() => {
      definirTermo(busca.trim());
      definirPagina(1);
    }, 350);
    return () => clearTimeout(espera);
  }, [busca]);

  const [carregando, definirCarregando] = useState(true);
  const [erro, definirErro] = useState("");
  const notificar = useNotificar();

  const [marcadas, definirMarcadas] = useState([]);

  // Quem pode responder por uma crianca desta edicao: o time de comissarios e,
  // sem recorte de escola, a coordenacao e a administracao geral. Uma
  // instituicao e atendida por varios deles, e a coluna do responsavel diz
  // quem responde por cada crianca.
  const [comissarios, definirComissarios] = useState([]);
  const [filtroComissario, definirFiltroComissario] = useState("");
  // "" | "cesta" | "festa": so as criancas que ainda nao tem padrinho pago
  // daquele tipo (o prometido conta como faltando).
  const [filtroPadrinho, definirFiltroPadrinho] = useState("");
  const [atribuindo, definirAtribuindo] = useState(false);

  const [formAberto, definirFormAberto] = useState(false);
  const [campos, definirCampos] = useState(NOVA);
  const [salvando, definirSalvando] = useState(false);
  const [importando, definirImportando] = useState(false);
  const [imprimindo, definirImprimindo] = useState(false);
  const [fichaAberta, definirFichaAberta] = useState(null);

  // A exclusao em curso: { registro, dependencias, erro, apagando }. Num
  // estado so porque as quatro coisas andam juntas — abrir a janela zera as
  // outras tres, e fechar joga tudo fora.
  const [exclusao, definirExclusao] = useState(null);

  const podeEditar = pode("editar_criancas");
  // Duas familias de coluna que nem todo perfil recebe. Quem decide e o
  // servidor — sem a permissao os campos vem nulos —, e aqui a tela so deixa
  // de desenhar o que nao viria preenchido. A monitoria e a estrutura caem
  // nisto: nenhuma das duas trabalha com padrinho, e a monitoria tambem nao
  // com kit.
  const veCaptacao = pode("ver_padrinhos");
  // Depois que a campanha da festa comeca, a festa tem responsavel proprio:
  // uma coluna a mais, e o lote ganha o seletor da festa.
  const veFesta = veCaptacao && Boolean(edicao?.festa_liberada);
  // O comissario so ve a coluna do responsavel que e ele: quem recebeu so
  // festas nao ve "Comissario C." (nem o grupo, que e o do comissario da
  // cesta), e quem so tem cestas nao ve "Comissario F.". Se tem as duas,
  // ve as duas. As contagens vem so para o comissario e seguem a aba (o
  // filtro inteiro, nao a pagina). Sem nenhuma crianca, fica a da cesta.
  const minhasCesta = criancas.minhas_cesta;
  const minhasFesta = criancas.minhas_festa;
  const ehComissarioComContagem = minhasCesta != null && minhasFesta != null;
  const colunaCesta =
    veCaptacao && (!ehComissarioComContagem || minhasCesta > 0 || minhasFesta === 0);
  const colunaFesta = veFesta && (!ehComissarioComContagem || minhasFesta > 0);
  // Trocar SO o responsavel e um poder a parte: quem coordena a captacao
  // redistribui a lista entre o time sem poder criar nem renomear crianca.
  // Por isso a coluna do responsavel nao olha `podeEditar` como as outras.
  const podeAtribuir = podeEditar || pode("atribuir_comissario");
  // Marcar varias de uma vez existe para atribuir o responsavel em lote: e o
  // que a coordenacao dos comissarios faz ao distribuir a lista.
  const podeMarcar = podeAtribuir;
  const veKit = pode("gerenciar_kits");
  // A visao do comissario (o de base e a coordenacao da captacao): e so para
  // ele que a coluna de observacao existe — ele escreve ali o proprio recado
  // sobre a crianca ("a mae pediu tamanho 8"). A coordenacao geral le o
  // recado na ficha da crianca; os outros perfis nao o veem. Para ele o
  // check-in tambem aparece sempre: e quem acompanha se as criancas chegaram.
  const visaoComissario =
    Boolean(vinculoAtivo?.perfil?.startsWith("Comissarios")) && pode("editar_padrinhos");
  const escreveObservacao = visaoComissario;

  // No celular a planilha inteira nao cabe: ficam de pe as tres colunas que
  // fazem alguem reconhecer a crianca e saber o que falta nela — codigo, nome
  // e os padrinhos — e o resto vai para a ficha, a um toque de distancia.
  const estreita = useTelaEstreita();

  // A equipe da intercessao reza pela lista inteira, e nela so precisa saber
  // quem e a crianca, quantas ave-marias ja recebeu e as quatro vivencias para
  // marcar. Idade, dia, instituicao, cartoes e autorizacao saem: nao sao
  // assunto dela. Pelo perfil, como a visao do comissario: a administracao
  // geral tem todas as permissoes e continua vendo a lista de sempre.
  const visaoIntercessao = vinculoAtivo?.perfil === "Intercessao";
  const outrasColunas = !estreita && !visaoIntercessao;
  const colunaAveMarias = !estreita;
  // No celular a intercessao fica so com o nome e os quatro checkboxes: e la
  // que a equipe marca, de dedo, e cada coluna a mais empurrava os checkboxes
  // para fora da tela. Codigo, ave-marias e o olho saem; tocar no nome
  // continua abrindo a ficha.
  const intercessaoNoCelular = estreita && visaoIntercessao;

  // O check-in so acontece no dia do evento. Ate la a coluna seria uma fileira
  // de "nao" ocupando largura que o nome e a instituicao precisam mais — entao
  // ela so entra quando ha check-in feito.
  //
  // O `some` nao e redundante com a conta do servidor: a ficha aberta na
  // planilha devolve a crianca atualizada, e a coluna tem de aparecer no
  // mesmo instante, sem esperar a proxima busca.
  const mostrarCheckin =
    !visaoIntercessao &&
    (visaoComissario || criancas.com_checkin > 0 || criancas.itens.some((c) => c.checkin_em));

  useEffect(() => {
    let vivo = true;
    // So as desta edicao: o Natal Lumen dos adolescentes nao oferece as
    // instituicoes do outro (ver servicos/participacao.py).
    listarInstituicoes({ edicao_id: edicaoAtiva || undefined })
      .then((insts) => vivo && definirInstituicoes(insts))
      .catch((e) => vivo && definirErro(e.message));
    return () => {
      vivo = false;
    };
  }, [edicaoAtiva]);

  // Trocar de edicao na lateral recomeca a planilha: as abas, a pagina e as
  // linhas marcadas sao todas da edicao anterior. Ajustado durante o render, e
  // nao por efeito: evita uma busca jogada fora.
  const [ultimaEdicao, definirUltimaEdicao] = useState(edicaoAtiva);
  if (edicaoAtiva !== ultimaEdicao) {
    definirUltimaEdicao(edicaoAtiva);
    definirAbaAtiva(TODAS);
    definirPagina(1);
    definirMarcadas([]);
    // As abas tambem: sem isto, quem nao tem a aba "Todas" cairia na
    // primeira instituicao da edicao ANTERIOR.
    definirAbas([]);
    definirAbasDaEdicao(null);
  }

  // Comissario e monitor (os perfis presos as instituicoes atribuidas, que a
  // sessao marca com a lista `instituicoes`) nao tem a aba "Todas": trabalham
  // escola por escola, e a lista abre na primeira aba deles. A coordenacao,
  // que ve a edicao inteira, continua com ela.
  const semAbaTodas = Array.isArray(vinculoAtivo?.instituicoes);
  if (semAbaTodas && abaAtiva === TODAS && abas.length > 0) {
    definirAbaAtiva(abas[0].instituicao_id);
  }

  // As abas mudam quando a edicao muda.
  useEffect(() => {
    if (!edicaoAtiva) return;
    let vivo = true;
    resumoInstituicoes(edicaoAtiva)
      .then((resumo) => {
        if (!vivo) return;
        definirAbas(resumo);
        definirAbasDaEdicao(edicaoAtiva);
      })
      .catch((e) => vivo && definirErro(e.message));
    return () => {
      vivo = false;
    };
  }, [edicaoAtiva]);

  // O time tambem muda com a edicao: comissario e vinculo por edicao.
  useEffect(() => {
    if (!edicaoAtiva) return;
    let vivo = true;
    listarComissarios(edicaoAtiva)
      .then((time) => vivo && definirComissarios(time))
      .catch(() => vivo && definirComissarios([]));
    return () => {
      vivo = false;
    };
  }, [edicaoAtiva]);

  const buscar = useCallback(async () => {
    // Sem a aba "Todas", espera as abas chegarem: buscar a edicao inteira
    // agora seria uma busca jogada fora logo em seguida.
    // Se chegaram vazias, nao ha o que buscar: a lista fica vazia.
    if (semAbaTodas && abaAtiva === TODAS) {
      if (abasDaEdicao === edicaoAtiva) {
        definirCriancas({ itens: [], total: 0 });
        definirCarregando(false);
      }
      return;
    }
    try {
      definirCriancas(
        await listarCriancas({
          edicao_id: edicaoAtiva,
          instituicao_id: abaAtiva === TODAS ? "" : abaAtiva,
          comissario_id: filtroComissario === SEM_RESPONSAVEL ? "" : filtroComissario,
          sem_comissario: filtroComissario === SEM_RESPONSAVEL ? true : "",
          sem_padrinho: veCaptacao ? filtroPadrinho : "",
          busca: termo,
          pagina,
          por_pagina: POR_PAGINA,
        }),
      );
    } catch (e) {
      definirErro(e.message);
    } finally {
      definirCarregando(false);
    }
  }, [edicaoAtiva, abaAtiva, filtroComissario, filtroPadrinho, veCaptacao, termo, pagina, semAbaTodas, abasDaEdicao]);

  useEffect(() => {
    // Buscar no servidor e justamente o que este efeito existe para fazer: a
    // lista so chega depois do await, e nao daria para derivar no render.
    // eslint-disable-next-line react/set-state-in-effect
    if (edicaoAtiva) buscar();
  }, [edicaoAtiva, abaAtiva, pagina, buscar]);

  /** A lista inteira do filtro atual, para o papel. A tela mostra uma pagina;
   *  aqui se busca uma atras da outra ate acabar. */
  /* Uma largura para cada <th>, NA MESMA ORDEM e com a mesma condicao: um
     a menos desloca todas as seguintes. Em px so no dado curto, e no minimo
     que o rotulo pede; o nome da crianca vai sem largura (null) e fica com
     toda a sobra. */
  const larguras = [
    ...(podeMarcar && !estreita ? [34] : []),
    ...(intercessaoNoCelular ? [] : [estreita ? 74 : 84]),
    null,
    ...(outrasColunas ? [50, 46, 88, 130] : []),
    ...(colunaCesta && !estreita ? [132, 90] : []),
    ...(colunaFesta && !estreita ? [132] : []),
    ...(veCaptacao ? [estreita ? 62 : 80] : []),
    ...(outrasColunas ? [64] : []),
    // "Aut.": o rotulo curto deixa a coluna do tamanho do marcador.
    ...(outrasColunas ? [56] : []),
    // Ave-marias: as maos postas e um numero de ate tres digitos.
    ...(colunaAveMarias ? [estreita ? 50 : 58] : []),
    // As vivencias: o checkbox e ate duas etiquetas de nome. No celular, so o
    // checkbox e a contagem.
    ...(visaoIntercessao ? VIVENCIAS.map(() => (estreita ? 52 : 150)) : []),
    ...(veKit && !estreita ? [58] : []),
    ...(escreveObservacao && !estreita ? [150] : []),
    ...(mostrarCheckin && !estreita ? [66] : []),
    // Dois botoes de 24px (ficha e apagar); sem o de apagar, um. No celular
    // e um olho so, mas de 40px: alvo de dedo.
    ...(intercessaoNoCelular ? [] : [estreita ? 48 : podeEditar ? 66 : 40]),
  ];

  async function todasAsCriancas() {
    const filtros = {
      edicao_id: edicaoAtiva,
      instituicao_id: abaAtiva === TODAS ? "" : abaAtiva,
      comissario_id: filtroComissario === SEM_RESPONSAVEL ? "" : filtroComissario,
      sem_comissario: filtroComissario === SEM_RESPONSAVEL ? true : "",
      sem_padrinho: veCaptacao ? filtroPadrinho : "",
      busca: termo,
      por_pagina: POR_PAGINA_MAXIMO,
    };
    const tudo = [];
    for (let p = 1; ; p += 1) {
      const resposta = await listarCriancas({ ...filtros, pagina: p });
      tudo.push(...resposta.itens);
      if (resposta.itens.length === 0 || tudo.length >= resposta.total) return tudo;
    }
  }

  async function recarregarAbas() {
    try {
      definirAbas(await resumoInstituicoes(edicaoAtiva));
    } catch {
      // A planilha e o que importa; as abas atualizam na proxima troca.
    }
  }

  /** Salva uma celula e atualiza só aquela linha, sem recarregar a tabela. */
  async function salvarCampo(crianca, campo, valor) {
    const atualizada = await editarCrianca(crianca.id, { [campo]: valor });
    definirCriancas((atual) => ({
      ...atual,
      itens: atual.itens.map((c) => (c.id === crianca.id ? atualizada : c)),
    }));
    if (campo === "dia_evento_id") recarregarAbas();
  }

  async function salvarObservacao(crianca, texto) {
    const atualizada = await salvarObservacaoComissario(crianca.id, texto);
    definirCriancas((atual) => ({
      ...atual,
      itens: atual.itens.map((c) => (c.id === crianca.id ? atualizada : c)),
    }));
  }

  /** Quem alcanca esta instituicao, como opcoes do seletor da coluna. */
  function opcoesComissario(instituicaoId) {
    return [
      // O mesmo texto da celula so-leitura: a coluna diz a mesma coisa para
      // quem edita e para quem so olha.
      { valor: "", rotulo: "sem responsável" },
      ...comissarios
        .filter((c) => c.instituicoes.includes(instituicaoId))
        .map((c) => ({ valor: c.id, rotulo: comoAparece(c) })),
    ];
  }

  /** Passa a festa das criancas marcadas: para alguem, para o responsavel
   *  pela cesta de cada uma, ou de volta para a coordenacao. */
  async function passarFesta(escolha) {
    definirErro("");
    definirAtribuindo(true);
    try {
      const atualizadas = await editarEmLote({
        criancas: marcadas,
        ...(escolha === FESTA_DA_CESTA
          ? { festa_do_responsavel: true }
          : { comissario_festa_id: escolha === SEM_RESPONSAVEL ? null : Number(escolha) }),
      });
      const porId = new Map(atualizadas.map((c) => [c.id, c]));
      definirCriancas((atual) => ({
        ...atual,
        itens: atual.itens.map((c) => porId.get(c.id) ?? c),
      }));
      const nome = comissarios.find((c) => String(c.id) === String(escolha))?.nome;
      notificar(
        escolha === FESTA_DA_CESTA
          ? `Festa de ${marcadas.length} criança(s) com o responsável pela cesta.`
          : nome
            ? `Festa de ${marcadas.length} criança(s) agora com ${nome}.`
            : `Festa de ${marcadas.length} criança(s) de volta para a coordenação.`,
      );
      definirMarcadas([]);
    } catch (e) {
      definirErro(e.message);
    } finally {
      definirAtribuindo(false);
    }
  }

  /** Poe (ou tira) o responsavel das criancas marcadas, de uma vez. */
  async function atribuirMarcadas(comissarioId) {
    definirErro("");
    definirAtribuindo(true);
    try {
      const atualizadas = await editarEmLote({
        criancas: marcadas,
        comissario_id: comissarioId === SEM_RESPONSAVEL ? null : Number(comissarioId),
      });
      const porId = new Map(atualizadas.map((c) => [c.id, c]));
      definirCriancas((atual) => ({
        ...atual,
        itens: atual.itens.map((c) => porId.get(c.id) ?? c),
      }));
      const nome = comissarios.find((c) => String(c.id) === String(comissarioId))?.nome;
      notificar(
        nome
          ? `${marcadas.length} criança(s) agora com ${nome}.`
          : `${marcadas.length} criança(s) sem responsável.`,
      );
      definirMarcadas([]);
      recarregarAbas();
    } catch (e) {
      definirErro(e.message);
    } finally {
      definirAtribuindo(false);
    }
  }

  /** Abre a janela e ja pergunta ao servidor o que vai junto. */
  async function pedirExclusao(crianca) {
    definirErro("");
    definirExclusao({ registro: crianca, dependencias: null, erro: "", apagando: false });
    try {
      const conta = await dependenciasDaCrianca(crianca.id);
      definirExclusao((atual) =>
        atual && atual.registro.id === crianca.id
          ? { ...atual, dependencias: conta }
          : atual,
      );
    } catch (e) {
      definirExclusao((atual) => (atual ? { ...atual, erro: e.message } : atual));
    }
  }

  async function confirmarExclusao() {
    const crianca = exclusao.registro;
    definirExclusao((atual) => ({ ...atual, apagando: true, erro: "" }));
    try {
      await apagarCrianca(crianca.id);
      notificar(`${crianca.nome} removida.`);
      definirExclusao(null);
      buscar();
      recarregarAbas();
    } catch (e) {
      definirExclusao((atual) =>
        atual ? { ...atual, apagando: false, erro: e.message } : atual,
      );
    }
  }

  async function salvarNova(evento) {
    evento.preventDefault();
    definirErro("");
    definirSalvando(true);
    try {
      await criarCrianca({
        edicao_id: Number(edicaoAtiva),
        instituicao_id: Number(campos.instituicao_id),
        codigo: campos.codigo.trim(),
        nome: campos.nome.trim(),
        idade: Number(campos.idade),
        sexo: campos.sexo,
      });
      notificar(`${campos.nome.trim()} cadastrada.`);
      definirCampos(NOVA);
      definirFormAberto(false);
      buscar();
      recarregarAbas();
    } catch (e) {
      definirErro(e.message);
    } finally {
      definirSalvando(false);
    }
  }

  const instituicoesDaCidade = instituicoes.filter((i) => i.cidade_id === edicao?.cidade_id);

  const totalGeral = abas.reduce((soma, a) => soma + a.criancas, 0);
  const totalPaginas = Math.max(1, Math.ceil(criancas.total / POR_PAGINA));

  function alternar(id) {
    definirMarcadas((a) => (a.includes(id) ? a.filter((x) => x !== id) : [...a, id]));
  }

  // Num lote de escolas diferentes so cabe quem atende TODAS elas: o seletor
  // do lote nao pode oferecer um nome que a conferencia do servidor vai negar.
  const escolasMarcadas = [
    ...new Set(
      criancas.itens.filter((c) => marcadas.includes(c.id)).map((c) => c.instituicao_id),
    ),
  ];
  const comissariosDoLote = comissarios.filter((c) =>
    escolasMarcadas.every((i) => c.instituicoes.includes(i)),
  );

  function marcarTodas() {
    definirMarcadas(
      marcadas.length === criancas.itens.length ? [] : criancas.itens.map((c) => c.id),
    );
  }

  if (importando) {
    return (
      <ImportarLista
        edicao={edicao}
        instituicoes={instituicoesDaCidade}
        aoTerminar={(quantas) => {
          definirImportando(false);
          if (quantas) notificar(`${quantas} criança(s) importada(s).`);
          buscar();
          recarregarAbas();
        }}
      />
    );
  }

  return (
    <div>
      <div className="pagina__cabecalho">
        <div className="pagina__texto">
          <div className="pagina__eyebrow">Dados sensíveis</div>
          <h1 className="pagina__titulo">Crianças</h1>
          <Rabisco className="pagina__onda" />
          {/* Prometer edicao a quem so le e mandar a pessoa clicar numa celula
              que nao vai responder. A monitoria so enxerga a lista. */}
          <p className="pagina__lede">
            {estreita
              ? "Uma aba por instituição. Toque em Ver ficha para o resto dos dados da criança."
              : podeEditar
                ? "Uma aba por instituição. Clique na célula para editar — Enter salva, Esc desfaz."
                : "Uma aba por instituição. Clique no olho para ver a ficha completa da criança."}
          </p>
        </div>

        {/* Importar e imprimir sao acoes da pagina, nao da lista: na folga
            lateral do titulo elas nao custam nenhuma linha de altura. Imprimir e
            so o icone, ao lado: a impressora se explica sozinha, e o titulo
            dela diz o resto.

            Importar nao aparece no celular: e escolher um arquivo de planilha
            e conferir o que veio, e isso se faz onde a planilha esta.
            Imprimir aparece para todo mundo que ve a lista. */}
        <div className="pagina__acoes">
          {pode("importar_listas") && !estreita && (
            <Button
              size="sm"
              variant="ghost"
              iconLeft={<Importar t={14} />}
              onClick={() => definirImportando(true)}
              disabled={!edicao}
            >
              Importar lista
            </Button>
          )}
          <Button
            size="sm"
            variant="ghost"
            soIcone
            titulo="Imprimir lista"
            iconLeft={<Imprimir t={15} />}
            onClick={() => definirImprimindo(true)}
            disabled={!edicao}
          />
        </div>
      </div>

      <Mensagem tipo="erro">{erro}</Mensagem>

      {/* Abas: uma por instituição, com o que falta em cada uma. Passam de
          lado por chevron — numa cidade grande são mais de vinte, e elas nunca
          caberiam na largura da tela. */}
      {abas.length > 0 && (
        <FaixaDeAbas reiniciarEm={edicaoAtiva}>
          {!semAbaTodas && (
            <button
              type="button"
              role="tab"
              aria-selected={abaAtiva === TODAS}
              className={`aba ${abaAtiva === TODAS ? "aba--ativa" : ""}`}
              onClick={() => {
                definirAbaAtiva(TODAS);
                definirPagina(1);
                definirMarcadas([]);
              }}
            >
              <span>Todas</span>
              <span className="aba__contagem">{totalGeral} crianças</span>
            </button>
          )}

          {abas.map((a) => (
            <button
              key={a.instituicao_id}
              type="button"
              role="tab"
              aria-selected={String(abaAtiva) === String(a.instituicao_id)}
              className={`aba ${String(abaAtiva) === String(a.instituicao_id) ? "aba--ativa" : ""}`}
              onClick={() => {
                definirAbaAtiva(a.instituicao_id);
                definirPagina(1);
                definirMarcadas([]);
              }}
              title={
                veCaptacao
                  ? `${a.sem_padrinho} sem padrinho · ${a.sem_cartao} sem cartão`
                  : `${a.sem_cartao} sem cartão`
              }
            >
              <span>
                {a.instituicao}
                {/* O pontinho e o dia, na mesma cor da etiqueta logo abaixo:
                    de longe a faixa de abas vira dois grupos, sabado e
                    domingo. Sem dia marcado nao ha pontinho — a ausencia ja
                    diz que falta resolver aquela escola. */}
                {a.dia_evento && (
                  <span className={`aba__ponto dia--${tomDoDia(a.dia_evento_descricao)}`} />
                )}
              </span>
              <span className="aba__contagem">
                {a.criancas}
                {a.dia_evento ? (
                  <EtiquetaDia data={a.dia_evento} descricao={a.dia_evento_descricao} />
                ) : (
                  <>· sem dia</>
                )}
              </span>
            </button>
          ))}
        </FaixaDeAbas>
      )}

      {vendoInstituicao && abaAtiva !== TODAS && (
        <FichaInstituicao
          instituicaoId={abaAtiva}
          edicaoId={edicaoAtiva}
          aoFechar={() => definirVendoInstituicao(false)}
        />
      )}

      {/* Os filtros numa linha so: um campo por nome ou codigo e o
          responsavel. Sem botao de buscar — a lista acompanha o que se
          digita. Na ponta, a ficha da instituicao da aba e o cadastro. */}
      <form className="barra-acoes barra-acoes--filtros" onSubmit={(e) => e.preventDefault()}>
        <Entrada
          value={busca}
          onChange={(e) => definirBusca(e.target.value)}
          placeholder="Buscar por nome ou código"
          aria-label="Buscar por nome ou código"
        />

        {/* O filtro de responsavel, a contagem e o cadastro sao trabalho de
            mesa: no celular a barra nao cabe numa linha, e empilhada empurrava
            a lista para fora da primeira tela. */}
        {!estreita && comissarios.length > 0 && (
          <Selecao
            value={filtroComissario}
            onChange={(e) => {
              definirFiltroComissario(e.target.value);
              definirPagina(1);
              definirMarcadas([]);
            }}
            aria-label="Filtrar por responsável"
          >
            <option value="">Todos os responsáveis</option>
            <option value={SEM_RESPONSAVEL}>Sem responsável</option>
            {comissarios.map((c) => (
              <option key={c.id} value={c.id}>{comoAparece(c)}</option>
            ))}
          </Selecao>
        )}
        {veCaptacao && (
          <Selecao
            value={filtroPadrinho}
            onChange={(e) => {
              definirFiltroPadrinho(e.target.value);
              definirPagina(1);
              definirMarcadas([]);
            }}
            aria-label="Filtrar por apadrinhamento"
          >
            <option value="">Todas as crianças</option>
            <option value="cesta">Faltando padrinho de cesta</option>
            {veFesta && <option value="festa">Faltando padrinho de festa</option>}
          </Selecao>
        )}
        {!estreita && (busca || filtroComissario || filtroPadrinho) && (
          <Button
            size="sm"
            variant="ghost"
            onClick={() => {
              definirBusca("");
              definirFiltroComissario("");
              definirFiltroPadrinho("");
              definirPagina(1);
            }}
          >
            Limpar
          </Button>
        )}
        {!estreita && <span className="campo__dica">{criancas.total} nesta aba</span>}

        {(abaAtiva !== TODAS || (podeEditar && !estreita)) && (
          <div className="barra-acoes__ponta">
            {abaAtiva !== TODAS && edicaoAtiva && (
              <Button size="sm" variant="ghost" onClick={() => definirVendoInstituicao(true)}>
                {estreita ? "Instituição" : "Ver instituição"}
              </Button>
            )}
            {podeEditar && !estreita && (
              <Button
                size="sm"
                onClick={() => {
                  definirCampos({
                    ...NOVA,
                    instituicao_id:
                      abaAtiva !== TODAS ? abaAtiva : (instituicoesDaCidade[0]?.id ?? ""),
                  });
                  definirFormAberto(true);
                }}
                disabled={instituicoesDaCidade.length === 0}
              >
                Nova criança
              </Button>
            )}
          </div>
        )}
      </form>

      {formAberto && (
        <Modal titulo="Nova criança" aoFechar={() => !salvando && definirFormAberto(false)}>
          <form onSubmit={salvarNova}>
            <div className="linha-campos">
              <Selecao
                rotulo="Instituição"
                value={campos.instituicao_id}
                onChange={(e) => definirCampos({ ...campos, instituicao_id: e.target.value })}
                required
              >
                {instituicoesDaCidade.map((i) => (
                  <option key={i.id} value={i.id}>{i.nome}</option>
                ))}
              </Selecao>
              <Entrada rotulo="Código" value={campos.codigo}
                onChange={(e) => definirCampos({ ...campos, codigo: e.target.value })} required />
              <Entrada rotulo="Nome" value={campos.nome}
                onChange={(e) => definirCampos({ ...campos, nome: e.target.value })} required />
              <Entrada rotulo="Idade" tipo="number" min="0" max="21" value={campos.idade}
                onChange={(e) => definirCampos({ ...campos, idade: e.target.value })} required />
              <Selecao rotulo="Sexo" value={campos.sexo}
                onChange={(e) => definirCampos({ ...campos, sexo: e.target.value })}>
                <option value="F">Feminino</option>
                <option value="M">Masculino</option>
              </Selecao>
            </div>
            <div className="barra-acoes barra-acoes--fim">
              <Button variant="secondary" type="submit" carregando={salvando}>Salvar</Button>
              <Button variant="ghost" onClick={() => definirFormAberto(false)} disabled={salvando}>
                Cancelar
              </Button>
            </div>
          </form>
        </Modal>
      )}

      {imprimindo && (
        <ImprimirLista
          titulo="Crianças"
          subtitulo={edicao ? edicao.nome : undefined}
          aoFechar={() => definirImprimindo(false)}
          buscarTudo={todasAsCriancas}
          /* As mesmas colunas da planilha, e so as que esta pessoa recebe: o
             papel nao pode mostrar o que a tela esconde dela. */
          colunas={[
            { id: "codigo", rotulo: "Código", valor: (c) => c.codigo },
            {
              id: "nome",
              rotulo: "Nome",
              valor: (c) => c.nome,
              riscar: (c) => Boolean(c.desistiu_em),
            },
            { id: "idade", rotulo: "Idade", valor: (c) => c.idade },
            { id: "sexo", rotulo: "Sexo", valor: (c) => c.sexo },
            {
              id: "dia",
              rotulo: "Dia",
              valor: (c) => (c.dia_evento ? rotuloDia(c.dia_evento, c.dia_evento_descricao) : "sem dia"),
            },
            { id: "instituicao", rotulo: "Instituição", valor: (c) => c.instituicao },
            ...(colunaCesta
              ? [
                  {
                    id: "comissario",
                    rotulo: "Comissário",
                    valor: (c) => c.comissario ?? "sem responsável",
                  },
                  { id: "grupo", rotulo: "Grupo", valor: (c) => c.comissario_grupo ?? "—" },
                ]
              : []),
            ...(veCaptacao
              ? [
                  {
                    id: "cesta",
                    rotulo: "Padrinho cesta",
                    valor: (c) => padrinhoNoPapel(c.tem_padrinho_cesta, c.promessa_cesta),
                  },
                  {
                    id: "festa",
                    rotulo: "Padrinho festa",
                    valor: (c) => padrinhoNoPapel(c.tem_padrinho_festa, c.promessa_festa),
                  },
                ]
              : []),
            { id: "cartoes", rotulo: "Cartões", valor: (c) => `${c.cartoes}/2` },
            { id: "autorizacao", rotulo: "Autorização", valor: (c) => (c.autorizacao ? "Sim" : "Não") },
            { id: "ave_marias", rotulo: "Ave-marias", valor: (c) => String(c.ave_marias ?? 0) },
            ...(veKit
              ? [{ id: "kit", rotulo: "Kit", valor: (c) => c.kit_status ?? "—" }]
              : []),
            { id: "checkin", rotulo: "Check-in", valor: (c) => (c.checkin_em ? "Sim" : "Não") },
            {
              id: "situacao",
              rotulo: "Status",
              // Em maiuscula so a desistente, como na lista de kits: e ela que
              // precisa saltar aos olhos no papel.
              valor: (c) => (c.desistiu_em ? "DESISTENTE" : "Confirmada"),
            },
          ]}
          /* A sugestao e a lista de chamada: uma folha por instituicao, em pe,
             por codigo, com o que identifica a crianca. Instituicao fica de
             fora porque ja e o titulo da folha. */
          sugestao={{
            colunas: ["codigo", "nome", "idade", "sexo", "dia", "situacao"],
            orientacao: "retrato",
            agruparPor: "instituicao",
            ordenarPor: "codigo",
            caixinha: false,
          }}
          agrupamentos={[
            { id: "instituicao", rotulo: "Instituição", de: (c) => c.instituicao },
            {
              id: "dia",
              rotulo: "Dia",
              de: (c) => (c.dia_evento ? rotuloDia(c.dia_evento, c.dia_evento_descricao) : null),
            },
            ...(colunaCesta
              ? [{ id: "comissario", rotulo: "Comissário", de: (c) => c.comissario ?? "Sem responsável" }]
              : []),
          ]}
          ordenacoes={[
            { id: "codigo", rotulo: "Código", de: (c) => c.codigo },
            { id: "nome", rotulo: "Nome", de: (c) => c.nome },
            { id: "idade", rotulo: "Idade", de: (c) => String(c.idade).padStart(3, "0") },
            { id: "sexo", rotulo: "Sexo", de: (c) => `${c.sexo} ${c.nome}` },
          ]}
        />
      )}

      {fichaAberta && (
        <FichaCrianca
          criancaId={fichaAberta}
          aoFechar={() => definirFichaAberta(null)}
          podeEditar={podeEditar}
          /* Troca so a linha mexida: recarregar a tabela inteira perderia a
             posicao de quem estava no meio da planilha. */
          aoMudar={(atualizada) =>
            definirCriancas((atual) => ({
              ...atual,
              itens: atual.itens.map((c) => (c.id === atualizada.id ? atualizada : c)),
            }))
          }
        />
      )}

      {exclusao && (
        <ConfirmarExclusao
          rotulo="Criança"
          nome={exclusao.registro.nome}
          dependencias={exclusao.dependencias}
          nota={NOTA_CRIANCA}
          erro={exclusao.erro}
          apagando={exclusao.apagando}
          aoConfirmar={confirmarExclusao}
          aoFechar={() => definirExclusao(null)}
        />
      )}

      {carregando ? (
        <Carregando tela>Carregando crianças...</Carregando>
      ) : criancas.itens.length === 0 ? (
        <EmptyState
          titulo="Nenhuma criança aqui"
          corpo={
            termo
              ? "Nenhum resultado para esta busca."
              : "Importe a lista que a instituição enviou."
          }
        />
      ) : (
        <>
          <div className="tabela-rolagem">
            <table
              className={`planilha planilha--criancas ${
                estreita ? "planilha--compacta" : ""
              }`}
              // Sem piso de largura a coluna do nome — a unica sem largura
              // fixa — ficava com zero quando as outras somavam mais que a
              // tela, e o nome vazava por cima da idade. Com o piso, a lista
              // rola para o lado, como a dica acima promete.
              //
              // No celular, nunca: rolar de lado com o dedo e a pior coisa da
              // lista. A tabela fica na largura da tela e o nome, que e a
              // coluna sem largura fixa, e cortado com reticencias.
              style={
                estreita
                  ? undefined
                  : { minWidth: larguras.reduce((s, w) => s + (w ?? LARGURA_MINIMA_DO_NOME), 0) }
              }
            >
              {/* So faz sentido onde a lista de fato rola. Na versao estreita
                  as colunas cabem todas na tela, e prometer arraste ali seria
                  mandar a pessoa procurar o que nao existe. */}
              {!estreita && (
                <caption className="tabela-dica">
                  Arraste a lista para o lado para ver todas as colunas.
                </caption>
              )}
              {/* As larguras ficam aqui, e nao no conteudo: trocar de aba nao
                  move nenhuma coluna de lugar. */}
              {/* Um <col> para cada <th>, NA MESMA ORDEM e com a mesma
                  condicao. Um a menos desloca todas as larguras seguintes:
                  faltava o da Autorizacao, e o Kit herdava os 200px da
                  Observacao enquanto o nome ficava espremido em 40.

                  Larguras em px so no dado curto, e no minimo que o rotulo
                  pede. A instituicao tem largura fixa e pequena (o nome dela
                  se le na aba, e a celula corta com reticencias); o nome da
                  crianca vai sem largura e fica com toda a sobra. */}
              <colgroup>
                {larguras.map((w, i) => (
                  <col key={i} style={w ? { width: w } : undefined} />
                ))}
              </colgroup>
              <thead>
                <tr>
                  {podeMarcar && !estreita && (
                    <th className="planilha__marcar">
                      <input
                        type="checkbox"
                        checked={marcadas.length === criancas.itens.length}
                        onChange={marcarTodas}
                        aria-label="Marcar todas"
                      />
                    </th>
                  )}
                  {!intercessaoNoCelular && <th>Código</th>}
                  <th>Nome</th>
                  {outrasColunas && (
                    <>
                      <th>Idade</th>
                      <th>Sexo</th>
                      <th>Dia</th>
                      <th>Instituição</th>
                    </>
                  )}
                  {colunaCesta && !estreita && (
                    <>
                      <th title="Comissário responsável pela cesta desta criança. A instituição é atendida pelo time todo; aqui fica quem responde por ela.">
                        Comissário C.
                      </th>
                      <th title="O grupo do comissário responsável na comunidade. Vem do cadastro dele nesta edição e não se edita aqui.">
                        Grupo
                      </th>
                    </>
                  )}
                  {colunaFesta && !estreita && (
                    <th title="Quem apadrinha a festa desta criança. Até a coordenação passar adiante, a festa fica com ela.">
                      Comissário F.
                    </th>
                  )}
                  {veCaptacao && <th title="Padrinho de cesta e de festa">Padrinhos</th>}
                  {outrasColunas && <th title="Cartões digitalizados, de 2">Cartões</th>}
                  {outrasColunas && (
                    <th title="Autorização do responsável já digitalizada">Aut.</th>
                  )}
                  {colunaAveMarias && (
                    <th title="Ave-marias já rezadas por esta criança, pelos convites de oração">
                      <span className="contagem-oracao" aria-label="Ave-marias">
                        <Oracao t={14} />
                      </span>
                    </th>
                  )}
                  {visaoIntercessao &&
                    VIVENCIAS.map((v) => (
                      <th key={v.tipo} title={`${v.rotulo}: marque as crianças por quem você ofereceu`}>
                        {estreita ? v.curto : v.rotulo}
                      </th>
                    ))}
                  {veKit && !estreita && <th>Kit</th>}
                  {escreveObservacao && !estreita && (
                    <th title="O recado do comissário sobre a criança. Só quem capta vê e escreve.">
                      Observação
                    </th>
                  )}
                  {mostrarCheckin && !estreita && <th>Check-in</th>}
                  {!intercessaoNoCelular && <th className="planilha__acoes" />}
                </tr>
              </thead>
              <tbody>
                {criancas.itens.map((c) => (
                  <tr
                    key={c.id}
                    className={[
                      marcadas.includes(c.id) ? "planilha__linha--marcada" : "",
                      c.desistiu_em ? "planilha__linha--desistiu" : "",
                    ].filter(Boolean).join(" ")}
                    title={c.desistiu_em ? `${c.nome} desistiu de ir ao evento` : undefined}
                    /* No celular a linha inteira abre a ficha: o olho e um
                       alvo de 40px numa faixa de 48 por toda a largura da
                       tela, e mirar nele nao deveria ser exigencia de nada.
                       So no celular — no desktop o clique na celula e o que
                       abre a edicao dela, e os dois nao cabem no mesmo lugar.

                       O olho fica: ele e quem anuncia a acao para quem navega
                       por teclado ou leitor de tela, e quem diz de que crianca
                       e a ficha. A linha e atalho de dedo, e por isso nao ganha
                       `role` nem foco proprio — seria um segundo botao dizendo
                       a mesma coisa no caminho de quem usa Tab. */
                    onClick={estreita ? () => definirFichaAberta(c.id) : undefined}
                  >
                    {podeMarcar && !estreita && (
                      <td className="planilha__marcar">
                        <input
                          type="checkbox"
                          checked={marcadas.includes(c.id)}
                          onChange={() => alternar(c.id)}
                          aria-label={`Marcar ${c.nome}`}
                        />
                      </td>
                    )}
                    {/* No celular as duas viram texto, mesmo para quem pode
                        editar: a celula que vira campo ao toque abriria o
                        teclado em quem so queria rolar a lista, e um codigo
                        trocado sem querer nao avisa que foi trocado. Edicao e
                        no computador. */}
                    {!intercessaoNoCelular && (
                      <td>
                        {podeEditar && !estreita ? (
                          <CelulaEditavel
                            valor={c.codigo}
                            aoSalvar={(v) => salvarCampo(c, "codigo", v)}
                          />
                        ) : (
                          <span className="celula celula--fixa">{c.codigo}</span>
                        )}
                      </td>
                    )}
                    <td>
                      {/* O coracaozinho no canto de cima, a esquerda do nome,
                          sem empurrar o texto: a autorizacao avisa
                          necessidade especial, alergia ou observacao. O que
                          e, na dica do mouse; o detalhe inteiro, na ficha. */}
                      <span className="celula-com-aviso">
                        {c.cuidados && (
                          <span
                            className="aviso-cuidados"
                            title={c.cuidados}
                            role="img"
                            aria-label={`Cuidados especiais: ${c.cuidados}`}
                          >
                            <Cuidado t={11} />
                          </span>
                        )}
                        {podeEditar && !estreita ? (
                          <CelulaEditavel
                            valor={c.nome}
                            aoSalvar={(v) => salvarCampo(c, "nome", v)}
                          />
                        ) : (
                          <span className="celula celula--fixa" title={c.nome}>
                            {c.nome}
                          </span>
                        )}
                      </span>
                    </td>
                    {outrasColunas && (
                      <>
                        <td>
                        {podeEditar ? (
                          <CelulaEditavel
                            valor={c.idade}
                            tipo="number"
                            aoSalvar={(v) => salvarCampo(c, "idade", Number(v))}
                          />
                        ) : (
                          <span className="celula">{c.idade}</span>
                        )}
                      </td>
                      <td>
                        {podeEditar ? (
                          <CelulaEditavel
                            valor={c.sexo}
                            opcoes={SEXOS}
                            aoSalvar={(v) => salvarCampo(c, "sexo", v)}
                          />
                        ) : (
                          <span className="celula">{c.sexo}</span>
                        )}
                      </td>
                      <td>
                        {/* Somente leitura: o dia e da instituicao, e se muda na
                            aba dela. Editar por crianca deixaria duas da mesma
                            escola em dias diferentes. */}
                        <span
                          className={`celula ${c.dia_evento ? "" : "celula--vazia"}`}
                          style={{ cursor: "default" }}
                          title="O dia vem da instituição"
                        >
                          {c.dia_evento ? (
                            <EtiquetaDia data={c.dia_evento} descricao={c.dia_evento_descricao} />
                          ) : (
                            "sem dia"
                          )}
                        </span>
                      </td>
                      <td>
                        <span className="celula" title={c.instituicao}>
                          {c.instituicao}
                        </span>
                      </td>
                      </>
                    )}
                    {colunaCesta && !estreita && (
                      <>
                      <td>
                        {/* Responsavel por ESTA crianca. Nao muda quem alcanca o
                            que: o time inteiro da instituicao continua vendo e
                            trabalhando a lista toda dela. */}
                        {podeAtribuir ? (
                          <CelulaEditavel
                            valor={c.comissario_id}
                            opcoes={opcoesComissario(c.instituicao_id)}
                            aoSalvar={(v) =>
                              salvarCampo(c, "comissario_id", v === "" ? null : Number(v))
                            }
                          />
                        ) : (
                          <span
                            className={`celula ${c.comissario ? "" : "celula--vazia"}`}
                            style={{ cursor: "default" }}
                            title={c.comissario ?? "Nenhum comissário responsável"}
                          >
                            {c.comissario ?? "sem responsável"}
                          </span>
                        )}
                      </td>
                      <td>
                        {/* So leitura: o grupo e do cadastro do comissario, na
                            tela de usuarios. Editar aqui mudaria o grupo dele
                            para TODAS as criancas de uma vez, o que ninguem
                            esperaria de um clique na linha de uma. */}
                        <span
                          className={`celula ${c.comissario_grupo ? "" : "celula--vazia"}`}
                          style={{ cursor: "default" }}
                          title={
                            c.comissario
                              ? (c.comissario_grupo ?? `${c.comissario} ainda não tem grupo nomeado`)
                              : "Nenhum comissário responsável"
                          }
                        >
                          {c.comissario_grupo ?? (c.comissario ? "sem grupo" : "—")}
                        </span>
                      </td>
                      </>
                    )}
                    {colunaFesta && !estreita && (
                      <td>
                        {/* So leitura: a festa se distribui pelo lote, marcando
                            as criancas. */}
                        <span
                          className={`celula ${c.comissario_festa ? "" : "celula--vazia"}`}
                          style={{ cursor: "default" }}
                          title={c.comissario_festa ?? "A festa desta criança está com a coordenação"}
                        >
                          {c.comissario_festa ? nomeCurto(c.comissario_festa) : "coordenação"}
                        </span>
                      </td>
                    )}
                    {veCaptacao && (
                      <td>
                        {/* O cursor de "aqui nao se clica" so vale onde a celula
                            e mesmo o alvo. No celular o alvo e a linha, e ela
                            toda mostra a mao. */}
                        <span
                          className="celula"
                          style={estreita ? undefined : { cursor: "default" }}
                        >
                          <Marcador
                            letra="C"
                            tipo="cesta"
                            feito={c.tem_padrinho_cesta}
                            prometido={c.promessa_cesta}
                          />
                          <Marcador
                            letra="F"
                            tipo="festa"
                            feito={c.tem_padrinho_festa}
                            prometido={c.promessa_festa}
                            fechado={!c.festa_liberada}
                          />
                        </span>
                      </td>
                    )}
                    {outrasColunas && (
                      <td>
                        <span className="celula" style={{ cursor: "default" }}>
                          <span
                            className={`marcador ${
                              c.cartoes >= 2 ? "marcador--feito" : c.cartoes > 0 ? "marcador--parcial" : ""
                            }`}
                          >
                            {c.cartoes}/2
                          </span>
                        </span>
                      </td>
                    )}
                    {outrasColunas && (
                      <td>
                        <span className="celula" style={{ cursor: "default" }}>
                          <span className={`marcador ${c.autorizacao ? "marcador--feito" : ""}`}>
                            {c.autorizacao ? "sim" : "não"}
                          </span>
                        </span>
                      </td>
                    )}
                    {colunaAveMarias && (
                      <td>
                        <span
                          className="celula"
                          style={{ cursor: "default" }}
                          title={
                            c.ave_marias === 1
                              ? "1 ave-maria já foi rezada por esta criança"
                              : `${c.ave_marias ?? 0} ave-marias já foram rezadas por esta criança`
                          }
                        >
                          <span
                            className={`contagem-oracao ${c.ave_marias ? "" : "contagem-oracao--zero"}`}
                          >
                            <Oracao t={13} />
                            {c.ave_marias ?? 0}
                          </span>
                        </span>
                      </td>
                    )}
                    {visaoIntercessao &&
                      VIVENCIAS.map((v) => (
                        <td key={v.tipo}>
                          <CelulaIntercessao
                            crianca={c}
                            vivencia={v}
                            usuarioId={usuario?.id}
                            aoErro={definirErro}
                            aoMudar={(intercessoes) =>
                              definirCriancas((atual) => ({
                                ...atual,
                                itens: atual.itens.map((x) =>
                                  x.id === c.id ? { ...x, intercessoes } : x,
                                ),
                              }))
                            }
                          />
                        </td>
                      ))}
                    {veKit && !estreita && (
                      <td>
                        <span className="celula" style={{ cursor: "default" }}>
                          <span
                            className={`marcador ${
                              c.kit_status === "montado" ? "marcador--feito" : ""
                            }`}
                          >
                            {/* Nulo nao deveria chegar aqui — a coluna so
                                existe para quem recebe o campo —, mas um
                                `.slice` em nulo derruba a planilha inteira. */}
                            {(c.kit_status ?? "").slice(0, 4)}
                          </span>
                        </span>
                      </td>
                    )}
                    {escreveObservacao && !estreita && (
                      <td>
                        <CelulaEditavel
                          valor={c.observacao_comissario ?? ""}
                          aoSalvar={(v) => salvarObservacao(c, v)}
                        />
                      </td>
                    )}
                    {mostrarCheckin && !estreita && (
                      <td>
                        <span className="celula" style={{ cursor: "default" }}>
                          <span
                            className={`marcador ${
                              c.checkin_em ? "marcador--feito" : c.falta_em ? "marcador--faltou" : ""
                            }`}
                          >
                            {c.checkin_em ? "sim" : c.falta_em ? "faltou" : "não"}
                          </span>
                        </span>
                      </td>
                    )}
                    {/* Duas acoes por linha, e as duas a um clique: com so
                        isso, o menu de tres pontinhos cobrava um clique a mais
                        para chegar na ficha — a acao mais comum da planilha. O
                        X continua abrindo a janela de confirmacao.

                        No celular fica so o olho, e maior: o apagar e acao de
                        planilha, e a planilha inteira mora na tela grande —
                        alem de ser o vizinho mais perigoso que um dedo podia
                        ter ao lado da acao que se repete em toda linha. */}
                    {!intercessaoNoCelular && (
                    <td className="planilha__acoes">
                      <span className="acoes-icone">
                        <BotaoIcone
                          titulo={`Ver ficha de ${c.nome}`}
                          tamanho="sm"
                          onClick={() => definirFichaAberta(c.id)}
                        >
                          <Olho t={estreita ? 20 : undefined} />
                        </BotaoIcone>
                        {podeEditar && !estreita && (
                          <BotaoIcone
                            perigo
                            titulo={`Apagar ${c.nome}`}
                            tamanho="sm"
                            onClick={() => pedirExclusao(c)}
                          >
                            <Xis />
                          </BotaoIcone>
                        )}
                      </span>
                    </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {totalPaginas > 1 && (
            <div className="barra-acoes" style={{ marginTop: "var(--space-5)" }}>
              <Button size="sm" variant="ghost" onClick={() => definirPagina((p) => p - 1)} disabled={pagina <= 1}>
                Anterior
              </Button>
              <span className="campo__dica" style={{ marginTop: 0 }}>
                Página {pagina} de {totalPaginas}
              </span>
              <Button size="sm" variant="ghost" onClick={() => definirPagina((p) => p + 1)} disabled={pagina >= totalPaginas}>
                Próxima
              </Button>
            </div>
          )}

          {podeMarcar && !estreita && marcadas.length > 0 && (
            <div className="lote">
              <span className="lote__texto">{marcadas.length} marcada(s)</span>
              <Selecao
                value=""
                disabled={atribuindo}
                onChange={(e) => atribuirMarcadas(e.target.value)}
                aria-label="Atribuir as marcadas a um responsável"
              >
                <option value="" disabled>
                  {atribuindo ? "Atribuindo..." : "Atribuir a..."}
                </option>
                {comissariosDoLote.length === 0 && (
                  <option value="" disabled>
                    (ninguém da equipe atende todas as escolas marcadas)
                  </option>
                )}
                {comissariosDoLote.map((c) => (
                  <option key={c.id} value={c.id}>{comoAparece(c)}</option>
                ))}
                <option value={SEM_RESPONSAVEL}>Sem responsável</option>
              </Selecao>
              {/* A festa vai para quem atende a instituicao, como a cesta: para
                  dar a festa de outra escola a um comissario, marque a escola
                  no cadastro dele, na tela de usuarios. */}
              {veFesta && (
                <Selecao
                  value=""
                  disabled={atribuindo}
                  onChange={(e) => passarFesta(e.target.value)}
                  aria-label="Passar a festa das marcadas"
                >
                  <option value="" disabled>
                    {atribuindo ? "Passando..." : "Festa para..."}
                  </option>
                  <option value={FESTA_DA_CESTA}>Responsável pela cesta</option>
                  {comissariosDoLote.length === 0 && (
                    <option value="" disabled>
                      (ninguém da equipe atende todas as escolas marcadas)
                    </option>
                  )}
                  {comissariosDoLote.map((c) => (
                    <option key={c.id} value={c.id}>{comoAparece(c)}</option>
                  ))}
                  <option value={SEM_RESPONSAVEL}>Coordenação</option>
                </Selecao>
              )}
              <Button size="sm" variant="ghost" onClick={() => definirMarcadas([])}>
                Desmarcar
              </Button>
            </div>
          )}
        </>
      )}
    </div>
  );
}
