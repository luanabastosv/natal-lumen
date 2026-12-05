export const TODAS = "todas";

/** As linhas da aba escolhida. Uma aba que sumiu (troca de edicao) volta a "Todas". */
export function linhasDaAba(linhas, aba) {
  if (aba === TODAS) return linhas;
  const daAba = linhas.filter((l) => String(l.instituicao_id) === String(aba));
  return daAba.length ? daAba : linhas;
}
