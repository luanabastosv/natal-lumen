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


def _mesmo_numero(a: str | None, b: str) -> bool:
    """Compara pelos 8 ultimos digitos: o ManyChat pode guardar com ou sem o 9."""
    da = "".join(c for c in (a or "") if c.isdigit())
    db = "".join(c for c in b if c.isdigit())
    return bool(da) and da[-8:] == db[-8:] and da[:4] == db[:4]


def _procurar_por_nome(cli: httpx.Client, convite: Convite) -> str | None:
    """O id de um contato que ja existe, achado pelo nome e conferido pelo numero.

    A API nao busca contato pelo numero do WhatsApp (findBySystemField so olha
    o telefone de SMS, testado em 05/12) e, quando o numero ja existe, a recusa
    do createSubscriber nao traz o id. Sobra a busca por nome, que e exata:
    tenta o nome que NOS gravamos ao criar (acha quem ja recebeu um convite) e
    depois o primeiro nome, que costuma ser o nome do perfil do WhatsApp.
    """
    partes = convite.nome_completo.split()
    nomes = [convite.nome_completo.strip()]
    if len(partes) > 2:
        nomes.append(f"{partes[0]} {partes[-1]}")
    if partes:
        nomes.append(partes[0])
    for nome in dict.fromkeys(n for n in nomes if n):
        r = cli.get("/fb/subscriber/findByName", params={"name": nome})
        if r.status_code != 200:
            continue
        for s in (r.json().get("data") or []):
            if _mesmo_numero(s.get("whatsapp_phone"), convite.telefone):
                return str(s["id"])
    return None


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

    existente = _procurar_por_nome(cli, convite)
    if existente:
        return existente
    raise ErroManyChat(
        "Esse numero ja e contato do ManyChat com outro nome, e a API nao deixa "
        "acha-lo. Mande este padrinho pelo BotConversa.",
        detalhe=r.text[:300],
    )


def enviar(convite: Convite, contato_id: str | None = None) -> str:
    """Prepara o contato e dispara a automacao do convite. Devolve o id do contato.

    Como no BotConversa, os campos sao gravados ANTES do disparo: o modelo le
    nl_nome e nl_dia na hora de sair, e um passo que falha impede o disparo.
    """
    if not configurado():
        raise ErroManyChat("O envio pelo ManyChat nao esta configurado no servidor.")

    try:
        with _cliente() as cli:
            # O id de um envio anterior pelo ManyChat poupa a busca: o contato
            # ja existe, e criar de novo seria recusado.
            contato_id = contato_id or _contato(cli, convite)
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
