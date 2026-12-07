import { useEffect, useState } from "react";
import Button from "../core/Button.jsx";
import { Atencao } from "../core/icones.jsx";
import Carregando from "../feedback/Carregando.jsx";
import Mensagem from "../feedback/Mensagem.jsx";
import Modal from "../feedback/Modal.jsx";
import {
  finalizarEdicao,
  previaDaFinalizacao,
  redistribuirOnline,
} from "../../services/cadastros.js";

function plural(n, um, muitos) {
  return `${n} ${n === 1 ? um : muitos}`;
}

function quemRecebeu(equipe) {
  return equipe.map((p) => `${p.nome} (${p.criancas})`).join(", ");
}

/** A janela de finalizar o evento, reabrir ou dividir de novo o apadrinhamento
 *  online. So a administracao geral chega aqui (o servidor confere).
 *
 *  `acao`: "finalizar" | "reabrir" | "dividir". */
export default function FinalizarEvento({ edicao, acao, aoFechar, aoConcluir }) {
  const [previa, definirPrevia] = useState(null);
  const [enviando, definirEnviando] = useState(false);
  const [erro, definirErro] = useState("");
  const precisaPrevia = acao !== "reabrir";

  useEffect(() => {
    if (!precisaPrevia) return undefined;
    let vivo = true;
    previaDaFinalizacao(edicao.id)
      .then((r) => vivo && definirPrevia(r))
      .catch((e) => vivo && definirErro(e.message));
    return () => {
      vivo = false;
    };
  }, [edicao.id, precisaPrevia]);

  async function confirmar() {
    definirErro("");
    definirEnviando(true);
    try {
      if (acao === "dividir") {
        const d = await redistribuirOnline(edicao.id);
        aoConcluir(
          d.equipe.length
            ? `${plural(d.distribuidas, "criança dividida", "crianças divididas")}: ${quemRecebeu(d.equipe)}.`
            : "Ninguém no apadrinhamento online: nada foi dividido.",
        );
        return;
      }
      const r = await finalizarEdicao(edicao.id, acao === "finalizar");
      if (acao === "reabrir") {
        aoConcluir(`${edicao.nome} reaberta: a equipe voltou a ter acesso.`);
        return;
      }
      const d = r.distribuicao;
      aoConcluir(
        d?.equipe?.length
          ? `Evento finalizado. ${plural(d.distribuidas, "criança foi", "crianças foram")} para o apadrinhamento online: ${quemRecebeu(d.equipe)}.`
          : "Evento finalizado. Ninguém no apadrinhamento online: as crianças continuam com quem estavam.",
      );
    } catch (e) {
      definirErro(e.message);
      definirEnviando(false);
    }
  }

  const titulo =
    acao === "finalizar"
      ? "Finalizar o evento"
      : acao === "reabrir"
        ? "Reabrir o evento"
        : "Dividir o apadrinhamento online";
  const botao = acao === "finalizar" ? "Finalizar evento" : acao === "reabrir" ? "Reabrir" : "Dividir";

  const equipe = previa?.equipe ?? [];
  const porPessoa = equipe.length ? Math.ceil((previa?.criancas ?? 0) / equipe.length) : 0;

  return (
    <Modal
      titulo={titulo}
      rotulo={edicao.nome}
      aoFechar={aoFechar}
      rodape={
        <div className="barra-acoes barra-acoes--pontas">
          <Button variant="ghost" onClick={aoFechar}>
            Cancelar
          </Button>
          <Button
            onClick={confirmar}
            carregando={enviando}
            disabled={precisaPrevia && !previa}
          >
            {botao}
          </Button>
        </div>
      }
    >
      <div className="finalizar">
        {acao === "finalizar" && (
          <p>
            A equipe desta edição passa a ver <strong>só o painel</strong>, com um agradecimento e
            o pedido de feedback. Crianças, padrinhos, cartões, check-in e programação saem do
            acesso dela. A coordenação geral, a administração e o apadrinhamento online continuam
            vendo tudo.
          </p>
        )}
        {acao === "reabrir" && (
          <p>
            A equipe volta a ter o acesso de antes. As crianças que foram para o apadrinhamento
            online continuam com ele (dá para trocar o responsável na lista geral).
          </p>
        )}
        {acao === "dividir" && (
          <p>
            Tudo o que ainda falta é dividido de novo entre quem está no apadrinhamento online
            agora. Use quando alguém entrar ou sair do time.
          </p>
        )}

        {precisaPrevia && !previa && !erro && <Carregando>Contando as crianças...</Carregando>}

        {previa && (
          <div className="finalizar__divisao">
            <strong>
              {plural(previa.criancas, "criança ainda sem padrinho", "crianças ainda sem padrinho")}
            </strong>{" "}
            (de cesta, de festa ou dos dois, sem as desistentes).
            {equipe.length > 0 ? (
              <p>
                Vão ser divididas entre {plural(equipe.length, "pessoa", "pessoas")} do
                apadrinhamento online, cerca de {porPessoa} para cada:{" "}
                {equipe.map((p) => p.nome).join(", ")}. A parte que já tem padrinho continua com
                quem estava.
              </p>
            ) : (
              <p className="finalizar__aviso">
                <Atencao t={16} />
                <span>
                  Ninguém nesta edição tem o perfil Apadrinhamento online: as crianças continuam
                  com quem estão. Dê o perfil em Usuários e use &quot;Dividir apadrinhamento
                  online&quot; depois.
                </span>
              </p>
            )}
          </div>
        )}

        <Mensagem tipo="erro">{erro}</Mensagem>
      </div>
    </Modal>
  );
}
