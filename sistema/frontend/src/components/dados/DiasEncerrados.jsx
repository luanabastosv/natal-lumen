import { useEffect, useState } from "react";
import { diasEncerrados } from "../../services/logistica.js";
import { rotuloDia } from "../../utils/dinheiro.js";

/** O fechamento de cada dia do evento que ja passou: quantas criancas foram e
 *  quantas faltaram. O dia em andamento e do DiaDoEvento. */
export default function DiasEncerrados({ edicaoId }) {
  // Guardado com a edicao: ao trocar, a anterior nao aparece por um instante.
  const [resposta, definirResposta] = useState(null);

  useEffect(() => {
    let vivo = true;
    diasEncerrados(edicaoId)
      .then((dias) => vivo && definirResposta({ edicaoId, dias }))
      // E um resumo: se a consulta falhar, ele so nao aparece.
      .catch(() => {});
    return () => {
      vivo = false;
    };
  }, [edicaoId]);

  const dias = resposta?.edicaoId === edicaoId ? resposta.dias : [];
  if (dias.length === 0) return null;

  const soma = (campo) => dias.reduce((total, d) => total + d[campo], 0);
  const linhas = [
    ...dias.map((d) => ({ ...d, nome: rotuloDia(d.dia_data, d.dia_descricao) })),
    ...(dias.length > 1
      ? [{ nome: "Total", foram: soma("foram"), faltaram: soma("faltaram"), total: true }]
      : []),
  ];

  return (
    <section className="dia-evento" aria-label="Presença das crianças em cada dia">
      <h3 className="dia-evento__titulo">Presença em cada dia</h3>
      <table className="presenca">
        <thead>
          <tr>
            <th>Dia</th>
            <th>Foram</th>
            <th>Faltaram</th>
          </tr>
        </thead>
        <tbody>
          {linhas.map((l) => (
            <tr key={l.nome} className={l.total ? "presenca__total" : undefined}>
              <th scope="row">{l.nome}</th>
              <td>{l.foram}</td>
              <td>{l.faltaram}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
