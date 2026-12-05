import { api } from "./api.js";

/** Os lembretes do evento da edicao, um grupo por dia. So a coordenacao
 *  recebe: e preciso enxergar todas as criancas para saber se um padrinho
 *  esta pronto. */
export const listarLembretes = (edicaoId) => api.get(`/lembretes?edicao_id=${edicaoId}`);

/** Manda o convite a estes padrinhos, num dia. O servidor so manda a quem
 *  esta pronto e ainda nao recebeu: pedir de novo nao duplica. */
export const enviarLembretes = (edicaoId, diaId, padrinhoIds, canal = "botconversa") =>
  api.post("/lembretes/enviar", {
    edicao_id: edicaoId,
    dia_id: diaId,
    padrinho_ids: padrinhoIds,
    canal,
  });

/** O convite deste padrinho, mas para o numero de quem testa. */
export const testarLembrete = (edicaoId, diaId, padrinhoId, telefone, canal = "botconversa") =>
  api.post("/lembretes/teste", {
    edicao_id: edicaoId,
    dia_id: diaId,
    padrinho_id: padrinhoId,
    telefone,
    canal,
  });

/** Endereco da imagem que o padrinho recebe ao tocar em "Abrir meu cartao!". */
export const enderecoDaPrevia = (edicaoId, diaId, padrinhoId) =>
  `${import.meta.env.VITE_API_URL ?? "/acesso/api"}/lembretes/previa?edicao_id=${edicaoId}&dia_id=${diaId}&padrinho_id=${padrinhoId}`;
