"""O BotConversa, por onde sai o convite do evento ("Convite - Padrinhos").

O numero do apadrinhamento online esta no BotConversa, ligado a API oficial
da Meta. O convite e um modelo aprovado pela Meta dentro de um FLUXO do
BotConversa ("Convite Padrinhos 2026"), e o fluxo le o que muda de padrinho
para padrinho em campos do contato:

  nl_nome    primeiro nome do padrinho, do NOSSO cadastro (o nome do perfil
             do WhatsApp pode ser apelido, emoji ou o proprio numero)
  nl_dia     "Sábado, 5 de dezembro"
  nl_cartao  link da imagem com os cartoes (rota publica em routers/lembretes.py)
  nl_id      o id do proprio contato: o bloco Integracao do fluxo precisa dele
             na URL para mandar a imagem, e nao ha campo de sistema com o id

Para cada padrinho: acha (ou cria) o contato pelo telefone, grava os quatro
campos e dispara o fluxo. Quando o padrinho toca em "Abrir meu cartao!", o
fluxo chama a API do BotConversa com o nl_cartao e a imagem chega. Isso tudo
foi montado e testado com a Luana em 30/11/2026 (docs/LEMBRETE_DO_EVENTO.md).

A API: https://backend.botconversa.com.br/swagger/ , cabecalho API-KEY.
"""

from dataclasses import dataclass

import httpx2 as httpx

from app.config import config

BASE = "https://backend.botconversa.com.br/api/v1/webhook"


class ErroBotConversa(Exception):
    """Falha com mensagem ja em portugues, para subir ate a tela."""

    def __init__(self, mensagem: str, *, detalhe: str = ""):
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.detalhe = detalhe


@dataclass
class Convite:
    telefone: str  # so digitos, com 55
    nome_completo: str
    primeiro_nome: str
    dia: str
    link_cartao: str


def configurado() -> bool:
    return config.botconversa_ligado


def _cliente() -> httpx.Client:
    return httpx.Client(
        base_url=BASE,
        headers={"API-KEY": config.botconversa_api_key},
        timeout=config.botconversa_timeout_s,
    )


def _falha(resposta: httpx.Response, o_que: str) -> ErroBotConversa:
    corpo = resposta.text[:300]
    if resposta.status_code in (401, 403):
        return ErroBotConversa(
            "O BotConversa recusou a chave da API. Confira BOTCONVERSA_API_KEY.", detalhe=corpo
        )
    return ErroBotConversa(
        f"O BotConversa nao conseguiu {o_que} (erro {resposta.status_code}).", detalhe=corpo
    )


def _contato(cli: httpx.Client, convite: Convite) -> str:
    """O id do contato no BotConversa, criando-o se o numero ainda nao existe.

    A busca acha o contato com ou sem o 9 do celular: o BotConversa guarda
    "+558597878686", e "5585997878686" encontra o mesmo (testado em 30/11).
    """
    r = cli.get(f"/subscriber/get_by_phone/{convite.telefone}/")
    if r.status_code == 200:
        return str(r.json()["id"])
    if r.status_code != 404:
        raise _falha(r, "procurar o contato")

    partes = convite.nome_completo.split()
    r = cli.post(
        "/subscriber/",
        json={
            "phone": f"+{convite.telefone}",
            "first_name": partes[0] if partes else convite.primeiro_nome,
            # Obrigatorio na API. Quem foi cadastrado so com o primeiro nome
            # fica com um ponto, que nao aparece em mensagem nenhuma.
            "last_name": " ".join(partes[1:]) or ".",
            "has_opt_in_whatsapp": True,
        },
    )
    if r.status_code not in (200, 201):
        raise _falha(r, "cadastrar o contato")
    return str(r.json()["id"])


def _gravar(cli: httpx.Client, contato_id: str, campo_id: int, valor: str) -> None:
    r = cli.post(f"/subscriber/{contato_id}/custom_fields/{campo_id}/", json={"value": valor})
    if r.status_code != 200:
        raise _falha(r, "preencher os campos do contato")


def enviar(convite: Convite) -> str:
    """Prepara o contato e dispara o fluxo do convite. Devolve o id do contato.

    A ordem importa: os campos sao gravados ANTES do disparo, porque o modelo
    le nl_nome e nl_dia na hora de sair. Se qualquer passo falhar, o fluxo nao
    e disparado, e o padrinho nao recebe um convite pela metade.
    """
    if not configurado():
        raise ErroBotConversa("O envio pelo BotConversa nao esta configurado no servidor.")

    try:
        with _cliente() as cli:
            contato_id = _contato(cli, convite)
            _gravar(cli, contato_id, config.botconversa_campo_nome, convite.primeiro_nome)
            _gravar(cli, contato_id, config.botconversa_campo_dia, convite.dia)
            _gravar(cli, contato_id, config.botconversa_campo_cartao, convite.link_cartao)
            _gravar(cli, contato_id, config.botconversa_campo_id, contato_id)

            r = cli.post(
                f"/subscriber/{contato_id}/send_flow/",
                json={"flow": config.botconversa_fluxo_convite},
            )
            if r.status_code != 200:
                raise _falha(r, "disparar o convite")
            return contato_id
    except httpx.HTTPError as e:
        raise ErroBotConversa(
            "Sem resposta do BotConversa. Tente de novo em instantes.", detalhe=str(e)
        ) from e
