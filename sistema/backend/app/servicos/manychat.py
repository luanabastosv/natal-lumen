"""O ManyChat, o segundo numero por onde sai o convite do evento.

O BotConversa (servicos/botconversa.py) manda ate 250 conversas novas por dia;
o numero do ManyChat ("Lumen Ser Feliz", +55 85 9124-0810) tem cota propria,
e a tela de envio deixa escolher por onde cada leva sai. Montado em 05/12/2026,
na madrugada do primeiro dia do evento.

Igual ao BotConversa: o convite e um modelo aprovado pela Meta
("sponsor_invite_nl2026") no comeco de uma automacao do ManyChat, e o modelo
le o que muda de padrinho para padrinho em campos do contato:

  nl_nome    primeiro nome do padrinho, do nosso cadastro
  nl_dia     "Domingo, 6 de dezembro"
  nl_cartao  link da imagem com os cartoes (rota publica em routers/lembretes.py)

Diferente do BotConversa, nao ha campo com o id do contato: o ManyChat ja tem
o "Contact Id" como campo de sistema, e e ele que a automacao usa quando o
padrinho toca no botao e a imagem e mandada pela API.

A API: https://api.manychat.com/swagger , cabecalho Authorization: Bearer.
"""

import httpx2 as httpx

from app.config import config
from app.servicos.botconversa import Convite, ErroBotConversa

BASE = "https://api.manychat.com"


class ErroManyChat(ErroBotConversa):
    """Mesmo contrato do erro do BotConversa: a rota trata os dois juntos."""


def configurado() -> bool:
    return config.manychat_ligado


def _cliente() -> httpx.Client:
    return httpx.Client(
        base_url=BASE,
        headers={"Authorization": f"Bearer {config.manychat_api_key}"},
        timeout=config.manychat_timeout_s,
    )


def _resposta(r: httpx.Response, o_que: str) -> dict:
    """O corpo de uma resposta boa; ErroManyChat em portugues se nao for."""
    corpo = r.text[:300]
    if r.status_code in (401, 403):
        raise ErroManyChat(
            "O ManyChat recusou a chave da API. Confira MANYCHAT_API_KEY.", detalhe=corpo
        )
    try:
        dados = r.json()
    except ValueError:
        dados = {}
    if r.status_code != 200 or dados.get("status") != "success":
        raise ErroManyChat(
            f"O ManyChat nao conseguiu {o_que} (erro {r.status_code}).", detalhe=corpo
        )
    return dados


def _id_existente(dados: dict) -> str | None:
    """O id do contato, quando o ManyChat recusa a criacao por ja existir.

    A busca por telefone da API (findBySystemField) so olha o telefone de SMS,
    nao o do WhatsApp: testado em 05/12 com contatos de WhatsApp que existem e
    nao foram achados. Entao o caminho e tentar criar e, se ja existir, ler o
    id que vier na recusa.
    """
    def procurar(no):
        if isinstance(no, dict):
            for chave in ("subscriber_id", "id"):
                valor = no.get(chave)
                if isinstance(valor, (int, str)) and str(valor).isdigit():
                    return str(valor)
            for v in no.values():
                achado = procurar(v)
                if achado:
                    return achado
        elif isinstance(no, list):
            for v in no:
                achado = procurar(v)
                if achado:
                    return achado
        return None

    return procurar(dados.get("details") or dados.get("data"))


def _contato(cli: httpx.Client, convite: Convite) -> str:
    partes = convite.nome_completo.split()
    r = cli.post(
        "/fb/subscriber/createSubscriber",
        json={
            "first_name": partes[0] if partes else convite.primeiro_nome,
            "last_name": " ".join(partes[1:]) or ".",
            "whatsapp_phone": f"+{convite.telefone}",
        },
    )
    if r.status_code in (401, 403):
        _resposta(r, "cadastrar o contato")
    try:
        dados = r.json()
    except ValueError:
        dados = {}
    if r.status_code == 200 and dados.get("status") == "success":
        return str(dados["data"]["id"])

    existente = _id_existente(dados)
    if existente:
        return existente
    raise ErroManyChat(
        f"O ManyChat nao aceitou o contato (erro {r.status_code}). "
        "Se o padrinho ja conversou com esse numero, mande pelo BotConversa.",
        detalhe=r.text[:300],
    )


def enviar(convite: Convite) -> str:
    """Prepara o contato e dispara a automacao do convite. Devolve o id do contato.

    Como no BotConversa, os campos sao gravados ANTES do disparo: o modelo le
    nl_nome e nl_dia na hora de sair, e um passo que falha impede o disparo.
    """
    if not configurado():
        raise ErroManyChat("O envio pelo ManyChat nao esta configurado no servidor.")

    try:
        with _cliente() as cli:
            contato_id = _contato(cli, convite)
            _resposta(
                cli.post(
                    "/fb/subscriber/setCustomFields",
                    json={
                        "subscriber_id": int(contato_id),
                        "fields": [
                            {"field_id": config.manychat_campo_nome, "field_value": convite.primeiro_nome},
                            {"field_id": config.manychat_campo_dia, "field_value": convite.dia},
                            {"field_id": config.manychat_campo_cartao, "field_value": convite.link_cartao},
                        ],
                    },
                ),
                "preencher os campos do contato",
            )
            _resposta(
                cli.post(
                    "/fb/sending/sendFlow",
                    json={"subscriber_id": int(contato_id), "flow_ns": config.manychat_fluxo_convite},
                ),
                "disparar o convite",
            )
            return contato_id
    except httpx.HTTPError as e:
        raise ErroManyChat(
            "Sem resposta do ManyChat. Tente de novo em instantes.", detalhe=str(e)
        ) from e
