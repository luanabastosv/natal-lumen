import { api } from "./api.js";

/** Todos os padrinhos da edicao, com as criancas e a retirada do cartao. */
export const padrinhosSerFeliz = (edicaoId) =>
  api.get(`/ser-feliz/padrinhos?edicao_id=${encodeURIComponent(edicaoId)}`);

/** O padrinho retirou o cartao em maos. */
export const marcarRetirada = (padrinhoId, edicaoId) =>
  api.post(`/ser-feliz/padrinhos/${padrinhoId}/retirou`, { edicao_id: edicaoId });

export const desfazerRetirada = (padrinhoId, edicaoId) =>
  api.post(`/ser-feliz/padrinhos/${padrinhoId}/desfazer`, { edicao_id: edicaoId });

/** O numero do painel: quantos padrinhos ja retiraram o cartao, de quantos. */
export const resumoSerFeliz = (edicaoId) =>
  api.get(`/ser-feliz/resumo?edicao_id=${encodeURIComponent(edicaoId)}`);
