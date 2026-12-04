/** Confete caindo, so decoracao (aria-hidden).
 *
 * As pecas sao spans com posicao, cor, giro e atraso calculados de um numero
 * so, e nao sorteados: assim o desenho e o mesmo a cada render, e nada pisca
 * quando o painel atualiza. Com "reduzir movimento" o confete fica parado
 * (ver .confete no CSS).
 */
// So branco e os azuis do sistema: amarelo na interface fica estranho.
const CORES = ["#ffffff", "var(--navy-200)", "var(--navy-400)", "var(--navy-100)", "var(--navy-500)"];

export default function Confete({ pecas = 36, className = "" }) {
  return (
    <div className={`confete ${className}`.trim()} aria-hidden="true">
      {Array.from({ length: pecas }, (_, i) => {
        const x = (i * 37) % 100;
        const atraso = ((i * 53) % 40) / 10;
        const duracao = 3.2 + ((i * 29) % 25) / 10;
        const giro = (i * 47) % 360;
        const forma = i % 3;
        return (
          <span
            key={i}
            className={`confete__peca confete__peca--${forma}`}
            style={{
              left: `${x}%`,
              background: CORES[i % CORES.length],
              animationDelay: `-${atraso}s`,
              animationDuration: `${duracao}s`,
              "--giro": `${giro}deg`,
            }}
          />
        );
      })}
    </div>
  );
}
