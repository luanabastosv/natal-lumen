import { api } from "./api.js";

const API_URL = import.meta.env.VITE_API_URL ?? "/acesso/api";

function comFiltros(caminho, filtros = {}) {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(filtros)) {
    if (v !== "" && v !== null && v !== undefined) p.set(k, v);
  }
  return api.get(`${caminho}?${p}`);
}

export const listarKits = (filtros) => comFiltros("/kits", filtros);

/** As abas da tela de kits: uma por instituicao, com o que falta montar nela. */
export const instituicoesDosKits = (edicaoId) =>
  comFiltros("/kits/instituicoes", { edicao_id: edicaoId });
/** Quantas criancas de cada idade e sexo em cada instituicao, sem as desistentes. */
export const perfilDosKits = (edicaoId) =>
  comFiltros("/kits/perfil", { edicao_id: edicaoId });
/** Marca o kit (ja montado) como conferido por quem esta usando o sistema. */
export const conferirKit = (criancaId) => api.post(`/kits/${criancaId}/conferir`);
/** Confere varios de uma vez; o que nao estiver montado e pulado. */
export const conferirKits = (criancas) => api.post("/kits/conferir", { criancas });
/** Quem montou e quem conferiu os kits de uma instituicao (a janela). */
export const montagemDaInstituicao = (edicaoId, instituicaoId) =>
  comFiltros("/kits/montagem", { edicao_id: edicaoId, instituicao_id: instituicaoId });

/** Grava os dois nomes para TODOS os kits da instituicao (sem as desistentes):
 *  preencher marca montado/conferido, apagar desfaz. */
export const salvarMontagemDaInstituicao = (dados) => api.put("/kits/montagem", dados);

export const mudarKits = (criancas, status, observacoes = null) =>
  api.post("/kits", { criancas, status, observacoes });

export const fazerCheckin = (codigo, edicaoId) =>
  api.post("/checkin", { codigo, edicao_id: edicaoId });

/** Marca que a crianca faltou ao evento, com o motivo (obrigatorio).
 *  Devolve a linha da lista. */
export const marcarFalta = (criancaId, edicaoId, motivo) =>
  api.post("/checkin/falta", { crianca_id: criancaId, edicao_id: edicaoId, motivo });

/** Tira o check-in (ou a falta) de uma crianca — o toque errado. */
export const desfazerCheckin = (criancaId, edicaoId) =>
  api.post("/checkin/desfazer", { crianca_id: criancaId, edicao_id: edicaoId });

/** Se hoje e dia do evento da edicao — o check-in so abre nesses dias. */
export const checkinAberto = (edicaoId) =>
  comFiltros("/checkin/aberto", { edicao_id: edicaoId });

/** As criancas que o usuario pode receber, para o monitor confirmar uma a uma. */
export const listaDoCheckin = (edicaoId) =>
  comFiltros("/checkin/lista", { edicao_id: edicaoId });

export const urlDoQrCode = (criancaId) => `${API_URL}/checkin/qrcode/${criancaId}`;

/** Se o checkout (a volta para casa) ja abriu: dia do evento, a partir da hora. */
export const checkoutAberto = (edicaoId) =>
  comFiltros("/checkout/aberto", { edicao_id: edicaoId });

/** As criancas que fizeram check-in, para conferir a saida. */
export const listaDoCheckout = (edicaoId) =>
  comFiltros("/checkout/lista", { edicao_id: edicaoId });

/** Marca que a crianca foi para casa. Devolve a linha da lista. */
export const fazerCheckout = (criancaId, edicaoId) =>
  api.post("/checkout", { crianca_id: criancaId, edicao_id: edicaoId });

/** Tira a saida marcada por engano. */
export const desfazerCheckout = (criancaId, edicaoId) =>
  api.post("/checkout/desfazer", { crianca_id: criancaId, edicao_id: edicaoId });

/** Os numeros do dia do evento para o painel: check-in, faltas e saidas. */
export const resumoDoDia = (edicaoId) =>
  comFiltros("/checkin/resumo", { edicao_id: edicaoId });

/** Quantas foram e quantas faltaram em cada dia que ja passou. */
export const diasEncerrados = (edicaoId) =>
  comFiltros("/checkin/dias", { edicao_id: edicaoId });
