import { useEffect, useState } from "react";
import { Estrela, MenuCheckout, Onibus } from "../core/icones.jsx";
import { resumoDoDia } from "../../services/logistica.js";
import { rotuloDia } from "../../utils/dinheiro.js";

const A_CADA = 60 * 1000;

/** O dia do evento no painel, como duas estradas: na ida, o onibus anda do
 *  ponto de partida ate a estrela do Natal Lumen conforme as criancas fazem
 *  check-in; na volta, anda ate a casinha conforme fazem check-out.
 *
 *  Por dia: no sabado so as criancas de sabado, no domingo zera (quem decide
 *  o dia e o backend). So aparece no proprio dia, depois do primeiro check-in
 *  ou falta. Atualiza sozinho a cada minuto. */
export default function DiaDoEvento({ edicaoId }) {
  const [r, definirR] = useState(null);

  useEffect(() => {
    if (!edicaoId) return undefined;
    let vivo = true;
    function buscar() {
      if (document.visibilityState !== "visible") return;
      resumoDoDia(edicaoId)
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

  // So no proprio dia: virou a meia-noite, o cartao some.
  if (!r || !r.hoje || (r.checkin === 0 && r.faltas === 0)) return null;

  const dia = rotuloDia(r.dia_data, r.dia_descricao);

  return (
    <section className="dia-evento" aria-label={`Check-in e check-out de ${dia}`}>
      <div className="dia-evento__cabeca">
        <h3 className="dia-evento__titulo">{`Hoje · ${dia}`}</h3>
        {r.faltas > 0 && (
          <span className="dia-evento__faltas">
            {r.faltas} {r.faltas === 1 ? "falta" : "faltas"}
          </span>
        )}
      </div>

      <Estrada
        rotulo="Check-in"
        valor={r.checkin}
        de={r.criancas - r.faltas}
        Destino={Estrela}
        destino="Natal Lumen"
      />
      <Estrada
        rotulo="Check-out"
        valor={r.saidas}
        de={r.checkin}
        Destino={MenuCheckout}
        destino="Casa"
      />
    </section>
  );
}

/** Uma estrada: o onibus anda da esquerda ate o destino na proporcao feita. */
function Estrada({ rotulo, valor, de, Destino, destino }) {
  const parte = de > 0 ? Math.min(100, (valor / de) * 100) : 0;
  const chegou = de > 0 && valor >= de;

  return (
    <div className={`estrada ${chegou ? "estrada--chegou" : ""}`.trim()}>
      <div className="estrada__topo">
        <span className="estrada__rotulo">{rotulo}</span>
        <span className="estrada__numero">
          {valor}
          <span className="estrada__de">/{de}</span>
        </span>
      </div>
      <div
        className="estrada__pista"
        role="img"
        aria-label={`${rotulo}: ${valor} de ${de} crianças`}
      >
        <div className="estrada__feito" style={{ width: `${parte}%` }} />
        <span className="estrada__onibus" style={{ left: `${parte}%` }}>
          <Onibus t={22} />
        </span>
        <span className="estrada__destino" title={destino}>
          <Destino t={22} />
        </span>
      </div>
    </div>
  );
}
