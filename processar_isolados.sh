#!/bin/bash
# Modo producao: processa apenas os assemblies de entrada_real/.
# Uso: ./processar_isolados.sh
#
# Pre-requisitos antes de rodar:
#   1. colocar os .fna em entrada_real/ (sem misturar com o painel de teste em entrada/)
#   2. preencher metadados/isolados.tsv com base em docs/modelo_metadados_isolados.tsv
#   3. ajustar limites de QC em config.sh, se necessario (QC_MAX_CONTIGS etc.)

set -u

RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$RAIZ" || exit 1

ENTRADA_REAL="${ENTRADA_REAL:-entrada_real}"
ARQ_METADADOS="${ARQ_METADADOS:-metadados/isolados.tsv}"

if [ ! -f "$ARQ_METADADOS" ]; then
  echo "ERRO: metadados nao encontrados: $ARQ_METADADOS" >&2
  echo "Copie docs/modelo_metadados_isolados.tsv para metadados/isolados.tsv e preencha." >&2
  exit 2
fi

echo "=============================================================="
echo " Modo producao — isolados reais"
echo " Entrada: $ENTRADA_REAL | Metadados: $ARQ_METADADOS"
echo "=============================================================="

python3 scripts/validar_entrada.py \
  --entrada "$ENTRADA_REAL" \
  --metadados "$ARQ_METADADOS"
STATUS=$?
if [ "$STATUS" -ne 0 ]; then
  echo "ERRO: validacao da remessa falhou. Nada foi processado." >&2
  exit "$STATUS"
fi

./pipeline_principal.sh \
  --entrada "$ENTRADA_REAL" \
  --metadados "$ARQ_METADADOS" \
  "$@"
