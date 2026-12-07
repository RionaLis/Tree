#!/usr/bin/env bash
# ============================================================================
#  ПОЛНЫЙ ПЕРЕСЧЁТ: все 5 шагов по порядку.
#  Запускать ПОСЛЕ download_data.sh. Подхватывает любые файлы tenv3,
#  добавленные вручную в data/gnss/ и data/gnss/kam/.
# ============================================================================
set -e
cd "$(dirname "$0")"
export MPLCONFIGDIR="${MPLCONFIGDIR:-/tmp/mpl}"
mkdir -p /tmp/mpl
for s in 01_analysis 02_figures 03_earthquakes 04_figures_eq 05_distance; do
  echo ""
  echo "=== $s.py ==="
  python3 "$s.py" || { echo "!!! ОШИБКА в $s.py — расчёт прерван"; exit 1; }
done
# Часть 4 (мировые кейсы) — требует сеть: сама докачивает недостающие ряды
echo ""
echo "=== 08_world_cases.py (мировые кейсы; при отсутствии сети будет пропущен) ==="
python3 08_world_cases.py || echo "  (мировые кейсы пропущены — нет доступа к NGL/PSMSL)"
echo ""
echo "=== 09_crossinfluence.py + 10_maps.py (кросс-влияние и карты зон) ==="
python3 09_crossinfluence.py || echo "  (кросс-влияние пропущено)"
python3 10_maps.py || echo "  (карты пропущены)"
echo ""
echo "=== 13_farfield.py (дальнее поле, глобальный скан; требует сеть) ==="
python3 13_farfield.py || echo "  (дальнее поле пропущено — нет доступа к NGL)"
echo ""
echo "=== 14_event_figures.py (рисунки по каждому событию E01–E20) ==="
python3 14_event_figures.py || echo "  (рисунки событий пропущены)"
echo ""
echo "Готово: таблицы пересчитаны, рисунки fig/fig1..fig17 и fig/events пересозданы."
echo "Пересобрать статью и презентацию: python3 11_make_article.py && python3 12_make_pptx2.py"
