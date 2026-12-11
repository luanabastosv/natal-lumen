# Estrelinha ⭐ — perguntar ao Claude sobre os dados do Natal Lumen

A Estrelinha é um **conector do Claude** (um servidor MCP dentro da própria
API). Quem tem o link pergunta em português — "quantos apadrinhamentos a gente
teve ontem?", "quantos padrinhos apadrinharam crianças de 10 anos?" — e o
Claude escreve o SQL, consulta o banco **ao vivo** e responde.

Ela também lê a **lojinha no Shopify** (vendas, pedidos, produtos e
estoque), sem que a coordenação precise de conta no Shopify: as credenciais
ficam só no servidor.

```
Claude ──POST──▶ acesso.natallumen.com/acesso/api/estrelinha/mcp?key=TOKEN
                 └─ app/routers/estrelinha.py
                    ├─ usuária `estrelinha` do Postgres (só SELECT)
                    │  └─ views do schema `estrelinha` (app/servicos/estrelinha_views.py)
                    └─ app/servicos/shopify.py  (ferramenta `consultar_loja`)
                       └─ Admin API do Shopify, app com escopos só de leitura
```

## O que ela vê, e o que não vê

Desde 15/11/2026 (migration `a3f9d27c6e18`), ela vê **todos os dados do
evento**: crianças com nome, padrinhos com contato, observações, pagamentos,
cartões, kits, usuários e o log. A decisão foi da coordenação, porque só
quem já vê tudo no sistema usa a Estrelinha.

Ficam de fora só as credenciais: `usuarios.senha_hash`, tentativas de login e
bloqueio, `tokens_acesso` e `sessoes_revogadas`.

Desde 05/12/2026 (migration `c8d1e5f3a720`) a regra é **ela sabe tudo o que
está no sistema**: a lista de tabelas não é mais escrita à mão. Toda tabela
do `public` vira view, menos as de credencial (`app/servicos/estrelinha_views.py`).
O Postgres congela as colunas de uma view quando ela é criada, então o
`alembic/env.py` refaz as views ao fim de todo `alembic upgrade` que aplicou
migration: tabela ou coluna nova entra sozinha no próximo deploy. Credencial
nova (senha, token, chave) precisa entrar em `TABELAS_DE_FORA` ou
`COLUNAS_DE_FORA` na mesma migration que a cria.

## Segurança, em camadas

1. **Token:** sem `ESTRELINHA_TOKEN` no `.env`, a rota nem existe (404). Com
   ele, quem não manda o token certo leva 401. Para cortar o acesso de todo
   mundo, troque o token e reinicie a API.
2. **Usuária própria:** `estrelinha` só tem `SELECT` nas views. Escrever, ou
   ler a tabela real (onde está a senha), dá `permission denied` no Postgres.
3. **Transação só de leitura**, 15 s no máximo por consulta e 500 linhas por
   resposta.

`python -m tests.test_estrelinha` tenta ler o hash da senha e os tokens,
inserir, apagar por `WITH`, mandar duas consultas e travar o banco —
tudo tem de ser barrado.

---

## Ligar no servidor (uma vez)

### 1. Criar a usuária `estrelinha`

```bash
ssh acesso.natallumen.com
sudo -u postgres psql -d natal_lumen
```

```sql
create role estrelinha with login password 'SENHA_FORTE_AQUI';
alter role estrelinha set default_transaction_read_only = on;
alter role estrelinha set statement_timeout = '15s';
grant connect on database natal_lumen to estrelinha;
create schema if not exists estrelinha authorization natal_lumen;
grant usage on schema estrelinha to estrelinha;
grant select on all tables in schema estrelinha to estrelinha;
alter default privileges for role natal_lumen in schema estrelinha
  grant select on tables to estrelinha;
```

Gere a senha com `openssl rand -hex 24` (o servidor não tem `python3`).

### 2. Colocar no `.env` do servidor

Em `/var/www/natal-lumen/sistema/backend/.env`:

```
ESTRELINHA_DATABASE_URL=postgresql+psycopg://estrelinha:SENHA_FORTE_AQUI@localhost:5432/natal_lumen
ESTRELINHA_TOKEN=<openssl rand -hex 32>
```

### 3. Publicar

Pelo `/subir` de sempre. A migration cria as views, e o reinício da API lê o
`.env` novo. Para conferir de fora:

```bash
curl -s -X POST "https://acesso.natallumen.com/acesso/api/estrelinha/mcp?key=TOKEN" \
  -H "content-type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
```

