import { useEffect, useState } from "react";
import { resumoSerFeliz } from "../../services/serFeliz.js";

const A_CADA = 60 * 1000;

/** O painel do Ser Feliz: quantos padrinhos ja retiraram o cartao, com uma
 *  barra de progresso. Atualiza sozinho a cada minuto, e ao voltar para a aba. */
export default function PainelSerFeliz({ edicaoId }) {
  const [r, definirR] = useState(null);

  useEffect(() => {
    if (!edicaoId) return undefined;
    let vivo = true;
    function buscar() {
      if (document.visibilityState !== "visible") return;
      resumoSerFeliz(edicaoId)
        .then((d) => vivo && definirR(d))
        .catch(() => {});
    }
    buscar();
    const intervalo = setInterval(buscar, A_CADA);
    document.addEventListener("visibilitychange", buscar);
    return () => {
      vivo = false;
      clearInterval(intervalo);
      document.removeEventListener("visibilitychange", buscar);
    };
  }, [edicaoId]);

  if (!r) return null;

  const parte = r.padrinhos > 0 ? Math.round((r.retiraram / r.padrinhos) * 100) : 0;

  return (
    <section className="dia-evento" aria-label="Cartões retirados pelos padrinhos">
      <div className="dia-evento__cabeca">
        <h3 className="dia-evento__titulo">Cartões retirados</h3>
      </div>
      <p className="ser-feliz-painel__numero">
        <strong>{r.retiraram}</strong>
        <span className="ser-feliz-painel__de"> de {r.padrinhos}</span>{" "}
        {r.retiraram === 1 ? "padrinho já retirou o cartão" : "padrinhos já retiraram o cartão"}
      </p>
      <div className="ser-feliz-painel__barra">
        <div
          className="progresso__trilho"
          role="progressbar"
          aria-valuemin={0}
          aria-valuemax={r.padrinhos}
          aria-valuenow={r.retiraram}
          aria-label="Padrinhos que já retiraram o cartão"
        >
          {r.retiraram > 0 && (
            <div className="progresso__marca ser-feliz-painel__marca" style={{ width: `${parte}%` }} />
          )}
        </div>
        <span className="progresso__valor">{parte}%</span>
      </div>
    </section>
  );
}
