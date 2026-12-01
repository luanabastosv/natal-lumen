"""Envio pelo WhatsApp Cloud API, da Meta.

Duas chamadas, nesta ordem:

  1. POST /{phone_number_id}/media     sobe o PNG  -> devolve um media_id
  2. POST /{phone_number_id}/messages  manda o template com aquele media_id

Por que template e nao texto livre: quando quem inicia a conversa e o negocio
— e e sempre o nosso caso, o padrinho nao escreveu primeiro — a Meta so
entrega mensagem em um modelo aprovado por ela antes. Texto livre so dentro
das 24h depois de o padrinho responder.

O media_id vale 30 dias no servidor da Meta, mas nao reaproveitamos: o cartao
e remontado a cada envio, entao uma correcao no nome da crianca aparece no
envio seguinte sem ninguem ter de limpar cache.
"""

from dataclasses import dataclass

import httpx2 as httpx

from app.config import config

GRAFO = "https://graph.facebook.com"


class ErroWhatsapp(Exception):
    """Falha de envio com mensagem ja em portugues, para subir ate a tela."""

    def __init__(self, mensagem: str, *, detalhe: str = "", codigo: int | None = None):
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.detalhe = detalhe
        self.codigo = codigo


@dataclass
class Enviado:
    mensagem_id: str
    telefone: str


def configurado() -> bool:
    return config.whatsapp_ligado


# DDDs que existem no Brasil. Numero com DDD fora daqui e erro de digitacao
# (ou estrangeiro sem o +), e mandar para ele seria mandar para ninguem.
DDDS = frozenset(
    [11, 12, 13, 14, 15, 16, 17, 18, 19, 21, 22, 24, 27, 28, 31, 32, 33, 34, 35, 37, 38,
     41, 42, 43, 44, 45, 46, 47, 48, 49, 51, 53, 54, 55, 61, 62, 63, 64, 65, 66, 67, 68,
     69, 71, 73, 74, 75, 77, 79, 81, 82, 83, 84, 85, 86, 87, 88, 89, 91, 92, 93, 94, 95,
     96, 97, 98, 99]
)


def telefone_e164(numero: str | None) -> str | None:
    """"(27) 99999-8888" -> "5527999998888". None se nao parece telefone.

    Cada um digita do seu jeito, e a base tem de tudo (contado em 30/11/2026):
    "85) 99982-7024", "+55 11 98117-3085", "085 99215400", "+1(501)244-8003",
    e ate dois numeros no mesmo campo. A regra:

      - dois numeros ("85 9999-0000 / 85 9888-0000"): vale o primeiro;
      - com "+" na frente, o numero ja vem com o codigo do pais: passa como esta
        (e o caso do estrangeiro, que nao pode ganhar um 55);
      - sem "+": zero da frente sai (o "0" do interurbano), e o resto tem de ser
        DDD + numero (10 ou 11 digitos) ou 55 + DDD + numero (12 ou 13), com um
        DDD que exista;
      - o que sobrar (12 digitos sem o 55, DDD 70...) e digitacao errada: None,
        para a tela pedir a correcao em vez de mandar para um numero errado.

    O celular antigo sem o 9 ("85 8873-6168") passa: o WhatsApp ainda encontra
    esses numeros.
    """
    texto = (numero or "").strip()
    for separador in ("/", " - ", ",", ";", " ou "):
        texto = texto.split(separador)[0].strip()

    so_digitos = "".join(c for c in texto if c.isdigit())
    if texto.startswith("+"):
        return so_digitos if 11 <= len(so_digitos) <= 15 else None

    so_digitos = so_digitos.lstrip("0")
    if len(so_digitos) in (10, 11):
        so_digitos = f"55{so_digitos}"
    if len(so_digitos) not in (12, 13) or not so_digitos.startswith("55"):
        return None
    if int(so_digitos[2:4]) not in DDDS:
        return None
    return so_digitos


def _url(caminho: str) -> str:
    return f"{GRAFO}/{config.whatsapp_versao_api}/{config.whatsapp_phone_number_id}/{caminho}"


def _cabecalhos() -> dict[str, str]:
    return {"Authorization": f"Bearer {config.whatsapp_token}"}


