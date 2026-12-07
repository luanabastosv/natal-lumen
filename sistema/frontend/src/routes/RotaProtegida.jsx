import { Navigate } from "react-router-dom";
import Carregando from "../components/feedback/Carregando.jsx";
import EmptyState from "../components/feedback/EmptyState.jsx";
import { useSessao } from "../contexts/useSessao.js";
import { eCoordenacaoGeral } from "../components/layout/menu.js";

/** Exige sessao e, opcionalmente, permissao.
 *
 * `permissao` exige aquela. `permissoes` exige QUALQUER uma da lista — e a
 * tela que junta assuntos de donos diferentes, como o financeiro, onde cada
 * aba tem a sua e a pessoa entra pela que alcanca.
 *
 * Esconder a rota e conveniencia de navegacao. A porta de verdade e o backend:
 * cada rota da API confere a permissao por conta propria.
 */
export default function RotaProtegida({
  permissao,
  permissoes,
  apenasAdmin = false,
  // So a coordenacao geral do evento (e a administracao geral).
  soCoordenacaoGeral = false,
  // Some depois que o evento da edicao e finalizado (a programacao).
  escondeDepoisDoEvento = false,
  children,
}) {
  const { autenticado, carregando, pode, usuario, vinculoAtivo, depoisDoEvento, eventoFinalizado } =
    useSessao();

  if (carregando) {
    return <Carregando tela>Verificando sua sessão...</Carregando>;
  }

  if (!autenticado) {
    // Depois de entrar, o login leva sempre ao painel (ver Login.jsx).
    return <Navigate to="/entrar" replace />;
  }

  if (apenasAdmin && !usuario?.admin_geral) {
    return (
      <EmptyState
        titulo="Seção da administração geral"
        corpo="Esta parte do sistema é só da administração geral do projeto."
      />
    );
  }

  if (soCoordenacaoGeral && !eCoordenacaoGeral(usuario, vinculoAtivo)) {
    return (
      <EmptyState
        titulo="Seção da coordenação geral"
        corpo="Esta lista é da coordenação geral do evento."
      />
    );
  }

  const exigidas = permissoes ?? (permissao ? [permissao] : []);
  const negada = exigidas.length > 0 && !exigidas.some((p) => pode(p));

  // O evento acabou: quem chega por um link guardado encontra o motivo, e nao
  // um "sem acesso" que parece erro.
  const escondida =
    escondeDepoisDoEvento && eventoFinalizado && !eCoordenacaoGeral(usuario, vinculoAtivo);
  if ((depoisDoEvento && negada) || escondida) {
    return (
      <EmptyState
        titulo="O evento terminou"
        corpo={
          depoisDoEvento
            ? "Obrigado por tudo o que você fez nesta edição! Os dados das crianças e dos padrinhos ficam agora com a coordenação. Seu painel continua aberto."
            : "A programação era do dia do evento, que já passou."
        }
      />
    );
  }

  if (negada) {
    return (
      <EmptyState
        titulo="Você não tem acesso a esta seção"
        corpo="Se precisa dela para o seu trabalho, fale com a coordenação da sua cidade."
      />
    );
  }

  return children;
}
