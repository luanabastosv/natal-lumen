import { useState } from "react";
import Button from "../core/Button.jsx";
import { Entrada } from "../core/Campo.jsx";
import Carregando from "./Carregando.jsx";
import Mensagem from "./Mensagem.jsx";
import Modal from "./Modal.jsx";

/** Rotulo de cada chave devolvida por /dependencias.
 *
 * O backend manda a chave crua e sem acento ("criancas", "cartoes") de
 * proposito: o acento e a flexao de numero sao assunto de tela, e e aqui que
 * o sistema escreve em portugues de verdade. Chave nova que chegue sem rotulo
 * aparece como veio, em vez de sumir da conta.
 */
const ROTULOS = {
  edicoes: ["edição", "edições"],
  instituicoes: ["instituição", "instituições"],
  dias: ["dia do evento", "dias do evento"],
  criancas: ["criança", "crianças"],
  cartoes: ["cartão digitalizado", "cartões digitalizados"],
  autorizacoes: ["autorização digitalizada", "autorizações digitalizadas"],
  kits: ["kit", "kits"],
  padrinhos: ["padrinho", "padrinhos"],
  apadrinhamentos: ["apadrinhamento", "apadrinhamentos"],
  pagamentos: ["pagamento registrado", "pagamentos registrados"],
  compras: ["saída do financeiro", "saídas do financeiro"],
  recebimentos: ["recebimento", "recebimentos"],
  acessos: ["acesso de equipe", "acessos de equipe"],
  atribuicoes: ["atribuição de comissário", "atribuições de comissário"],
  grupos: ["grupo da comunidade", "grupos da comunidade"],
};

function rotular({ chave, quantidade }) {
  const [singular, plural] = ROTULOS[chave] ?? [chave, chave];
  return `${quantidade} ${quantidade === 1 ? singular : plural}`;
}

/** Janela de "apagar mesmo?", com a conta do que vai junto.
 *
 * Apagar cidade, edicao ou instituicao nunca e apagar uma linha: cada uma
 * segura um bloco de dados atras dela. Quem clica precisa ver o TAMANHO desse
 * bloco antes de decidir — por isso a janela abre pedindo a conta ao servidor
 * e o botao que apaga so libera depois que a conta chega.
 *
 * `dependencias` em null quer dizer "ainda perguntando".
 */
export default function ConfirmarExclusao({
  rotulo,
  nome,
  dependencias,
  // Uma frase a mais sobre o que este cadastro em particular leva ou deixa —
  // que a edicao nao leva as instituicoes, por exemplo.
  nota,
  erro,
  apagando = false,
  // Pede a senha de quem apaga, de novo, antes de liberar o botao. Para o
  // que nao tem volta e leva muito junto (edicao, cidade). `aoConfirmar`
  // recebe a senha digitada.
  pedirSenha = false,
  // Com algo ligado, nao apaga de jeito nenhum: a janela so explica e manda
  // desativar. A instituicao e assim desde 07/12/2026 (o cadastro atravessa
  // os anos, e apagar levaria o historico junto).
  soVazia = false,
  aoConfirmar,
  aoFechar,
}) {
  const [senha, definirSenha] = useState("");
  // Sem a conta em maos o botao nao libera: apagar sem ter visto o que vai
  // junto e exatamente o que esta janela existe para evitar. Se a conta falhou,
  // o que aparece e o erro — nao adianta seguir dizendo "conferindo".
  const podeApagar = Boolean(dependencias) && (!pedirSenha || senha.length > 0);
  const conferindo = !dependencias && !erro;
  const itens = dependencias?.itens ?? [];
  const total = dependencias?.total ?? 0;
  // A conta traz a propria instituicao; o que barra e o que esta ligado a ela.
  const barrada = soVazia && itens.some((i) => i.chave !== "instituicoes");

  function fechar() {
    if (!apagando) aoFechar();
  }

  return (
    <Modal
      rotulo={rotulo}
      titulo={barrada ? `${nome} não pode ser apagada` : `Apagar ${nome}?`}
      aoFechar={fechar}
      rodape={
        barrada ? (
          <div className="barra-acoes barra-acoes--fim" style={{ marginTop: 0 }}>
            <Button variant="secondary" onClick={fechar}>
              Entendi
            </Button>
          </div>
        ) : (
        <div className="barra-acoes barra-acoes--fim" style={{ marginTop: 0 }}>
          <Button
            variant="perigo"
            onClick={() => aoConfirmar(senha)}
            carregando={apagando}
            disabled={!podeApagar}
          >
            {apagando ? "Apagando..." : "Apagar mesmo assim"}
          </Button>
          <Button variant="ghost" onClick={fechar} disabled={apagando}>
            Cancelar
          </Button>
        </div>
        )
      }
    >
      <Mensagem tipo="erro">{erro}</Mensagem>

      {conferindo ? (
        <Carregando>Conferindo o que está ligado a {nome}...</Carregando>
      ) : !dependencias ? null : barrada ? (
        <>
          <p className="exclusao__texto">
            <strong>{nome}</strong> tem dados guardados, deste ano ou de anos
            anteriores:
          </p>
          <ul className="exclusao__lista">
            {itens
              .filter((item) => item.chave !== "instituicoes")
              .map((item) => (
                <li key={item.chave}>{rotular(item)}</li>
              ))}
          </ul>
          <p className="exclusao__texto">
            Para não perder esse histórico, ela não é apagada. Se ela não participa
            mais, use <strong>Desativar</strong>.
          </p>
        </>
      ) : total === 0 ? (
        <p className="exclusao__texto">
          Nada depende de <strong>{nome}</strong> — apagar não leva mais nada junto.
        </p>
      ) : (
        <>
          <p className="exclusao__texto">
            Apagar <strong>{nome}</strong> leva junto:
          </p>
          <ul className="exclusao__lista">
            {itens.map((item) => (
              <li key={item.chave}>{rotular(item)}</li>
            ))}
          </ul>
        </>
      )}

      {nota && !barrada && <p className="campo__dica">{nota}</p>}

      {!barrada && (
        <Mensagem tipo="aviso">Não dá para voltar atrás depois de apagar.</Mensagem>
      )}

      {pedirSenha && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (podeApagar && !apagando) aoConfirmar(senha);
          }}
        >
          <Entrada
            rotulo="Sua senha, para confirmar"
            tipo="password"
            autoComplete="current-password"
            value={senha}
            onChange={(e) => definirSenha(e.target.value)}
            dica="A mesma senha com que você entra no sistema."
          />
        </form>
      )}
    </Modal>
  );
}
