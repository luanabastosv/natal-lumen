"""As views da Estrelinha: tudo o que esta no sistema, menos credenciais.

Decisao da coordenacao (05/12/2026): a Estrelinha deve saber tudo o que esta
no sistema. Por isso a lista de tabelas nao e escrita a mao: toda tabela do
schema `public` vira uma view em `estrelinha`, menos as de credencial.

O Postgres congela as colunas de uma view quando ela e criada. Para tabela e
coluna nova aparecerem sozinhas, o `alembic/env.py` chama `recriar()` ao fim de
todo `alembic upgrade` que aplicou alguma migration (o deploy faz isso).
"""

from sqlalchemy import text
from sqlalchemy.engine import Connection

# Credencial, e nao informacao do evento.
TABELAS_DE_FORA = {"alembic_version", "tokens_acesso", "sessoes_revogadas"}
# Colunas de credencial em tabelas que ela ve.
COLUNAS_DE_FORA = {
    "usuarios": {"senha_hash", "tentativas_falhas", "bloqueado_ate", "versao_sessao"}
}


def recriar(conexao: Connection) -> list[str]:
    """Refaz o schema `estrelinha` com uma view por tabela. Devolve as views."""
    tabelas = [
        t
        for t in conexao.execute(
            text(
                "select table_name from information_schema.tables "
                "where table_schema = 'public' and table_type = 'BASE TABLE' order by 1"
            )
        ).scalars()
        if t not in TABELAS_DE_FORA
    ]
    conexao.execute(text("drop schema if exists estrelinha cascade"))
    conexao.execute(text("create schema estrelinha"))
    for tabela in tabelas:
        fora = COLUNAS_DE_FORA.get(tabela)
        if fora:
            colunas = [
                c
                for c in conexao.execute(
                    text(
                        "select column_name from information_schema.columns "
                        "where table_schema = 'public' and table_name = :t order by ordinal_position"
                    ),
                    {"t": tabela},
                ).scalars()
                if c not in fora
            ]
            lista = ", ".join(f'"{c}"' for c in colunas)
        else:
            lista = "*"
        conexao.execute(
            text(f'create view estrelinha."{tabela}" as select {lista} from public."{tabela}"')
        )
    conexao.execute(
        text(
            """
            do $$
            begin
              if exists (select 1 from pg_roles where rolname = 'estrelinha') then
                grant usage on schema estrelinha to estrelinha;
                grant select on all tables in schema estrelinha to estrelinha;
              end if;
            end $$
            """
        )
    )
    return tabelas
