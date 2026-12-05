import Button from "../core/Button.jsx";
import { Cadeado } from "../core/icones.jsx";

/** Para quem ve a edicao inteira (coordenacao geral e da monitoria): os
 *  botoes do check-in e do check-out nascem travados. Quem marca e o monitor
 *  responsavel pela instituicao; a coordenacao acompanha, e so destrava
 *  quando precisa corrigir algo. A trava e so da tela: o backend continua
 *  aceitando a coordenacao. */
export default function TravaDaCoordenacao({ travado, definirTravado, oQue }) {
  return (
    <div className={`checkin-trava ${travado ? "" : "checkin-trava--aberta"}`.trim()}>
      <span className="checkin-trava__icone">
        <Cadeado t={18} aberto={!travado} />
      </span>
      <p className="checkin-trava__texto">
        {travado
          ? `Quem marca o ${oQue} é o monitor responsável pela instituição. Os botões estão travados para você só acompanhar.`
          : `Edição liberada. Lembre que o ${oQue} é do monitor: corrija só o que for preciso.`}
      </p>
      <Button size="sm" variant={travado ? "secondary" : "ghost"} onClick={() => definirTravado(!travado)}>
        {travado ? "Editar" : "Travar de novo"}
      </Button>
    </div>
  );
}
