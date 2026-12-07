import { api } from "./api.js";

/** Se a janela do feedback aparece: `{ pedir, respondido }`. */
export const meuFeedback = (edicaoId) => api.get(`/feedback/${edicaoId}/meu`);

/** `{ nota_evento, nota_sistema, gostou, melhorar, proxima_edicao }` */
export const responderFeedback = (edicaoId, dados) => api.post(`/feedback/${edicaoId}`, dados);

/** As respostas da edicao: so a coordenacao geral e a administracao. */
export const listarFeedbacks = (edicaoId) => api.get(`/feedback/${edicaoId}`);

/** `{ nao_lidos }`: o numero ao lado de "Feedback da equipe" no menu. */
export const feedbacksNaoLidos = (edicaoId) => api.get(`/feedback/${edicaoId}/nao-lidos`);

/** Marca como lidas as respostas abertas; devolve `{ nao_lidos }`. */
export const marcarFeedbacksLidos = (edicaoId, ids) =>
  api.post(`/feedback/${edicaoId}/lidos`, { ids });

/** Avisa o menu que o numero mudou, sem esperar a proxima conferida. */
export const EVENTO_FEEDBACK_LIDO = "natal-lumen:feedback-lido";
