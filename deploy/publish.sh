#!/usr/bin/env bash
# Заливка готовой статики на VPS. Образ при этом не пересобирается.
#
#   VPS=user@host SITE=/srv/tg-archive/site ./deploy/publish.sh --dry-run
#   VPS=user@host SITE=/srv/tg-archive/site ./deploy/publish.sh
#
# Заливается только output/: код, база, сессия Telegram и config.yaml
# остаются на рабочей машине.

set -euo pipefail

VPS="${VPS:?задай VPS=user@host}"
SITE="${SITE:-/srv/tg-archive/site}"
SRC="${SRC:-$(cd "$(dirname "$0")/.." && pwd)/output}"

if [[ ! -f "$SRC/index.html" ]]; then
    echo "Нет $SRC/index.html — сначала собери статику (tg_archive.py generate)" >&2
    exit 1
fi

OPTS=(-az --delete --info=progress2)
if [[ "${1:-}" == "--dry-run" ]]; then
    OPTS+=(--dry-run)
    echo "[dry-run] ничего не меняем"
fi

echo "Источник: $SRC"
echo "Цель:     $VPS:$SITE"

rsync "${OPTS[@]}" "$SRC/" "$VPS:$SITE/"

TOTAL=$(du -sh "$SRC" | cut -f1)
echo "Готово. Размер артефакта: $TOTAL, страниц: $(find "$SRC/messages" -name '*.html' | wc -l)"
