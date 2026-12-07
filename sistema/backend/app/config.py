"""Configuracao lida do .env (nada de valores sensiveis no codigo)."""

from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Tres ambientes, nesta ordem de rigor:
#   desenvolvimento  seu computador. HTTP em localhost, CORS para o Vite,
#                    /docs aberta, link de redefinir senha volta na resposta.
#   homologacao      servidor de teste. HTTPS de verdade, CORS desligado,
#                    /docs aberta (e util para testar), dados anonimizados.
#   producao         o que vale. HTTPS, sem CORS, sem /docs, sem atalho nenhum.
AMBIENTES = ("desenvolvimento", "homologacao", "producao")

BASE_DIR = Path(__file__).resolve().parent.parent


class Config(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- Base de dados ---
    database_url: str

    # --- Estrelinha (conector MCP do Claude, ver docs/ESTRELINHA.md) ---
    # Vazios = rota /estrelinha/mcp desligada (404). A URL e a da usuaria
    # `estrelinha` do Postgres, que so le as views do schema estrelinha.
    estrelinha_database_url: str = ""
    estrelinha_token: str = ""
    # Lojinha no Shopify, lida pela Estrelinha (so leitura). Vazios = a
    # Estrelinha nem oferece as ferramentas da loja. SHOPIFY_LOJA e o
    # subdominio, sem .myshopify.com. Id e segredo vem do app criado no
    # Dev Dashboard do Shopify (passo a passo em docs/ESTRELINHA.md).
    shopify_loja: str = ""
    shopify_client_id: str = ""
    shopify_client_secret: str = ""
    # O Shopify aposenta versoes da API a cada ano: da para subir sem codigo.
    shopify_versao_api: str = "2026-10"
    shopify_timeout_s: float = 20.0

    # --- Arquivos enviados ---
    # Fica fora das pastas publicas do frontend: nada aqui e servido diretamente,
    # so por rota autenticada que confere permissao e edicao.
    arquivos_dir: Path = Path("../arquivos")

    # --- Sessao e seguranca ---
    jwt_secret: str
    jwt_algoritmo: str = "HS256"
    # Sessao curta de proposito. Quem esta usando o sistema nao percebe: o
    # token e renovado sozinho quando falta pouco (ver renovar_faltando_minutos).
    sessao_horas: int = 4
    renovar_faltando_minutos: int = 60
    # Teto da sessao, mesmo em uso: passado isso desde o login, ela nao e mais
    # renovada e a pessoa entra de novo. Uma semana cobre a semana do evento.
    sessao_max_horas: int = 168
    token_primeiro_acesso_horas: int = 72
    max_tentativas_falhas: int = 5
    bloqueio_minutos: int = 15

    cookie_nome: str = "nl_sessao"
    # Cookie legivel pelo frontend, com o token CSRF (o da sessao e httpOnly).
    cookie_csrf: str = "nl_csrf"
    cookie_path: str = "/acesso"

    # --- Uploads ---
    # A aplicacao le o arquivo inteiro na memoria (foto do cartao, planilha
    # para a importacao). Sem teto, um arquivo gigante derruba o servidor —
    # e nao da para confiar so no limite do nginx.
    max_upload_mb: int = 15

    # --- WhatsApp Cloud API (Meta) ---
    # Vazio = desligado: o sistema segue oferecendo o download manual do
    # cartao e a rota de envio responde dizendo o que falta configurar.
    whatsapp_token: str = ""
    whatsapp_phone_number_id: str = ""
    # Nome do template APROVADO na Meta. Mensagem iniciada pelo negocio so
    # sai por template aprovado — texto livre a Meta recusa.
    whatsapp_template: str = "cartao_agradecimento"
    whatsapp_idioma: str = "pt_BR"
    # A Meta aposenta versoes da Graph API: da para subir sem mexer no codigo.
    whatsapp_versao_api: str = "v21.0"
    whatsapp_timeout_s: float = 30.0

    # O WhatsApp do Apadrinhamento On-line, so digitos com DDI. E para onde o
    # "Quero ajudar mais!" da pagina das fotos leva o visitante. E o numero
    # publico da campanha, por isso ja vem aqui; WHATSAPP_COORDENACAO no .env
    # troca. Vazio = a pagina pula o convite e entrega as fotos direto.
    whatsapp_coordenacao: str = "558591722385"

    # --- Google Drive (comprovantes de pagamento) ---
    # Caminho do JSON da conta de servico, ou o JSON inteiro colado aqui.
    drive_credenciais: str = ""
    # Id da pasta DENTRO de um Drive Compartilhado. Pasta do "Meu Drive" nao
    # serve: la o arquivo fica sendo propriedade da conta de servico, que nao
    # tem cota, e o upload morre com storageQuotaExceeded.
    drive_pasta_id: str = ""
    drive_timeout_s: float = 60.0

    # --- Mercado Pago (link de pagamento no cartao) ---
    # Vazio = desligado: a opcao "Cartao (link)" nao aparece no apadrinhar e a
    # rota responde dizendo o que falta. Passo a passo: docs/MERCADO_PAGO.md
    mercadopago_access_token: str = ""
    # "Assinatura secreta" dos Webhooks no painel do Mercado Pago. Com ela, um
    # aviso com assinatura errada e recusado. Sem ela o aviso ainda e seguro:
    # o sistema nunca acredita no corpo, so no que a API do Mercado Pago
    # responde quando perguntada com o nosso token.
    mercadopago_segredo_webhook: str = ""
    # Por quanto tempo o link vale, em minutos. Enquanto vale, a crianca fica
    # reservada para o padrinho; vencido sem pagamento, ela volta a ficar
    # livre. Curto de proposito (decisao de 07/11/2026): o link e mandado com
    # o padrinho na conversa, e uma reserva longa prendia a crianca que outro
    # comissario podia estar oferecendo.
    mercadopago_link_minutos: int = 30
    # Teto de parcelas no cartao. 0 = o que estiver configurado na conta.
    mercadopago_parcelas_max: int = 0
    mercadopago_timeout_s: float = 20.0
    # Endereco publico do sistema, sem barra no fim (https://acesso.natallumen.com).
    # E para onde o Mercado Pago manda o aviso de pagamento. Vazio no seu
    # computador: o Mercado Pago nao alcanca localhost, e o pagamento e
    # conferido pelo botao "Conferir pagamento" (ou sozinho, pela tela).
    url_publica: str = ""

    # --- BotConversa (convite do evento) ---
    # O numero do apadrinhamento online esta no BotConversa, na API oficial da
    # Meta. O convite da semana do evento sai por ele: o sistema preenche os
    # campos do contato e dispara o fluxo. Vazio = o botao de envio fica
    # desligado. Passo a passo: docs/LEMBRETE_DO_EVENTO.md
    botconversa_api_key: str = ""
    botconversa_fluxo_convite: int = 0
    # Ids dos campos personalizados (Configuracoes -> Campos -> Campos do
    # Usuario). O fluxo le cada um pelo nome; aqui vai o id, que e o que a API
    # pede para gravar.
    botconversa_campo_nome: int = 0
    botconversa_campo_dia: int = 0
    botconversa_campo_cartao: int = 0
    botconversa_campo_id: int = 0
    botconversa_timeout_s: float = 20.0

    # --- ManyChat (segundo numero do convite, com cota propria) ---
    # Vazio = a opcao "ManyChat" fica desligada na tela de envio. Os ids dos
    # campos sao os de Configuracoes -> Campos (o ManyChat os mostra como
    # cuf_NNN); o fluxo e o "flow_ns" da automacao, que aparece na URL dela.
    manychat_api_key: str = ""
    manychat_fluxo_convite: str = ""
    manychat_campo_nome: int = 15229671
    manychat_campo_dia: int = 15229672
    manychat_campo_cartao: int = 15229673
    manychat_timeout_s: float = 20.0

    # --- Check-in ---
    # Liga o check-in em qualquer dia, para TODO perfil que faz check-in (o
    # monitor incluido): e para ver e ajustar a tela antes do evento. Liga-se
    # no .env de quem testa, e desliga-se apagando a linha. Na producao nao
    # vale nunca — ver `checkin_liberado`.
    checkin_sempre_aberto: bool = False
    # O checkout (a volta para casa) abre no dia do evento a partir desta hora,
    # no fuso do evento. A administracao geral e o `checkin_sempre_aberto`
    # passam por cima, como no check-in.
    checkout_abre_as: str = "15:30"

    # --- Credenciamento (o QR Code da entrada, /acesso/c/) ---
    # Fechado fora do evento: a pagina e publica e o codigo esta impresso, e
    # nao ha por que gravar check-in de quem le o QR depois. Fechado, a pagina
    # diz que o credenciamento acabou e o envio e recusado (410). A pagina das
    # fotos (/acesso/f/) nao depende disto. Para o proximo evento:
    # CREDENCIAMENTO_ABERTO=true no .env do servidor e reiniciar a API.
    credenciamento_aberto: bool = False

    # --- Publicacao ---
    ambiente: str = "desenvolvimento"
    root_path: str = "/acesso/api"

    @property
    def whatsapp_ligado(self) -> bool:
        """So envia se as duas credenciais estiverem preenchidas."""
        return bool(self.whatsapp_token and self.whatsapp_phone_number_id)

    @property
    def botconversa_ligado(self) -> bool:
        """Tem tudo o que o convite precisa para sair pelo BotConversa."""
        return bool(
            self.botconversa_api_key
            and self.botconversa_fluxo_convite
            and self.botconversa_campo_nome
            and self.botconversa_campo_dia
            and self.botconversa_campo_cartao
            and self.botconversa_campo_id
        )

    @property
    def manychat_ligado(self) -> bool:
        return bool(
            self.manychat_api_key
            and self.manychat_fluxo_convite
            and self.manychat_campo_nome
            and self.manychat_campo_dia
            and self.manychat_campo_cartao
        )

    @property
    def checkin_liberado(self) -> bool:
        """O check-in aberto em qualquer dia, para todos. Nunca na producao:
        la um toque fora do dia gravaria presenca de verdade."""
        return self.checkin_sempre_aberto and self.ambiente != "producao"

    @property
    def shopify_ligado(self) -> bool:
        return bool(
            self.shopify_loja.strip()
            and self.shopify_client_id.strip()
            and self.shopify_client_secret.strip()
        )

    @property
    def mercadopago_ligado(self) -> bool:
        return bool(self.mercadopago_access_token.strip())

    @property
    def drive_ligado(self) -> bool:
        """So sobe para o Drive com credencial E pasta de destino."""
        return bool(self.drive_credenciais and self.drive_pasta_id)

    @field_validator("ambiente")
    @classmethod
    def _ambiente_conhecido(cls, valor: str) -> str:
        """Recusa valor desconhecido em vez de cair no modo mais frouxo.

        Sem isto, um `AMBIENTE=prod` ou `AMBIENTE=produção` (com cedilha) nao
        casaria com nada, `em_producao` daria False, e o servidor subiria com
        cookie sem Secure e /docs aberta — em silencio, parecendo bem.
        """
        limpo = valor.strip().lower()
        if limpo not in AMBIENTES:
            raise ValueError(
                f"AMBIENTE={valor!r} nao existe. Use um de: {', '.join(AMBIENTES)}."
            )
        return limpo

    @property
    def em_producao(self) -> bool:
        return self.ambiente == "producao"

    @property
    def em_servidor(self) -> bool:
        """Homologacao e producao: os dois atendem por HTTPS, num dominio."""
        return self.ambiente in ("homologacao", "producao")

    @property
    def mostra_link_de_senha(self) -> bool:
        """So no seu computador.

        Em desenvolvimento nao ha servidor de email, entao o link de definir
        senha volta na propria resposta. Num servidor isso seria tomada de
        conta por quem souber um email — inclusive em homologacao, que tem
        dominio publico.
        """
        return self.ambiente == "desenvolvimento"

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def cookie_secure(self) -> bool:
        """Secure exige HTTPS, o que quebraria o desenvolvimento em localhost."""
        return self.em_servidor

    @property
    def origens_permitidas(self) -> list[str]:
        """No servidor o frontend vem do mesmo dominio: nao precisa de CORS."""
        if self.em_servidor:
            return []
        return ["http://localhost:5173", "http://127.0.0.1:5173"]

    @property
    def caminho_arquivos(self) -> Path:
        """arquivos_dir resolvido a partir da pasta do backend."""
        caminho = self.arquivos_dir
        if not caminho.is_absolute():
            caminho = (BASE_DIR / caminho).resolve()
        return caminho


@lru_cache
def obter_config() -> Config:
    """Cache para o .env ser lido uma unica vez."""
    return Config()  # type: ignore[call-arg]


config = obter_config()
