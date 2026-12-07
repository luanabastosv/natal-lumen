import { api } from "./api.js";

/** Se a janela do feedback aparece: `{ pedir, respondido }`. */
export const meuFeedback = (edicaoId) => api.get(`/feedback/${edicaoId}/meu`);

/** `{ nota_evento, nota_sistema, gostou, melhorar, proxima_edicao }` */
export const responderFeedback = (edicaoId, dados) => api.post(`/feedback/${edicaoId}`, dados);

/** As respostas da edicao: so a coordenacao geral e a administracao. */
export const listarFeedbacks = (edicaoId) => api.get(`/feedback/${edicaoId}`);
