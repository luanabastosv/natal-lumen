import { useEffect, useRef, useState } from "react";
import { useParams } from "react-router-dom";
import { paginaFotos } from "../services/visitantes.js";
import "./FotosEvento.css";

const MASCOTE = "/acesso/images/estrelinha.png";
const AVATAR = "/acesso/images/estrelinha-avatar.png";
const dorme = (ms) => new Promise((r) => setTimeout(r, ms));

/** A pagina do QR Code das fotos: a Estrelinha agradece a presenca, conta
 *  quantos apadrinhamentos ainda faltam e oferece dois botoes: ajudar mais
 *  (o WhatsApp do Apadrinhamento On-line) e ver as fotos.
 *
 * Nao pergunta nada: o contato da pessoa ja ficou no credenciamento, pelo QR
 * Code da entrada (ver CheckinEvento.jsx). Fora da sessao. Abre na tela de
 * entrada (a Estrelinha, a marca e "Acessar minhas fotos"); o toque comeca o
 * chat, com as falas uma a uma e os botoes embaixo.
 */
export default function FotosEvento() {
  const { codigo } = useParams();
  const [fase, definirFase] = useState("carregando"); // carregando | inicio | conversa | botoes | invalido | erro
  const [dados, definirDados] = useState(null);
  const [falas, definirFalas] = useState([]);
  const [digitando, definirDigitando] = useState(false);
  const falasRef = useRef(null);
  const comecou = useRef(false);

  // Toda fala nova (ou os tres pontinhos) leva a lista ate o fim.
  useEffect(() => {
    const el = falasRef.current;
    if (el) el.scrollTo({ top: el.scrollHeight, behavior: "smooth" });
  }, [falas, digitando, fase]);

  useEffect(() => {
    document.body.classList.add("fotos-corpo");
    return () => document.body.classList.remove("fotos-corpo");
  }, []);

  useEffect(() => {
    paginaFotos(codigo)
      .then((r) => {
        definirDados(r);
        definirFase("inicio");
      })
      .catch((e) => definirFase(e.status === 404 ? "invalido" : "erro"));
  }, [codigo]);

  async function fala(...textos) {
    for (const t of textos) {
      definirDigitando(true);
      await dorme(Math.min(450 + t.length * 18, 1300));
      definirDigitando(false);
      definirFalas((f) => [...f, { de: "estrela", texto: t }]);
      await dorme(220);
    }
  }

  // A conversa comeca no toque em "Acessar minhas fotos". O ref segura o
  // StrictMode, que roda o efeito duas vezes no desenvolvimento.
  useEffect(() => {
    if (fase !== "conversa" || comecou.current) return;
    comecou.current = true;
    (async () => {
      await fala("Oi! Eu sou a Estrelinha.", "Obrigada pela sua presença no Natal Lumen! 💛");
      if (dados.faltam > 0 && dados.whatsapp_ajuda) {
        const n = dados.faltam.toLocaleString("pt-BR");
        await fala(
          `Ainda estamos precisando de ${n} apadrinhamentos para que todas as crianças sejam alcançadas pelo Natal Lumen!`,
          "Quer ajudar a gente a chegar lá?",
        );
      }
      definirFase("botoes");
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fase]);

  // "Quero ajudar mais!" e um link de verdade (abre o WhatsApp numa aba
  // nova); a Estrelinha so agradece aqui.
  async function querAjudar() {
    definirFalas((f) => [...f, { de: "pessoa", texto: "Quero ajudar mais!" }]);
    await fala("Que lindo! 💛 Abri o WhatsApp do Apadrinhamento On-line pra você, é só mandar a mensagem.");
  }

  // Sem galeria ainda, o botao das fotos vira o aviso.
  async function semFotos() {
    definirFalas((f) => [...f, { de: "pessoa", texto: "Quero ver minhas fotos" }]);
    await fala(
      "As fotos ainda estão sendo preparadas. Volta por este mesmo QR Code daqui a uns dias que elas vão estar aqui.",
    );
  }

  if (fase === "invalido" || fase === "erro") {
    return (
      <div className="fotos">
        <section className="fotos__inicio">
          <img src={MASCOTE} alt="" className="fotos__mascote" />
          <p className="fotos__aviso">
            {fase === "invalido"
              ? "Esse QR Code não abriu nenhuma galeria. Confere se leu o QR das fotos?"
              : "A internet falhou aqui. Recarrega a página pra tentar de novo?"}
          </p>
        </section>
      </div>
    );
  }

  if (fase === "carregando" || fase === "inicio") {
    return (
      <div className="fotos">
        <section className="fotos__inicio fotos__inicio--entrada">
          {/* A Estrelinha e a marca juntas no meio; o botao separado, embaixo. */}
          <div className="fotos__vitrine">
            <img src={MASCOTE} alt="" className="fotos__mascote fotos__mascote--pula" />
            <h1 className="fotos__marca">natal lumen</h1>
            {/* A linha existe antes de a resposta chegar, para nada pular. */}
            <p className="fotos__edicao">{dados ? `- ${dados.edicao} -` : " "}</p>
          </div>
          <button
            type="button"
            className="fotos__cta fotos__cta--entrada"
            onClick={() => definirFase("conversa")}
            disabled={!dados}
          >
            Acessar minhas fotos
          </button>
        </section>
      </div>
    );
  }

  const convite = dados.faltam > 0 && dados.whatsapp_ajuda;

  return (
    <div className="fotos__chat">
      <div className="fotos__topo">
        <span className="fotos__topo-marca">natal lumen</span>
        <span className="fotos__topo-edicao">{dados.edicao}</span>
      </div>
      <div className="fotos__palco">
        <div className="fotos__falas" aria-live="polite" ref={falasRef}>
          {falas.map((f, i) => {
            if (f.de === "pessoa") {
              return (
                <div key={i} className="fotos__balao fotos__balao--pessoa">
                  {f.texto}
                </div>
              );
            }
            // Como num chat: o nome em cima da primeira fala de cada sequencia
            // e a foto ao lado da ultima (que pode ser os tres pontinhos).
            const primeira = falas[i - 1]?.de !== "estrela";
            const ultima = falas[i + 1] ? falas[i + 1].de !== "estrela" : !digitando;
            return (
              <div key={i} className="fotos__linha">
                {ultima ? <Avatar /> : <span className="fotos__avatar-vaga" />}
                <div className="fotos__balao-grupo">
                  {primeira && <span className="fotos__autora">Estrelinha</span>}
                  <div className="fotos__balao">{f.texto}</div>
                </div>
              </div>
            );
          })}
          {digitando && (
            <div className="fotos__linha">
              <Avatar />
              <div className="fotos__balao-grupo">
                {falas[falas.length - 1]?.de !== "estrela" && (
                  <span className="fotos__autora">Estrelinha</span>
                )}
                <div
                  className="fotos__balao fotos__balao--digitando"
                  aria-label="Estrelinha digitando"
                >
                  <i />
                  <i />
                  <i />
                </div>
              </div>
            </div>
          )}
        </div>
      </div>

      <div className="fotos__base">
        {fase === "botoes" && (
          <div className="fotos__escolha">
            {convite && (
              <a
                className="fotos__cta fotos__cta--largo"
                href={dados.whatsapp_ajuda}
                target="_blank"
                rel="noopener noreferrer"
                onClick={querAjudar}
              >
                Quero ajudar mais!
              </a>
            )}
            {dados.link_fotos ? (
              <a
                className={`fotos__cta fotos__cta--largo ${convite ? "fotos__cta--contorno" : ""}`}
                href={dados.link_fotos}
                rel="noopener"
              >
                Ver minhas fotos
              </a>
            ) : (
              <button
                type="button"
                className={`fotos__cta fotos__cta--largo ${convite ? "fotos__cta--contorno" : ""}`}
                onClick={semFotos}
                disabled={digitando}
              >
                Ver minhas fotos
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

/** A foto da Estrelinha no chat, como a de um contato. */
function Avatar() {
  return (
    <span className="fotos__avatar">
      <img src={AVATAR} alt="" />
    </span>
  );
}
