import { useMemo } from "react";
import FaixaDeAbas from "../core/FaixaDeAbas.jsx";

import { TODAS } from "./filtroDaAba.js";

/** As abas por instituicao do check-in e do check-out: "Todas" e uma por
 *  instituicao, cada uma com a sua conta. So aparece quando a lista tem mais
 *  de uma instituicao — na pratica, para a coordenacao geral e a coordenacao
 *  da monitoria, que veem a edicao inteira.
 *
 *  `contar(linhas)` devolve o texto pequeno da aba ("12 de 40 presentes"). */
export default function AbasInstituicoes({ linhas, aba, definirAba, contar, reiniciarEm }) {
  const grupos = useMemo(() => {
    const porId = new Map();
    for (const l of linhas) {
      if (!porId.has(l.instituicao_id)) {
        porId.set(l.instituicao_id, { id: l.instituicao_id, nome: l.instituicao, linhas: [] });
      }
      porId.get(l.instituicao_id).linhas.push(l);
    }
    return [...porId.values()];
  }, [linhas]);

  if (grupos.length < 2) return null;

  const botao = (chave, nome, doGrupo) => {
    const ativa = String(aba) === String(chave);
    return (
      <button
        key={chave}
        type="button"
        role="tab"
        aria-selected={ativa}
        className={`aba ${ativa ? "aba--ativa" : ""}`}
        onClick={() => definirAba(chave)}
      >
        <span>{nome}</span>
        <span className="aba__contagem">{contar(doGrupo)}</span>
      </button>
    );
  };

  return (
    <FaixaDeAbas reiniciarEm={reiniciarEm}>
      {botao(TODAS, "Todas", linhas)}
      {grupos.map((g) => botao(g.id, g.nome, g.linhas))}
    </FaixaDeAbas>
  );
}