Tem de voltar a lista com `ver_estrutura` e `consultar`.

---

## Ligar a lojinha do Shopify (uma vez)

Sem as três linhas `SHOPIFY_*` no `.env`, a Estrelinha continua igual e
nem oferece a ferramenta da loja.

Desde 1º/01/2026 o Shopify não deixa mais criar app em *Configurações →
Apps → Desenvolver apps*. O app agora nasce no **Dev Dashboard**, e o sistema
troca o id e o segredo dele por um token de 24 h sozinho, sempre que precisa.

### 1. Criar o app no Dev Dashboard

1. No admin da loja, clique no nome da loja (canto de cima) → **Dev
   Dashboard**. Ou abra https://dev.shopify.com/dashboard com a mesma conta
   dona da loja. O app e a loja têm de estar na **mesma organização**.
2. **Create app** → nome `Estrelinha`.
3. Na versão do app, em **Access → Scopes**, marque só leitura:
   `read_orders`, `read_products`, `read_reports` (e `read_inventory`, se
   quiser estoque). Nada de `write_`.
4. **Release** a versão.
5. Em **Home** do app → **Install app** → escolha a loja do Natal Lumen →
   **Install**.
6. Em **Settings** do app, copie o **Client ID** e o **Client secret**.

### 2. Colocar no `.env` do servidor

Em `/var/www/natal-lumen/sistema/backend/.env`:

```
SHOPIFY_LOJA=SUBDOMINIO           # o xxx de xxx.myshopify.com
SHOPIFY_CLIENT_ID=...
SHOPIFY_CLIENT_SECRET=...
```

O subdomínio aparece em *Configurações → Domínios* (o endereço
`.myshopify.com`), mesmo que a loja use domínio próprio.

### 3. Reiniciar e conferir

```bash
sudo systemctl restart natal-lumen-api
```

O `tools/list` do curl da seção anterior passa a trazer também
`consultar_loja`. No Claude, desconecte e conecte a Estrelinha de novo (ou
abra uma conversa nova) para ela aparecer, e pergunte: "Estrelinha, quanto a
lojinha vendeu nos últimos 7 dias?"

### O que ela consegue, e os limites

- **Totais e rankings** (faturamento, unidades por produto, vendas por dia)
  vêm do **ShopifyQL**, que cobre todo o histórico.
- **Pedidos um a um** só alcançam os **últimos 60 dias**: é o limite do
  Shopify para apps sem `read_all_orders`, e o Dev Dashboard ainda não deixa
  pedir esse escopo.
- **Se aparecer `ACCESS_DENIED`** em pedidos ou no ShopifyQL, o Shopify está
  segurando os *dados protegidos de clientes*. Em app da própria loja isso
  costuma vir liberado, mas o Shopify bloqueia nos planos **Basic/Starter**.
  Nesse caso, os produtos e o estoque continuam funcionando; para as vendas,
  só subindo o plano.
- **Só leitura, em duas camadas:** o app só tem escopos `read_`, e o
  `shopify.consultar` recusa `mutation`/`subscription` antes de sair do
  servidor. `python -m tests.test_estrelinha_loja` tenta mandar mutations
  disfarçadas; tudo tem de ser barrado. Ele não fala com o Shopify de
  verdade nem precisa do banco.
- **Cortar o acesso à loja:** apague as linhas `SHOPIFY_*` e reinicie, ou
  desinstale o app *Estrelinha* na loja.

---

### As vendas no financeiro

As mesmas credenciais ligam a lojinha na aba **Financeiro → Recebimentos**.
Cada pedido pago vira um recebimento com a etiqueta **lojinha**, pelo valor que
o cliente pagou (com frete, sem o que foi estornado). Fica de fora o pedido de
teste, o cancelado e o Pix que expirou. A cópia roda quando a tela abre (no
máximo a cada 5 minutos) e pelo botão **Atualizar lojinha**.

- A venda conta para a edição do **ano da campanha**: de julho a junho do ano
  seguinte. A venda de janeiro de 2026 é da campanha de 2025. Com duas edições
  no mesmo ano, o pedido fica de fora, porque não dá para saber de qual cidade
  foi.
- A linha não se edita nem se remove no sistema, só se confere e se anota.
  Cancelou ou estornou no Shopify, a linha some ou muda de valor sozinha (e
  volta a ficar sem conferir).
- Como o Shopify só entrega os últimos 60 dias, as vendas ficam copiadas no
  banco. As que já passaram disso antes da primeira cópia não entram.
