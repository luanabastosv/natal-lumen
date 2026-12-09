#!/usr/bin/env python
"""Manda os arquivos de backup para o Drive Compartilhado do evento.

Chamado pelo `backup.sh` logo depois de gerar o dump. Existe separado porque o
backup tem de funcionar mesmo sem Drive: se o envio falhar, o arquivo local
continua la, e o script diz o que houve em vez de fingir que guardou.

Vai para uma SUBPASTA propria, e nao junto dos comprovantes: um comprovante e o
recibo de uma pessoa; este dump tem o nome e a idade de todas as criancas, o
contato dos padrinhos e os hashes de senha. Em pasta separada da para restringir
quem ve uma coisa sem restringir a outra.

Depois de enviar, limpa: no Drive ficam so os 14 backups mais recentes de cada
tipo (banco e arquivos), como no disco do servidor. Os mais velhos vao para a
lixeira, de onde ainda voltam por 30 dias. A limpeza so roda se o envio da
noite deu certo: um Drive que parou de receber backup nunca perde os ultimos.

Para guardar um backup para sempre (o do fechamento de um evento, por exemplo),
basta tira-lo da pasta "Backups do sistema": a limpeza so olha dentro dela.

    ./.venv/bin/python guardar_backup.py arquivo1 arquivo2 ...
"""

import mimetypes
import os
import sys
from pathlib import Path

from app.servicos import drive

PASTA = "Backups do sistema"
TIPOS = ("natal-lumen_", "arquivos_")


def velhos(arquivos: list[dict], guardar: int) -> list[dict]:
    """Os backups que passam dos `guardar` mais recentes de cada tipo.

    O nome carrega a data e a hora (natal-lumen_2026-12-08_0310.dump), entao a
    ordem alfabetica e a ordem do tempo. Arquivo com outro nome nao e tocado.
    """
    sobra = []
    for tipo in TIPOS:
        do_tipo = sorted(
            (a for a in arquivos if a["name"].startswith(tipo)),
            key=lambda a: a["name"], reverse=True,
        )
        sobra += do_tipo[guardar:]
    return sobra


def limpar(pasta_id: str, guardar: int) -> int:
    problemas = 0
    for arquivo in velhos(drive.listar(pasta_id), guardar):
        try:
            drive.para_a_lixeira(arquivo["id"])
            print(f"  para a lixeira: {arquivo['name']}")
        except drive.ErroDrive as erro:
            print(f"  FALHOU ao limpar {arquivo['name']}: {erro.mensagem}", file=sys.stderr)
            problemas += 1
    return problemas


def main(caminhos: list[str]) -> int:
    if not drive.configurado():
        print("Drive nao configurado neste servidor: o backup ficou so no disco.")
        return 0

    try:
        pasta_id = drive.garantir_subpasta(PASTA)
    except drive.ErroDrive as erro:
        print(f"FALHOU ao abrir a pasta no Drive: {erro.mensagem}", file=sys.stderr)
        return 1

    problemas = 0
    for caminho in caminhos:
        arquivo = Path(caminho)
        if not arquivo.is_file():
            print(f"  nao achei {arquivo}", file=sys.stderr)
            problemas += 1
            continue

        tipo = mimetypes.guess_type(arquivo.name)[0] or "application/octet-stream"
        try:
            enviado = drive.enviar(arquivo.read_bytes(), arquivo.name, tipo, pasta_id)
            print(f"  {arquivo.name} -> Drive ({enviado.link or enviado.id})")
        except drive.ErroDrive as erro:
            print(f"  FALHOU {arquivo.name}: {erro.mensagem}", file=sys.stderr)
            problemas += 1

    if not problemas:
        try:
            problemas += limpar(pasta_id, int(os.environ.get("GUARDAR", "14")))
        except drive.ErroDrive as erro:
            print(f"FALHOU ao listar os backups antigos: {erro.mensagem}", file=sys.stderr)
            problemas += 1

    return 1 if problemas else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
