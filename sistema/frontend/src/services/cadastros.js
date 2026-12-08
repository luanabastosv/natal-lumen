import { api } from "./api.js";

// Cidades
export const listarCidades = () => api.get("/cidades");
export const criarCidade = (dados) => api.post("/cidades", dados);
export const editarCidade = (id, dados) => api.patch(`/cidades/${id}`, dados);

/* Apagar cidade, edicao ou instituicao leva junto tudo que pendura nelas.
   Por isso vem sempre em dois passos: perguntar o tamanho do estrago, mostrar
   no modal, e so entao apagar. O `confirmar=true` e o que a API exige para
   executar — sem ele, ela recusa e devolve a conta. */
export const dependenciasDaCidade = (id) => api.get(`/cidades/${id}/dependencias`);
/** Apaga a cidade com as edicoes dela. Pede a senha de quem apaga, de novo. */
export const apagarCidade = (id, senha) => api.delete(`/cidades/${id}?confirmar=true`, { senha });

// Edicoes
export const listarEdicoes = () => api.get("/edicoes");
export const criarEdicao = (dados) => api.post("/edicoes", dados);
export const editarEdicao = (id, dados) => api.patch(`/edicoes/${id}`, dados);
/** A coordenacao geral comeca (ou suspende) o apadrinhamento da festa. */
export const liberarCampanhaFesta = (id, liberada) =>
  api.put(`/edicoes/${id}/campanha-festa`, { liberada });
/** O evento acabou: a equipe fica so com o painel. So a administracao geral. */
export const previaDaFinalizacao = (id) => api.get(`/edicoes/${id}/finalizacao`);
export const finalizarEdicao = (id, finalizada) =>
  api.put(`/edicoes/${id}/finalizacao`, { finalizada });
/** Divide de novo o que falta entre o apadrinhamento online. */
export const redistribuirOnline = (id) => api.post(`/edicoes/${id}/apadrinhamento-online`);
export const dependenciasDaEdicao = (id) => api.get(`/edicoes/${id}/dependencias`);
/** Apaga a edicao com tudo dentro. Pede a senha de quem apaga, de novo. */
export const apagarEdicao = (id, senha) => api.delete(`/edicoes/${id}?confirmar=true`, { senha });

// Dias do evento
export const listarDias = (edicaoId) => api.get(`/edicoes/${edicaoId}/dias`);
export const criarDia = (edicaoId, dados) => api.post(`/edicoes/${edicaoId}/dias`, dados);
export const apagarDia = (edicaoId, diaId) =>
  api.delete(`/edicoes/${edicaoId}/dias/${diaId}`);

/** Os monitores atribuidos a instituicao nesta edicao: as opcoes do monitor
 * responsavel. */
export const listarMonitoresDaInstituicao = (edicaoId, instituicaoId) =>
  api.get(`/edicoes/${edicaoId}/instituicoes/${instituicaoId}/monitores`);

/** `usuarioId` null tira o monitor responsavel. */
export const definirMonitorResponsavel = (edicaoId, instituicaoId, usuarioId) =>
  api.put(`/edicoes/${edicaoId}/instituicoes/${instituicaoId}/monitor-responsavel`, {
    usuario_id: usuarioId,
  });

/** O dia e da instituicao: definir aqui move todas as criancas dela.
 *
 * `onibus` indefinido deixa o transporte como esta — so quem manda o numero
 * quer muda-lo.
 */
export const definirDiaDaInstituicao = (edicaoId, instituicaoId, diaEventoId, onibus) =>
  api.put(`/edicoes/${edicaoId}/instituicoes/${instituicaoId}/dia`, {
    dia_evento_id: diaEventoId,
    ...(onibus === undefined ? {} : { onibus }),
  });

// Instituicoes
export const listarInstituicoes = (filtros = {}) => {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(filtros)) {
    if (v !== "" && v !== null && v !== undefined) p.set(k, v);
  }
  const consulta = p.toString();
  return api.get(`/instituicoes${consulta ? `?${consulta}` : ""}`);
};
/** A instituicao inteira numa edicao: cadastro, dia, nucleo, contagem e quem
 *  da equipe responde por ela, com o contato. */
export const fichaDaInstituicao = (id, edicaoId) =>
  api.get(`/instituicoes/${id}/ficha?edicao_id=${edicaoId}`);
export const criarInstituicao = (dados) => api.post("/instituicoes", dados);
/** Poe nesta edicao uma instituicao que a cidade ja tem; e tira (o cadastro
 *  continua na cidade). */
export const adicionarInstituicaoNaEdicao = (edicaoId, instituicaoId) =>
  api.post(`/edicoes/${edicaoId}/instituicoes/${instituicaoId}`);
export const tirarInstituicaoDaEdicao = (edicaoId, instituicaoId) =>
  api.delete(`/edicoes/${edicaoId}/instituicoes/${instituicaoId}`);
export const editarInstituicao = (id, dados) => api.patch(`/instituicoes/${id}`, dados);
export const dependenciasDaInstituicao = (id) =>
  api.get(`/instituicoes/${id}/dependencias`);
export const apagarInstituicao = (id) =>
  api.delete(`/instituicoes/${id}?confirmar=true`);

// Grupos da comunidade (sugestoes do formulario de comissario).
// Nao ha rota de criar: o grupo nasce junto com o vinculo, em /usuarios.
export const listarGrupos = (edicaoId) =>
  api.get(`/grupos${edicaoId ? `?edicao_id=${edicaoId}` : ""}`);

// Perfis
export const listarPerfis = () => api.get("/perfis");
