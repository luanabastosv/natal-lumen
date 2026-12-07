import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { conferirQrCode, fazerCheckin } from "../services/visitantes.js";
import "./CheckinEvento.css";

const MASCOTE = "/acesso/images/estrelinha.png";
const GUARDADO = "natal-lumen-checkin";

function mascararCelular(valor) {
  const d = valor.replace(/\D/g, "").slice(0, 11);
  if (d.length <= 2) return d;
  if (d.length <= 6) return `(${d.slice(0, 2)}) ${d.slice(2)}`;
  return `(${d.slice(0, 2)}) ${d.slice(2, d.length - 4)}-${d.slice(-4)}`;
}

function mascararData(valor) {
  const d = valor.replace(/\D/g, "").slice(0, 8);
  if (d.length <= 2) return d;
  if (d.length <= 4) return `${d.slice(0, 2)}/${d.slice(2)}`;
  return `${d.slice(0, 2)}/${d.slice(2, 4)}/${d.slice(4)}`;
}

/** "17/05/1990" -> "1990-05-17", ou null se nao for uma data de verdade. */
function dataIso(texto) {
  const m = texto.match(/^(\d{2})\/(\d{2})\/(\d{4})$/);
  if (!m) return null;
  const [, dia, mes, ano] = m.map(Number);
  const d = new Date(ano, mes - 1, dia);
  if (d.getFullYear() !== ano || d.getMonth() !== mes - 1 || d.getDate() !== dia) return null;
  const hoje = new Date();
  if (d > hoje || ano < hoje.getFullYear() - 120) return null;
  return `${m[3]}-${m[2]}-${m[1]}`;
}

/** "05/12": hoje no fuso do evento, como o check-in comeca ("05/12 às 18:42"). */
function hojeNoEvento() {
  return new Intl.DateTimeFormat("pt-BR", {
    timeZone: "America/Fortaleza",
    day: "2-digit",
    month: "2-digit",
  }).format(new Date());
}

// O ultimo check-in fica no aparelho: quem fecha a aba e le o QR de novo ve a
// tela de confirmacao outra vez, sem preencher tudo. Mas so no MESMO dia: o QR
// e o mesmo no sabado e no domingo, e quem volta no outro dia faz um check-in
// novo, que e o que conta aquele dia. So conveniencia; se o navegador nao
// deixar guardar, a pagina funciona igual.
function lerGuardado(codigo) {
  try {
    const g = JSON.parse(localStorage.getItem(GUARDADO) || "null");
    if (!g || g.codigo !== codigo) return null;
    if (!String(g.checkin?.checkin_em ?? "").startsWith(hojeNoEvento())) return null;
    return g.checkin;
  } catch {
    return null;
  }
}

function guardar(codigo, checkin) {
  try {
    if (checkin) localStorage.setItem(GUARDADO, JSON.stringify({ codigo, checkin }));
    else localStorage.removeItem(GUARDADO);
  } catch {
    /* sem armazenamento: tudo bem */
  }
}

/** O QR Code da entrada do evento: o credenciamento.
 *
 * Impresso e colado no evento. Quem chega le, responde cinco coisas (nome,
 * nascimento, WhatsApp, se e membro ativo da Obra Lumen e o aceite da LGPD)
 * e mostra na entrada a tela do check-in: AMARELA para voluntario (membro
 * ativo) e AZUL para visitante. A cor diz a equipe da porta qual pulseira
 * entregar; a palavra "voluntario" ou "visitante" nao aparece para a pessoa,
 * e so controle interno (fica na tela Credenciamento do sistema).
 *
 * Fora da sessao: quem abre e a pessoa, no proprio celular.
 */
