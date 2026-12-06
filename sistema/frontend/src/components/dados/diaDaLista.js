/** O dia do evento de uma lista de criancas, se todas sao do mesmo dia.
 *  E o que a etiqueta do dia mostra em cada aba do check-in e do check-out:
 *  numa aba de instituicao, o dia dela; em "Todas", so se for um dia so. */
export function diaDaLista(linhas) {
  const datas = new Set(linhas.map((l) => l.dia_evento ?? null));
  if (datas.size !== 1) return null;
  const l = linhas[0];
  return l?.dia_evento ? { data: l.dia_evento, descricao: l.dia_evento_descricao } : null;
}
