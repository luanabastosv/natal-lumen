/** Ambiente local: `?cesta100` na URL simula a cesta 100% apadrinhada (o
 *  modal de comemoracao, a tag do banner e o card do painel), para ver a tela
 *  antes do dia. O valor e guardado na aba em main.jsx, porque a rota "/" e o
 *  login redirecionam e perdem a URL. `?cesta100=0` desliga. Na producao e
 *  sempre falso. */
export function simulaCesta100() {
  if (!import.meta.env.DEV) return false;
  try {
    return sessionStorage.getItem("nl_cesta100") === "1";
  } catch {
    return false;
  }
}