- Código: `app/servicos/lojinha.py`; teste: `python -m tests.test_lojinha`.

## Sorrisômetro

A Estrelinha também desenha o **sorrisômetro**, a arte de progresso dos
apadrinhamentos para o Instagram. Basta pedir: "Estrelinha, gera o
sorrisômetro".

- **Ferramenta:** `gerar_sorrisometro`. Ela conta, ao vivo, as crianças ativas
  (sem desistentes) com apadrinhamento de **cesta** e de **festa** e desenha a
  arte sobre o total do topo, **1500** (dá para pedir outro).
- **Cesta completa:** quando toda criança ativa da edição tem padrinho de
  cesta pago (a mesma conta do banner "100% da cesta" do painel), a faixa da
  cesta enche até o topo, como se fossem 1500, mesmo que a edição tenha menos
  crianças. No lugar do número entra a tag amarela "1500! alcançamos todos os
  apadrinhamentos de cesta". A resposta traz `cesta_completa` e o número real.
- **Formatos:** feed (1080×1350) e stories (1080×1920), cada um em fundo
  **azul** e **amarelo**. Sem pedido específico, saem as quatro.
- **Edição:** cada edição tem o seu sorrisômetro. Sem `edicao_id`, a principal
  de Fortaleza do ano corrente (em 2026, "Fortaleza 2026"); a de adolescentes
  só quando pedirem por ela.
- **Entrega:** os links dos PNGs, mais uma prévia na conversa. Os links abrem
  **sem token**, em `/acesso/api/estrelinha/sorrisometro/<nome>.png`, para ir
  direto ao Instagram ou ao Metricool. Isso é seguro porque a arte só tem duas
  contagens, o nome tem 96 bits aleatórios e a rota só serve arquivos dessa
  pasta, no formato do sorrisômetro. Os arquivos ficam em
  `ARQUIVOS_DIR/sorrisometro/` e são apagados depois de 60 dias.
- **Precisa de `URL_PUBLICA`** no `.env` (a mesma do Mercado Pago), para o
  link sair completo.
- **A arte:** os elementos recortados da arte do Canva ficam em
  `app/recursos/sorrisometro/`, e o desenho em `app/servicos/sorrisometro.py`.
  Para trocar a arte no ano que vem, veja `scripts/sorrisometro/README.md`.

## Sorrisômetro da festa

- É o único que a Estrelinha manda desde 11/12/2026; o de cada edição está
  desligado (`SORRISOMETRO_POR_EDICAO` em `app/routers/estrelinha.py`).
- **Ferramenta:** `gerar_sorrisometro_festa`, com formato `feed`, `stories` ou
  `todos`. Cada um tem a sua arte do Canva; no stories a lista fica embaixo.
- **O que conta:** todas as edições do ano juntas. O termômetro mostra as festas
  pagas, de **3000**; cada linha mostra as crianças ativas sem festa paga na
  cidade. Fortaleza junta a geral e os adolescentes.
- **Cidades:** são as nove linhas da lista (as oito da arte mais Sobral),
  achadas pelo nome da cidade no cadastro (África também por "Guiné" ou
  "Bissau"). Enquanto a cidade não tem nenhuma criança no sistema, vale o número
  previsto (`PREVISTAS`, em `app/servicos/sorrisometro_festa.py`). Cidade sem
  linha na arte conta no termômetro e vem em `cidades_fora_da_arte`.
- **Fecha 3000:** a diferença para 3000 vai para o número de Fortaleza, só na
  arte.
- **Etiqueta:** sobe com a barra; na altura das estrelas do mapa fica mais
  estreita e, passando o título da lista (perto de 1250), vai para a direita.
- **A arte:** `app/recursos/sorrisometro_festa/`, recortada por
  `scripts/sorrisometro/preparar_festa.py`.

---

## Usar no Claude

1. No Claude, abra **Configurações → Conectores → Adicionar conector
   personalizado**.
2. Em nome, coloque `Estrelinha`. Em URL, coloque
   `https://acesso.natallumen.com/acesso/api/estrelinha/mcp?key=TOKEN`.
3. Numa conversa, pergunte: "Estrelinha, quantos apadrinhamentos a gente teve
   ontem?"

As instruções de como ler os dados (o que é edição, fuso de Fortaleza, cesta
e festa) vão junto com o conector, e o Claude as recebe ao conectar.

**Para a coordenação:** cada pessoa adiciona o conector com o mesmo link. O
link **é** a senha. Mande só por mensagem privada, e troque o token quando
alguém sair da coordenação.
