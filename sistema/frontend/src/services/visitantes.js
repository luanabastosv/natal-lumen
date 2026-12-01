import { api } from "./api.js";

/* ---------- As paginas dos QR Codes (sem sessao) ---------- */

/** Confere o QR Code. 404 quando o codigo nao existe. */
export const conferirQrCode = (codigo) =>
  api.get(`/visitantes/publico/${encodeURIComponent(codigo)}`);

/** O check-in pelo QR da entrada. Devolve `{ nome, voluntario, edicao, checkin_em }`. */
export const fazerCheckin = (codigo, dados) =>
  api.post(`/visitantes/publico/${encodeURIComponent(codigo)}`, dados);

/** A pagina do QR das fotos: `{ edicao, link_fotos, faltam, whatsapp_ajuda }`. */
export const paginaFotos = (codigo) =>
  api.get(`/visitantes/publico/${encodeURIComponent(codigo)}/fotos`);

/* ---------- O painel (so a coordenacao geral) ---------- */

/** Os QR Codes da edicao, o link das fotos e o credenciamento. */
export const listarVisitantes = (edicaoId) => api.get(`/visitantes?edicao_id=${edicaoId}`);

export const salvarLinkFotos = (edicaoId, link) =>
  api.put(`/visitantes/link?edicao_id=${edicaoId}`, { link_fotos: link || null });

export const baixarPlanilhaVisitantes = (edicaoId) =>
  api.baixar(`/visitantes/planilha?edicao_id=${edicaoId}`);

/** `qual`: "credenciamento" (o da entrada) ou "fotos". */
export const baixarQrCode = (edicaoId, qual, formato) =>
  api.baixar(`/visitantes/qrcode?edicao_id=${edicaoId}&qual=${qual}&formato=${formato}`);

/** O endereco da imagem do QR, para o <img> da tela. */
export const imagemQrCode = (edicaoId, qual) =>
  `/acesso/api/visitantes/qrcode?edicao_id=${edicaoId}&qual=${qual}&formato=png`;