def _erro_da_meta(resposta: httpx.Response) -> ErroWhatsapp:
    """Traduz o erro estruturado da Meta em algo que o operador entenda."""
    try:
        corpo = resposta.json().get("error", {})
    except ValueError:
        corpo = {}

    codigo = corpo.get("code")
    mensagem = corpo.get("message") or f"Erro {resposta.status_code} no WhatsApp."
    detalhe = corpo.get("error_data", {}).get("details", "") or corpo.get("error_user_msg", "")

    # Os tres tropecos de sempre, ditos em portugues claro.
    if resposta.status_code in (401, 403):
        mensagem = "A Meta recusou as credenciais: confira o WHATSAPP_TOKEN."
    elif codigo == 132001:
        mensagem = (
            f"A Meta nao encontrou o template '{config.whatsapp_template}' "
            f"em {config.whatsapp_idioma}. Ele precisa estar APROVADO."
        )
    elif codigo == 131026:
        mensagem = "Este numero nao tem WhatsApp, ou nao pode receber mensagens."
    elif codigo == 131047:
        mensagem = "Fora da janela de 24h — so sai por template aprovado."

    return ErroWhatsapp(mensagem, detalhe=str(detalhe), codigo=codigo)


def _cliente() -> httpx.Client:
    """Isolado para o teste trocar o transporte sem tocar na rede."""
    return httpx.Client(timeout=config.whatsapp_timeout_s)


def subir_imagem(png: bytes, nome_arquivo: str, *, cliente: httpx.Client | None = None) -> str:
    """Sobe o PNG e devolve o media_id."""
    proprio = cliente is None
    cliente = cliente or _cliente()
    try:
        resposta = cliente.post(
            _url("media"),
            headers=_cabecalhos(),
            data={"messaging_product": "whatsapp", "type": "image/png"},
            files={"file": (nome_arquivo, png, "image/png")},
        )
        if resposta.status_code >= 400:
            raise _erro_da_meta(resposta)

        media_id = resposta.json().get("id")
        if not media_id:
            raise ErroWhatsapp("A Meta aceitou a imagem mas nao devolveu o id dela.")
        return media_id
    finally:
        if proprio:
            cliente.close()


def enviar_cartao(
    *,
    telefone: str,
    png: bytes,
    nome_arquivo: str,
    padrinho_nome: str,
    crianca_nome: str,
    cliente: httpx.Client | None = None,
) -> Enviado:
    """Sobe a arte e manda o template de agradecimento.

    O template precisa ter cabecalho de IMAGEM e dois {{1}} {{2}} no corpo,
    nesta ordem: nome do padrinho, nome da crianca.
    """
    if not configurado():
        raise ErroWhatsapp(
            "O envio pelo WhatsApp nao esta configurado "
            "(faltam WHATSAPP_TOKEN e WHATSAPP_PHONE_NUMBER_ID)."
        )

    if not telefone:
        raise ErroWhatsapp("Este padrinho nao tem WhatsApp cadastrado.")

    proprio = cliente is None
    cliente = cliente or _cliente()
    try:
        media_id = subir_imagem(png, nome_arquivo, cliente=cliente)

        corpo = {
            "messaging_product": "whatsapp",
            "to": telefone,
            "type": "template",
            "template": {
                "name": config.whatsapp_template,
                "language": {"code": config.whatsapp_idioma},
                "components": [
                    {
                        "type": "header",
                        "parameters": [{"type": "image", "image": {"id": media_id}}],
                    },
                    {
                        "type": "body",
                        "parameters": [
                            {"type": "text", "text": padrinho_nome},
                            {"type": "text", "text": crianca_nome},
                        ],
                    },
                ],
            },
        }

        resposta = cliente.post(_url("messages"), headers=_cabecalhos(), json=corpo)
        if resposta.status_code >= 400:
            raise _erro_da_meta(resposta)

        dados = resposta.json()
        mensagens = dados.get("messages") or []
        if not mensagens:
            raise ErroWhatsapp("A Meta respondeu sem o id da mensagem.")

        return Enviado(mensagem_id=mensagens[0].get("id", ""), telefone=telefone)
    finally:
        if proprio:
            cliente.close()