export default function CheckinEvento() {
  const { codigo } = useParams();
  const [invalido, definirInvalido] = useState(false);
  // A edicao do QR e se o credenciamento dela esta aberto: so nos dias do
  // evento DESTA edicao. null enquanto confere, para o formulario nao piscar
  // e sumir fora do evento.
  const [qr, definirQr] = useState(null);
  const [feito, definirFeito] = useState(() => lerGuardado(codigo));

  const [nome, definirNome] = useState("");
  const [nascimento, definirNascimento] = useState("");
  const [whatsapp, definirWhatsapp] = useState("");
  const [membro, definirMembro] = useState(null);
  const [aceite, definirAceite] = useState(false);
  const [tentou, definirTentou] = useState(false);
  const [enviando, definirEnviando] = useState(false);
  const [erroEnvio, definirErroEnvio] = useState("");

  useEffect(() => {
    // So confere se o QR existe: o nome da edicao aparece no ingresso.
    conferirQrCode(codigo)
      .then((r) => definirQr(r))
      .catch((e) => {
        if (e.status === 404) definirInvalido(true);
        // Sem internet na hora de conferir: mostra o formulario, e o envio diz
        // se nao deu.
        else definirQr({ situacao: "aberto" });
      });
  }, [codigo]);

  useEffect(() => {
    document.body.classList.add("checkin-corpo");
    return () => document.body.classList.remove("checkin-corpo");
  }, []);

  const nomeLimpo = nome.trim().replace(/\s+/g, " ");
  const erros = {
    nome:
      nomeLimpo.split(" ").filter((p) => p.length >= 2).length < 2
        ? "Escreva seu nome completo, com sobrenome."
        : "",
    nascimento: dataIso(nascimento) ? "" : "Confira a data: dia/mês/ano.",
    whatsapp: [10, 11].includes(whatsapp.replace(/\D/g, "").length)
      ? ""
      : "Coloque o número com DDD.",
    membro: membro === null ? "Escolha sim ou não." : "",
    aceite: aceite ? "" : "Precisamos do seu aceite para fazer o check-in.",
  };
  const valido = Object.values(erros).every((e) => !e);
  const mostra = (campo) => (tentou ? erros[campo] : "");

  async function enviar(e) {
    e.preventDefault();
    definirTentou(true);
    definirErroEnvio("");
    if (!valido || enviando) return;
    definirEnviando(true);
    try {
      const r = await fazerCheckin(codigo, {
        nome: nomeLimpo,
        nascimento: dataIso(nascimento),
        whatsapp,
        membro,
        consentimento: aceite,
      });
      guardar(codigo, r);
      definirFeito(r);
      window.scrollTo(0, 0);
    } catch (err) {
      definirErroEnvio(
        err.status === 0 || !err.status
          ? "A internet falhou. Tenta de novo?"
          : err.message || "Não deu certo. Tenta de novo?",
      );
    } finally {
      definirEnviando(false);
    }
  }

  function outroCheckin() {
    guardar(codigo, null);
    definirFeito(null);
    definirNome("");
    definirNascimento("");
    definirWhatsapp("");
    definirMembro(null);
    definirAceite(false);
    definirTentou(false);
  }

  if (invalido) {
    return (
      <div className="checkin">
        <section className="checkin__aviso">
          <img src={MASCOTE} alt="" className="checkin__mascote" />
          <p>Esse QR Code não abriu nenhum evento. Confere se leu o QR do credenciamento?</p>
        </section>
      </div>
    );
  }

  if (qr && qr.situacao !== "aberto") {
    const evento = qr.edicao ? `do Natal Lumen ${qr.edicao}` : "do evento";
    return (
      <div className="checkin">
        <section className="checkin__aviso">
          <img src={MASCOTE} alt="" className="checkin__mascote" />
          <p>
            {qr.situacao === "encerrado"
              ? `O credenciamento ${evento} foi encerrado. Obrigado por ter vindo!`
              : qr.abre_em
                ? `O credenciamento ${evento} abre no dia ${qr.abre_em}. Te esperamos!`
                : `O credenciamento ${evento} abre no dia do evento. Te esperamos!`}
          </p>
        </section>
      </div>
    );
  }

  if (qr === null && !feito) {
    return <div className="checkin" />;
  }

  if (feito) {
    const cor = feito.voluntario ? "amarelo" : "azul";
    return (
      <div className={`checkin-feito checkin-feito--${cor}`}>
        <div className="checkin-feito__miolo">
          <img src={MASCOTE} alt="" className="checkin-feito__mascote" />
          <div className="checkin-feito__ticket">
            <div className="checkin-feito__ticket-topo">
              <svg className="checkin-feito__ok" viewBox="0 0 24 24" aria-hidden="true">
                <path d="M5 12.5l4.5 4.5L19 7.5" />
              </svg>
              <p className="checkin-feito__titulo">Check-in feito!</p>
              <p className="checkin-feito__nome">{feito.nome}</p>
            </div>
            {/* Como num ingresso: rotulo pequeno em cima, dado embaixo. */}
            <dl className="checkin-feito__ticket-base">
              <div>
                <dt>Evento</dt>
                <dd>{feito.edicao}</dd>
              </div>
              <div>
                <dt>Check-in</dt>
                <dd>{feito.checkin_em}</dd>
              </div>
            </dl>
          </div>
          <p className="checkin-feito__dica">Mostre esta tela na entrada</p>
        </div>
        <button type="button" className="checkin-feito__outro" onClick={outroCheckin}>
          Fazer o check-in de outra pessoa
        </button>
      </div>
    );
  }

  return (
    <div className="checkin">
      <header className="checkin__cabeca">
        <img src={MASCOTE} alt="" className="checkin__mascote checkin__mascote--pula" />
        <h1 className="checkin__titulo">Que bom que você veio!</h1>
        <p className="checkin__lede">Responda rapidinho para fazer seu check‑in.</p>
      </header>

      <form className="checkin__form" onSubmit={enviar} noValidate>
        <Campo rotulo="Nome completo" erro={mostra("nome")}>
          <input
            type="text"
            autoComplete="name"
            autoCapitalize="words"
            maxLength={160}
            value={nome}
            onChange={(e) => definirNome(e.target.value)}
          />
        </Campo>

        <Campo rotulo="Data de nascimento" erro={mostra("nascimento")}>
          <input
            type="text"
            inputMode="numeric"
            autoComplete="bday"
            placeholder="dd/mm/aaaa"
            value={nascimento}
            onChange={(e) => definirNascimento(mascararData(e.target.value))}
          />
        </Campo>

        <Campo rotulo="WhatsApp" erro={mostra("whatsapp")}>
          <input
            type="tel"
            inputMode="numeric"
            autoComplete="tel-national"
            placeholder="(85) 9 0000-0000"
            value={whatsapp}
            onChange={(e) => definirWhatsapp(mascararCelular(e.target.value))}
          />
        </Campo>

        <fieldset className="checkin__campo">
          <legend className="checkin__rotulo">Você é membro ativo da Obra Lumen?</legend>
          <div className="checkin__opcoes" role="radiogroup">
            {[
              [true, "Sim"],
              [false, "Não"],
            ].map(([valor, rotulo]) => (
              <label
                key={rotulo}
                className={`checkin__opcao ${membro === valor ? "checkin__opcao--marcada" : ""}`}
              >
                <input
                  type="radio"
                  name="membro"
                  checked={membro === valor}
                  onChange={() => definirMembro(valor)}
                />
                {rotulo}
              </label>
            ))}
          </div>
          {mostra("membro") && <p className="checkin__erro">{mostra("membro")}</p>}
        </fieldset>

        <label className={`checkin__aceite ${mostra("aceite") ? "checkin__aceite--erro" : ""}`}>
          <input type="checkbox" checked={aceite} onChange={(e) => definirAceite(e.target.checked)} />
          <span>
            Autorizo o uso dos meus dados pessoais pelo Natal Lumen para o credenciamento e o
            contato sobre o evento, conforme a LGPD.
          </span>
        </label>
        {mostra("aceite") && <p className="checkin__erro">{mostra("aceite")}</p>}

        {erroEnvio && <p className="checkin__erro checkin__erro--envio">{erroEnvio}</p>}

        <button type="submit" className="checkin__botao" disabled={enviando}>
          {enviando ? "Enviando..." : "Fazer check-in"}
        </button>
      </form>
    </div>
  );
}

function Campo({ rotulo, erro, children }) {
  return (
    <label className={`checkin__campo ${erro ? "checkin__campo--erro" : ""}`}>
      <span className="checkin__rotulo">{rotulo}</span>
      {children}
      {erro && <span className="checkin__erro">{erro}</span>}
    </label>
  );
}
