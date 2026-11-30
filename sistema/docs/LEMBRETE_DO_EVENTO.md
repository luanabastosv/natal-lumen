# Lembrete do evento

Na semana do evento, cada padrinho recebe uma mensagem lembrando o dia e
convidando para estar lá, com **os cartões que as crianças dele escreveram**.
Hoje isso é feito à mão: padrinho por padrinho, caçando o cartão de cada
criança. O sistema já sabe o caminho inteiro —
padrinho → apadrinhamento → criança → cartão do mesmo tipo — e monta a lista
sozinho.

Onde fica: **Padrinhos → "Ir para envio de cartões"**
(`/acesso/padrinhos/envio-de-cartoes`).

---

## Uma mensagem por dia do evento

**A regra que organiza tudo:** o lembrete é um convite para **um dia**. Cada
criança vai a um dia só (o da instituição dela), então:

- quem apadrinhou crianças de **um dia** recebe **uma** mensagem;
- quem apadrinhou crianças de **dois dias** recebe **duas** — uma para cada
  dia, cada uma levando **só os cartões das crianças daquele dia**.

Por isso a tela é separada por abas de dia, e o mesmo padrinho pode aparecer
nas duas. A etiqueta **"recebe 2 mensagens"** marca quem está nesse caso.

O texto da mensagem diz de que dia ela fala e explica por que pode chegar
outra — é o que faz o padrinho que recebe duas entender que os cartões de uma
são de um dia e os da outra, do outro.

## Quem fica pronto

Cada padrinho, em cada dia, cai numa de três situações:

| Situação | Quando | Sai? |
| --- | --- | --- |
| **Pronto** | Todos os cartões das crianças dele naquele dia já subiram, e o WhatsApp cadastrado tem cara de telefone | Sim |
| **Sem WhatsApp** | Os cartões estão todos aqui, mas falta o número (ou ele não serve) | Não — corrigir na ficha do padrinho |
| **Em progresso** | Ainda falta cartão subir. A tela mostra **"faltam X de Y"** e o cartão que falta aparece tracejado, com o código da criança | Não — espera os cartões |

**O lembrete só sai completo.** Mandar com dois cartões e depois o terceiro
sozinho seria pior que esperar.

Quem entra na conta:

- **só apadrinhamento pago.** Promessa não recebe cartão — a mesma regra do
  agradecimento (`servicos/apadrinhamento.py`);
- **só criança que não desistiu.** O convite é para vê-la no evento; o cartão
  de quem não vai não entra, e também não segura o envio dos outros;
- **cesta e festa da mesma criança são dois cartões.** A criança escreve um
  para cada padrinho; quem deu os dois recebe os dois.

A criança cuja instituição ainda **não tem dia** cai numa aba à parte,
"Sem dia definido". O lembrete dela não sai até o dia ser definido em
Instituições.

O filtro de instituição mostra o padrinho **inteiro** quando ele tem ao menos
uma criança daquela instituição: o lembrete dele é um só, e mostrar metade dos
cartões enganaria sobre o que vai sair.

## Quem acessa

**Só a coordenação geral do evento** (o perfil "Coordenação") e a
administração geral — desde 08/10/2026, nem a coordenação da captação. O
lembrete sai em nome do evento para todos os padrinhos, e quem decide quando e
o que vai é quem responde pelo evento inteiro.

Isso também resolve a outra pergunta: o comissário só vê as próprias crianças,
e um padrinho recebe crianças de vários comissários. Visto por ele, o padrinho
pareceria pronto com metade dos cartões. A coordenação enxerga a edição
inteira. A trava é do backend (`routers/lembretes.py`), não só do botão.

## A mensagem

Sai do **número do apadrinhamento online**, que está no **BotConversa** (API
oficial da Meta). É o modelo **"Convite Padrinhos 2026"** (categoria
Utilidade), na voz da criança:

> Querido(a) **{nl_nome}**, meu padrinho de Natal! ✨❤️
>
> **Fiz um cartão especial para você!** Toque no botão aqui embaixo para abrir 🎁
>
> Obrigado por me apadrinhar! Vem me conhecer, buscar o seu presente e viver
> comigo esse encontro com Jesus nos que mais precisam?
>
> 📅 **{nl_dia}**
> 🕗 8h às 16h
> 📍 Colégio Christus, Barão de Studart (Rua Silva Paulet, 1655)
>
> Seu afilhado(a) de Natal ❤️
>
> *Natal Lumen 2026* · [ Abrir meu cartão! ]

Quando o padrinho toca no botão, chega **uma imagem com os cartões das
crianças dele naquele dia** e depois "Te espero lá! 🥰". O texto pode chegar
antes da imagem, e a Luana decidiu deixar assim.

## Como o envio funciona

No BotConversa (montado em 30/11/2026):

- **Campos do Usuário:** `nl_nome` (o primeiro nome do NOSSO cadastro, nunca o
  do perfil do WhatsApp), `nl_dia` ("Sábado, 5 de dezembro"), `nl_cartao` (o
  link da imagem) e `nl_id` (o id do próprio contato).
- **Fluxo "Convite Padrinhos 2026":** o modelo, depois o botão "Abrir meu
  cartão!", depois um bloco Integração (webhook POST para
  `https://backend.botconversa.com.br/api/v1/webhook/subscriber/{nl_id}/send_message/`,
  com o cabeçalho `API-KEY` e o corpo `{"type": "file", "value": "{nl_cartao}"}`),
  depois o texto. O "Testar Requisição" do editor roda sem contato e deixa as
  variáveis vazias, então teste rodando o fluxo de verdade.

No sistema (`routers/lembretes.py`, `servicos/botconversa.py`,
`servicos/convite.py`): para cada padrinho pronto, ele acha ou cria o contato
pelo telefone, grava os quatro campos e dispara o fluxo. A imagem é montada na
hora, servida em `/lembretes/convite/{padrinho}-{dia}-{assinatura}.jpg`. O
link não tem sessão, porque é o BotConversa que baixa, e só abre com a
assinatura certa. Cada tentativa fica em `envios_lembrete`; quem já recebeu
não recebe de novo.

Na tela: **"Enviar aos N prontos"** (só na produção, porque a base do
computador de testes é uma cópia com os telefones reais) e, no menu de cada
padrinho, **"Ver imagem dos cartões"** e **"Enviar teste para mim"**, que manda
o convite daquele padrinho para o seu número, sem marcar nada.

Configuração no `.env`: `BOTCONVERSA_API_KEY`, `BOTCONVERSA_FLUXO_CONVITE`
(9424290) e `BOTCONVERSA_CAMPO_NOME`, `_DIA`, `_CARTAO` e `_ID` (os ids dos
campos, que a API lista em `/custom_fields/`).
