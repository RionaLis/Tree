#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""12_make_pptx2.py — презентация «Влияние землетрясений на земную поверхность
и уровень моря» по структуре статьи (16:9)."""
import os, json
import pandas as pd
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN

BASE = os.path.dirname(os.path.abspath(__file__))
FIG = os.path.join(BASE, 'fig')
fit = json.load(open(f'{BASE}/distance_fit.json'))
zones = pd.read_csv(f'{BASE}/zones_model.csv')

prs = Presentation()
prs.slide_width = Inches(13.333); prs.slide_height = Inches(7.5)
BLANK = prs.slide_layouts[6]
DARK = RGBColor(0x1a, 0x2a, 0x4a); ACCENT = RGBColor(0xc1, 0x12, 0x1f)
GREY = RGBColor(0x55, 0x55, 0x55)

def title_slide(title, sub_lines):
    s = prs.slides.add_slide(BLANK)
    b = s.shapes.add_textbox(Inches(0.8), Inches(2.0), Inches(11.7), Inches(2.0))
    tf = b.text_frame; tf.word_wrap = True
    para = tf.paragraphs[0]; para.text = title
    para.font.size = Pt(30); para.font.bold = True; para.font.color.rgb = DARK
    para.alignment = PP_ALIGN.CENTER
    b2 = s.shapes.add_textbox(Inches(1.2), Inches(4.6), Inches(10.9), Inches(1.8))
    tf2 = b2.text_frame; tf2.word_wrap = True
    first = True
    for line in sub_lines:
        para = tf2.paragraphs[0] if first else tf2.add_paragraph()
        first = False
        para.text = line; para.font.size = Pt(16); para.font.color.rgb = GREY
        para.alignment = PP_ALIGN.CENTER

def content_slide(title, bullets=None, image=None, footnote=None, caption=None):
    s = prs.slides.add_slide(BLANK)
    tb = s.shapes.add_textbox(Inches(0.5), Inches(0.25), Inches(12.3), Inches(0.8))
    para = tb.text_frame.paragraphs[0]; para.text = title
    para.font.size = Pt(25); para.font.bold = True; para.font.color.rgb = DARK
    top = 1.15
    if bullets:
        bb = s.shapes.add_textbox(Inches(0.7), Inches(top), Inches(12.0),
                                  Inches(6.9 - top))
        bf = bb.text_frame; bf.word_wrap = True
        first = True
        for btxt in bullets:
            para = bf.paragraphs[0] if first else bf.add_paragraph()
            first = False
            para.text = '• ' + btxt
            para.font.size = Pt(15.5); para.font.color.rgb = RGBColor(0x22, 0x22, 0x22)
            para.space_after = Pt(6)
    if image:
        from PIL import Image as PILImage
        iw, ih = PILImage.open(image).size
        ratio = iw / ih
        img_h = 7.05 - top - (0.5 if caption else 0.2)
        img_w = min(12.2, img_h * ratio)
        left = (13.333 - img_w) / 2
        s.shapes.add_picture(image, Inches(left), Inches(top + 0.02),
                             width=Inches(img_w))
        if caption:
            cb = s.shapes.add_textbox(Inches(0.7), Inches(7.0), Inches(12.0), Inches(0.42))
            cp = cb.text_frame.paragraphs[0]; cp.text = caption
            cp.font.size = Pt(11); cp.font.color.rgb = GREY; cp.alignment = PP_ALIGN.CENTER
    if footnote:
        fb = s.shapes.add_textbox(Inches(0.7), Inches(7.05), Inches(12.0), Inches(0.4))
        fp = fb.text_frame.paragraphs[0]; fp.text = footnote
        fp.font.size = Pt(11); fp.font.color.rgb = GREY
    return s

def table_slide(title, headers, rows, col_w=None, font=10.5):
    s = prs.slides.add_slide(BLANK)
    tb = s.shapes.add_textbox(Inches(0.5), Inches(0.25), Inches(12.3), Inches(0.75))
    para = tb.text_frame.paragraphs[0]; para.text = title
    para.font.size = Pt(24); para.font.bold = True; para.font.color.rgb = DARK
    n, m = len(rows) + 1, len(headers)
    gt = s.shapes.add_table(n, m, Inches(0.45), Inches(1.05),
                            Inches(12.45), Inches(0.36 * n)).table
    if col_w:
        for i, w in enumerate(col_w):
            gt.columns[i].width = Inches(w)
    for j, htxt in enumerate(headers):
        c = gt.cell(0, j); c.text = htxt
        for pr in c.text_frame.paragraphs:
            pr.font.size = Pt(font); pr.font.bold = True
    for i, row in enumerate(rows, start=1):
        for j, v in enumerate(row):
            c = gt.cell(i, j); c.text = str(v)
            for pr in c.text_frame.paragraphs:
                pr.font.size = Pt(font)
    return s

# 1. титул
title_slide('Влияние сильных землетрясений на положение земной поверхности\n'
            '(ГНСС) и уровень моря (мареографы)',
            ['20 событий Mw 7.4–9.1 · 1996–2025 (эпоха ГНСС) · весь мир · открытые данные',
             'Nevada Geodetic Laboratory (IGS20) · PSMSL (RLR) · USGS · границы плит Bird-2003',
             '', 'Секция геодезии НГК РАН · декабрь 2026'])

# 2. введение
content_slide('Введение: актуальность, цель, задачи', [
 'Актуально: открытые фонды (23 800 станций ГНСС, 1644 мареографа) позволяют единый автоматический анализ десятков событий; Камчатка-2025 даёт 14 мес постсейсмического сигнала',
 'Цель: количественная картина влияния Mw 7.4–9.5 на поверхность и уровень моря: амплитуды, знако-согласованность, радиусы, длительность восстановления, кросс-влияние',
 'Задачи: ансамбль 20 событий → автоотбор станций и докачка → ступени единым робастным алгоритмом → карты зон и по каждому событию → закон затухания и масштабирование → постсейсмические режимы → кросс-влияние (Балтика) → сравнение с публикациями'])

# 3. аналоги
content_slide('Аналогичные исследования (что известно)', [
 'Ozawa et al., 2011 (GEONET, Тохоку): горизонтальные смещения до 5.3 м, опускание побережья до 1.2 м, постсейсмическое скольжение',
 'Hamling et al., 2017; Clark et al., 2017 (Кайкоура): береговая деформация −2.5…+6.5 м при многоочаговом разрыве; п-ов Кайкоура +0.8–0.95 м',
 'GSI, 2024 (Ното): береговое поднятие до 4–5.5 м, сдвиг нуля мареографа Вадзима +0.2 м',
 'Самоа-2009 (2018): ступени Апиа −45.5 мм и Паго-Паго −50…−80 мм, постсейсмический подъём уровня',
 'GFZ-TIGA, 2022: сотни «скачков» рядов PSMSL вызваны землетрясениями; Nature Geoscience, 2024: косейсмические смещения ограничивают линейные проекции уровня моря',
 'Настоящая работа: единый алгоритм для 20 событий, пары «мареограф–ГНСС», радиус чувствительности и его масштабирование'])

# 4. события (таблица)
rows = [[r.event, f"M{r.mw:.1f}", r.event.split()[-1], f"{r.lat:+.1f}", f"{r.lon:+.1f}",
         f"{r.r100_km:.0f}", f"{r.r10_km:.0f}"] for _, r in zones.iterrows()]
table_slide('Ансамбль: 20 землетрясений 1996–2025 гг. (эпоха ГНСС)',
            ['Событие', 'M', 'Год', 'Шир.', 'Долг.', 'зона >100 мм, км', 'зона >10 мм, км'],
            rows, col_w=[3.3, 1.0, 1.1, 1.2, 1.3, 2.2, 2.2], font=9.5)

# 5. метод
content_slide('Материалы и методы', [
 'Станции: автоотбор ближайших к эпицентру из каталогов NGL (23 867) и PSMSL (1644), автодокачка рядов; ступени по ГНСС и RSL единым алгоритмом',
 'Ступень: робастная модель Хубера «тренд+годовая гармоника» по 4 (ГНСС) / 5 (RSL) лет до события; ступень = разность медиан остатков до/после; пороги 3σ и 6/15/25 мм',
 'Постсейсмический тренд: робастная регрессия остатков +0.45…+2.5 г; карты: Natural Earth + границы плит Bird-2003',
 'Модельные зоны: закон затухания Камчатки-2025 dH = 21834·r^−1.07 масштабируется по моменту: r(M) = r_K·10^(0.701·(M−8.8))',
 'Контроль методики: Петропавловск-Камчатский +112±32 мм (126 км) от Камчатки-2025'])

# 6. карта зон
content_slide('Карта зон значимого отклика',
    image=f'{FIG}/fig15_zones_world.png',
    caption='Эпицентры, границы плит (Bird, 2003), модельные зоны ступеней >100 мм и >10 мм')

# 7. региональные карты
content_slide('Региональные картины ступеней: векторы и границы плит',
    image=f'{FIG}/fig16_maps_arrows.png',
    caption='Стрелки — ступени ГНСС по высоте (вверх — поднятие, вниз — опускание, длина ∝ величине)')

# 8. сводка
content_slide('Ступени: от +2.8 м до −6 мм на 2294 км',
    image=f'{FIG}/fig12_world_cases.png',
    caption='а) мареографы; б) ГНСС (кружки — высота, треугольники — горизонталь); радиус растёт с магнитудой')

# 9. сравнение
content_slide('Сравнение с аналогами: согласие', [
 'Тохоку: Ozawa — опускание побережья до 1.2 м; здесь J170 −572±1 мм (117 км) — согласуется',
 'Кайкоура: Clark/Hamling — п-ов Кайкоура +0.8–0.95 м; здесь KAIK +728±1 мм (30 км) — совпадает',
 'Ното: GSI — береговое поднятие до 4–5.5 м у кромки; купол по ГНСС +1.26 м (20 км) — согласуется',
 'Самоа: литература — ступени −45…−80 мм; здесь Апиа −56±27, Паго-Паго −28±21 — согласуется',
 'Новый результат: значимое дальнее поле M9.1-2004 — Индия −6 мм (2294 км), Кокосовые о-ва −10 мм (1725 км)',
 'Мауле-2010: «нулевой» отклик RLR — перенивелирование datum при восстановлении постов'])

# 10. затухание
content_slide('Закон затухания: dH ~ r^−1.07',
    image=f'{FIG}/fig11_decay.png',
    caption='Камчатка-2025, 113 станций: зоны 100/30/10 мм = 390/470/1309 км; сигнал по высоте до 2030 км')

# 11. режимы
content_slide('Как долго: три режима + afterslip',
    image=f'{FIG}/fig13_examples.png',
    caption='Ното −130 мм/год; Токачи/Бенгкулу/Ильяпель 12–19 мм/год; Кайкоура +728 мм без восстановления 5 лет')

# 12. кросс-влияние
content_slide('Кросс-влияние: Балтика на 6400–14000 км — нулевое',
    image=f'{FIG}/fig14_cross_baltic.png',
    caption='ГНСС Балтики: измеренное −3…+6 мм ≈ прогноз закона (1–2 мм); скачки RSL 2011/2004 — океанометеорология')

# 13. пример индивидуального рисунка: Турция-2023
content_slide('Пример: Турция-2023 (дуплет М7.8/М7.5) — карта ступеней',
    image=f'{FIG}/events/E18_map.png',
    caption='KAHR +56 мм (49 км), KLS1 +74, EKZ1 −124 (99 км); чередование поднятий/опусканий вдоль Восточно-Анатолийского разлома; значимо до 1074 км (HIST). Для каждого из 20 событий — 6 рисунков (карта, ступени, затухание, ряды, пост-тренды, таблица)')

# 14. дальнее поле (глобальный скан)
content_slide('Дальнее поле: на каком максимальном расстоянии видно влияние?',
    image=f'{FIG}/fig17_farfield.png',
    caption='Глобальный скан NGL (~150 приёмников на 1500–18000 км): подтверждённые ступени (3σ + сосед + закон затухания) — Камчатка 2988 км, Суматра 5021 км, Тохоку 8052 км (LIPO +19 мм); Мауле — пре-рядов нет')

# 14. выводы
content_slide('Выводы', [
 'Радиус значимого отклика растёт с магнитудой: M7.4 → <30 км; M7.8–8.2 → 370–1100 км; M8.8 → 390–3000 км; M9.1 → >2200 км (единично 8052 км); закон dH ~ r^−1.07 + масштабирование r ∝ 10^(0.701·M) воспроизводит все 20 событий',
 'Максимальный радиус видимого влияния (глобальный скан дальнего поля): ~3 тыс. км при M8.8; ~5 тыс. км при M9.1 уверенно и до ~8 тыс. км единично; дальше 8 тыс. км — ниже порогов обнаружения',
 'Мареографы и ГНСС знако-согласованы; RSL втрое чувствительнее к движению берега (+153 против −56 мм) и значим до 500–600 км при M9+',
 'Постсейсмические режимы: быстрая релаксация, медленное частичное восстановление, остаточная ступень (≥5 лет), afterslip; океанометеорология имитирует ступени — без ГНСС ненадёжно',
 'Кросс-влияние отсутствует: Балтика не регистрирует события за 6400–14000 км; закон затухания работает как количественный предиктор',
 'Ограничитель — данные-пробелы: Суматра-2004, Арекипа-2001, Биак-1996 (ряды начинаются после события), Мауле-2010 (пре-ряды ГНСС), обрывы Вадзима/Килунг на событии, российские ряды до 2024 г.'])

# 14. заключение
title_slide('Заключение',
    ['Открытые данные ГНСС и мареографов позволяют полностью восстановить',
     'картину влияния великих землетрясений — от метров в ближнем поле',
     'до миллиметров на межконтинентальных расстояниях.',
     '',
     'Модельные зоны r(M) и закон dH ~ r^−1.07 — инструмент планирования сетей',
     'и оценки ожидаемых смещений при будущих событиях',
     '',
     'Код, данные и инструкция воспроизведения — в комплекте доклада'])

prs.save(f'{BASE}/Презентация_влияние_землетрясений_ГНСС_и_мареографы.pptx')
print('PPTX2 saved, slides:', len(prs.slides._sldIdLst))
