#!/usr/bin/env bash
# Backup do sistema Natal Lumen.
#
# Duas coisas nao dao para refazer: a base de dados e a pasta de arquivos
# (imagens dos cartoes e comprovantes de pagamento).
# O resto (codigo, configuracao) esta no git.
#
#   ./backup.sh                      guarda em ../backups/
#   ./backup.sh /Volumes/PenDrive    guarda onde voce mandar
#
# Restaurar:  ver as instrucoes impressas no fim.

set -euo pipefail

AQUI="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DESTINO="${1:-$AQUI/../backups}"
QUANDO="$(date +%Y-%m-%d_%H%M)"

# Le a DATABASE_URL do .env sem precisar de python.
if [ ! -f "$AQUI/.env" ]; then
  echo "Nao achei o .env em $AQUI" >&2
  exit 1
fi
URL="$(grep -E '^DATABASE_URL=' "$AQUI/.env" | head -1 | cut -d= -f2-)"

# postgresql+psycopg://usuario:senha@host:porta/base  ->  peças
SEM_ESQUEMA="${URL#*://}"
CREDENCIAIS="${SEM_ESQUEMA%%@*}"
RESTO="${SEM_ESQUEMA#*@}"
USUARIO="${CREDENCIAIS%%:*}"
SENHA="${CREDENCIAIS#*:}"
HOSPEDEIRO="${RESTO%%:*}"
PORTA_E_BASE="${RESTO#*:}"
PORTA="${PORTA_E_BASE%%/*}"
BASE="${PORTA_E_BASE#*/}"

mkdir -p "$DESTINO"

echo "==> Base de dados ($BASE)"
PGPASSWORD="$SENHA" pg_dump \
  -h "$HOSPEDEIRO" -p "$PORTA" -U "$USUARIO" -d "$BASE" \
  --format=custom \
  --file="$DESTINO/natal-lumen_$QUANDO.dump"

# ------------------------------------------------------------- so o banco
# A copia de hora em hora (natal-lumen-backup-hora.timer) para aqui: so o banco,
# no disco. Protege do erro humano do meio do dia — a planilha apagada as 15h
# volta com o que havia as 14h, em vez de voltar a meia-noite e levar o dia
# inteiro de trabalho junto. A copia para fora da maquina continua sendo a da
# madrugada, completa.
if [ "${SO_BANCO:-}" = "1" ]; then
  GUARDAR="${GUARDAR:-48}"
  # shellcheck disable=SC2086
  ls -1t $DESTINO/natal-lumen_*.dump 2>/dev/null | tail -n +$((GUARDAR + 1)) | xargs -r rm -f
  echo "Guardado: $DESTINO/natal-lumen_$QUANDO.dump"
  exit 0
fi

ARQUIVOS="$(grep -E '^ARQUIVOS_DIR=' "$AQUI/.env" | head -1 | cut -d= -f2-)"
ARQUIVOS="${ARQUIVOS:-../arquivos}"
case "$ARQUIVOS" in
  /*) PASTA="$ARQUIVOS" ;;
   *) PASTA="$AQUI/$ARQUIVOS" ;;
esac

if [ -d "$PASTA" ] && [ -n "$(ls -A "$PASTA" 2>/dev/null)" ]; then
  echo "==> Cartoes e comprovantes"
  # o sorrisometro fica de fora: e arte gerada, a Estrelinha refaz quando pedem
  tar -czf "$DESTINO/arquivos_$QUANDO.tar.gz" --exclude="$(basename "$PASTA")/sorrisometro" -C "$(dirname "$PASTA")" "$(basename "$PASTA")"
else
  echo "==> Sem imagens ainda, nada a guardar"
fi

echo
echo "Guardado em $DESTINO:"
ls -lh "$DESTINO" | grep "$QUANDO" | awk '{print "   ", $NF, "("$5")"}'
echo
echo "Para restaurar a base:"
echo "   PGPASSWORD=... pg_restore -h $HOSPEDEIRO -p $PORTA -U $USUARIO -d $BASE \\"
echo "       --clean --if-exists $DESTINO/natal-lumen_$QUANDO.dump"

# ---------------------------------------------------------------- fora daqui
# Backup que mora no mesmo disco do banco nao e backup: o disco que morre leva
# os dois. Por isso o envio ao Drive faz parte do script, e nao e um passo
# opcional que alguem lembra de fazer.
#
# Falha aqui NAO derruba o backup: o arquivo local ja existe, e perder o envio e
# muito melhor que perder a copia. Por isso o `|| true` — com `set -e` ligado, um
# erro do Google abortaria o script antes das instrucoes de restauracao.
if [ -x "$AQUI/.venv/bin/python" ] && [ -f "$AQUI/guardar_backup.py" ]; then
  echo
  echo "==> Enviando para o Drive"
  (cd "$AQUI" && ./.venv/bin/python guardar_backup.py \
      "$DESTINO/natal-lumen_$QUANDO.dump" \
      "$DESTINO/arquivos_$QUANDO.tar.gz") || echo "    (o envio falhou; a copia local esta feita)"
fi

# ------------------------------------------------------ cartoes no Drive
# Cada cartao e autorizacao ja vai para o Drive ao subir; aqui vai o que falhou
# durante o dia. Mesma regra: falhar aqui nao derruba o backup.
if [ -x "$AQUI/.venv/bin/python" ] && [ -f "$AQUI/espelhar_no_drive.py" ]; then
  echo
  echo "==> Cartoes e autorizacoes que faltavam no Drive"
  (cd "$AQUI" && ./.venv/bin/python espelhar_no_drive.py) \
    || echo "    (alguns nao foram; tenta de novo amanha)"
fi

# ---------------------------------------------------------------- planilha
# A planilha consolidada de cada edicao, para a equipe acompanhar pelo Drive no
# dia em que o sistema cair. Mesma regra do envio acima: falhar aqui nao derruba
# o backup, que ja esta feito.
if [ -x "$AQUI/.venv/bin/python" ] && [ -f "$AQUI/gerar_planilha.py" ]; then
  echo
  echo "==> Planilha do dia"
  (cd "$AQUI" && ./.venv/bin/python gerar_planilha.py) \
    || echo "    (a planilha falhou; o backup esta feito)"
fi

# ------------------------------------------------------------------- limpeza
# Sem isto o disco enche sozinho. O banco e pequeno (poucos MB) e guarda 14; a
# copia dos arquivos passou de 3 GB em dezembro/2026, e 14 delas encheram o
# disco do servidor. Dessas ficam 3 aqui; as demais continuam no Drive.
GUARDAR="${GUARDAR:-14}"
GUARDAR_ARQUIVOS="${GUARDAR_ARQUIVOS:-3}"
for PAR in "natal-lumen_*.dump $GUARDAR" "arquivos_*.tar.gz $GUARDAR_ARQUIVOS"; do
  read -r TIPO QUANTOS <<<"$PAR"
  # shellcheck disable=SC2086
  ls -1t "$DESTINO"/$TIPO 2>/dev/null | tail -n +$((QUANTOS + 1)) | while read -r VELHO; do
    rm -f "$VELHO" && echo "    removido antigo: $(basename "$VELHO")"
  done
done

echo
echo "Guarde uma copia FORA deste computador — nuvem, pen drive, outro disco."
