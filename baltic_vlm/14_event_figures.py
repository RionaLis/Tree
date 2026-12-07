#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
14_event_figures.py — индивидуальные рисунки по каждому землетрясению ансамбля
(20 событий, эпоха ГНСС). Для каждого события создаются:

  e##_map.png    — фрагмент карты: эпицентр, границы плит (схема разломов),
                   пункты ГНСС и мареографы со стрелками вверх/вниз
                   (поднятие/опускание), ВСЕ пункты с зафиксированным влиянием,
                   радиус влияния: ГНСС — красный кружок, мареографы — синий;
  e##_steps.png  — ступень vs расстояние (ГНСС и мареографы, друг под другом);
  e##_decay.png  — время затухания скачка tau = |ступень / пост-тренд| vs
                   расстояние (ГНСС и мареографы; ">5 лет" — не восстановился);
  e##_series.png — примеры рядов (ГНСС высота и мареограф RSL) с отметкой
                   события и ступени;
  e##_post.png   — пост-тренд vs расстояние (восстановление/продолжение);
  e##_table.png  — сводная таблица ступеней события.

Коды: E01..E20 (по убыванию магнитуды), соответствие — fig/events_index.csv.
"""
import os, json, math
import numpy as np
import pandas as pd
import runpy

import matplotlib
matplotlib.use('Agg')
matplotlib.rcParams['font.family'] = 'DejaVu Sans'
import matplotlib.pyplot as plt
from matplotlib.ticker import FixedLocator, NullFormatter, ScalarFormatter
from matplotlib.lines import Line2D

os.environ.setdefault('MPLCONFIGDIR', '/tmp/mpl')
BASE = os.path.dirname(os.path.abspath(__file__))
OUT = f'{BASE}/fig/events'
os.makedirs(OUT, exist_ok=True)

_08 = runpy.run_path(f'{BASE}/08_world_cases.py', run_name='not_main')
read_tenv3, read_rlr = _08['read_tenv3'], _08['read_rlr']
gnss_path, tg_path = _08['gnss_path'], _08['tg_path']

EVENTS = [
 dict(code='E01', name='Тохоку 2011',          mw=9.1, ev=2011.280, lat=38.30,  lon=142.37),
 dict(code='E02', name='Суматра-Андаман 2004', mw=9.1, ev=2004.991, lat=3.30,   lon=95.98),
 dict(code='E03', name='Камчатка 2025',        mw=8.8, ev=2025.575, lat=52.36,  lon=160.204),
 dict(code='E04', name='Мауле 2010',           mw=8.8, ev=2010.160, lat=-36.12, lon=-72.90),
 dict(code='E05', name='Ниас 2005',            mw=8.6, ev=2005.240, lat=2.09,   lon=97.11),
 dict(code='E06', name='Бенгкулу 2007',        mw=8.5, ev=2007.699, lat=-4.49,  lon=101.61),
 dict(code='E07', name='Арекипа 2001',         mw=8.4, ev=2001.476, lat=-16.264, lon=-73.647),
 dict(code='E08', name='Симиушир 2006',        mw=8.3, ev=2006.878, lat=46.62,  lon=153.24),
 dict(code='E09', name='Ильяпель 2015',        mw=8.3, ev=2015.711, lat=-31.55, lon=-71.85),
 dict(code='E10', name='Чиапас 2017',          mw=8.2, ev=2017.685, lat=15.022, lon=-93.899),
 dict(code='E11', name='Икике 2014',           mw=8.2, ev=2014.249, lat=-19.64, lon=-70.76),
 dict(code='E12', name='Чигник 2021',          mw=8.2, ev=2021.576, lat=55.36,  lon=-158.49),
 dict(code='E13', name='Биак 1996',            mw=8.2, ev=1996.129, lat=-1.85,  lon=136.35),
 dict(code='E14', name='Кермадек 2021',        mw=8.1, ev=2021.172, lat=-29.735, lon=-177.282),
 dict(code='E15', name='Самоа 2009',           mw=8.1, ev=2009.744, lat=-15.49, lon=-172.10),
 dict(code='E16', name='Токачи-оки 2003',      mw=8.0, ev=2003.734, lat=41.81,  lon=144.05),
 dict(code='E17', name='Кайкоура 2016',        mw=7.8, ev=2016.871, lat=-42.30, lon=173.85),
 dict(code='E18', name='Турция 2023',          mw=7.8, ev=2023.099, lat=37.174, lon=37.042),
 dict(code='E19', name='Ното 2024',            mw=7.6, ev=2024.004, lat=37.50,  lon=137.24),
 dict(code='E20', name='Хуалянь 2024',         mw=7.4, ev=2024.168, lat=24.03,  lon=121.59),
]
NGL = pd.read_csv(f'{BASE}/data/ngl_stations_coords.csv').set_index('code')
PSL = pd.read_csv(f'{BASE}/data/psmsl_stations.csv')
PSL['station'] = PSL['station'].astype(int)

def hav(p1, p2):
    la1, la2 = math.radians(p1[0]), math.radians(p2[0])
    dlo = math.radians(p2[1] - p1[1])
    a = math.sin(dlo)*math.cos(la2)
    b = math.cos(la1)*math.sin(la2)-math.sin(la1)*math.cos(la2)*math.cos(dlo)
    return 6371.0*2*math.atan2(math.hypot(a, b), math.sqrt(max(0, 1-a*a-b*b)))

def plain_log_ticks(ax, axis='x', ticks=(10, 100, 1000)):
    axx = ax.xaxis if axis == 'x' else ax.yaxis
    axx.set_major_locator(FixedLocator(list(ticks)))
    axx.set_major_formatter(ScalarFormatter())
    axx.set_minor_formatter(NullFormatter())

def smart_label(ax, x, y, text, xmax, fontsize=7, col='k', alt=0):
    """Подпись точки: у правого края — справа от точки; alt чередует смещение."""
    ha = 'left' if x < 0.62 * xmax else 'right'
    dx = 4 if ha == 'left' else -4
    base = 4 if y >= 0 else -10
    dy = base if alt % 2 == 0 else (base + 9 if y >= 0 else base - 7)
    ax.annotate(text, xy=(x, y), xytext=(dx, dy),
                textcoords='offset points', fontsize=fontsize, ha=ha,
                color=col, zorder=9,
                bbox=dict(fc='white', alpha=0.72, ec='none', pad=0.4))

def pick_labels(pts, n=11):
    """Точки для подписей: n самых крупных по |ступени| + самая дальняя."""
    det = [p for p in pts if p.get('det')]
    if not det: return []
    by_mag = sorted(det, key=lambda p: -abs(p['step']))[:n]
    farthest = max(det, key=lambda p: p['dist'])
    out = {id(p): p for p in by_mag}
    out[id(farthest)] = farthest
    return list(out.values())

def load_plates():
    gj = json.load(open(f'{BASE}/data/plate_boundaries.json'))
    segs = []
    for f in gj['features']:
        g = f['geometry']
        lines = (g['coordinates'] if g['type'] == 'MultiLineString'
                 else [g['coordinates']] if g['type'] == 'LineString' else [])
        for ln in lines:
            if len(ln) >= 2:
                segs.append(np.array([(p[0], p[1]) for p in ln]))
    return segs

PLATES = load_plates()

def load_land():
    gj = json.load(open(f'{BASE}/data/ne_50m_land.geojson'))
    polys = []
    for f in gj['features']:
        g = f['geometry']
        if g['type'] == 'Polygon':
            polys.append(np.array(g['coordinates'][0]))
        elif g['type'] == 'MultiPolygon':
            for poly in g['coordinates']:
                polys.append(np.array(poly[0]))
    return polys

LAND = load_land()
LAND_SHIFTED = False

def draw_base(ax, lon0, lon1, lat0, lat1, shift):
    """Земля, границы плит; shift — сдвиг долгот на +180 (Тихий океан)."""
    def sx(x): return x - 360 if (shift and x > 140) else x
    for poly in LAND:
        xy = np.array([(sx(p[0]), p[1]) for p in poly])
        lon_a, lat_a = xy[:, 0], xy[:, 1]
        m = ((lon_a >= lon0 - 8) & (lon_a <= lon1 + 8) &
             (lat_a >= lat0 - 8) & (lat_a <= lat1 + 8))
        if m.sum() >= 2:
            ax.fill(lon_a[m], lat_a[m], color='#efe9dc', zorder=1)
    for seg in PLATES:
        xy = np.array([(sx(p[0]), p[1]) for p in seg])
        lon_a, lat_a = xy[:, 0], xy[:, 1]
        m = ((lon_a >= lon0 - 4) & (lon_a <= lon1 + 4) &
             (lat_a >= lat0 - 4) & (lat_a <= lat1 + 4))
        if m.sum() >= 2:
            ax.plot(lon_a[m], lat_a[m], color='#8a8a8a', lw=1.0, zorder=2)

# ------------------------------------------------------------ сбор данных
def gather():
    """Для каждого события: пункты ГНСС и TG (все скачанные + детекции)."""
    w = pd.read_csv(f'{BASE}/world_cases_steps.csv')
    es = pd.read_csv(f'{BASE}/events_steps.csv')
    kam = pd.read_csv(f'{BASE}/kam_distance_steps.csv')
    th = pd.read_csv(f'{BASE}/tohoku_gnss.csv')
    data = {}
    for e in EVENTS:
        gn, tg = [], []
        sub = w[w.event == e['name']]
        for _, r in sub[sub.kind == 'GNSS-U'].iterrows():
            if r.code not in NGL.index: continue
            gn.append(dict(kind='ГНСС', code=str(r.code),
                           lat=float(NGL.loc[r.code, 'lat']),
                           lon=float(NGL.loc[r.code, 'lon']),
                           dist=float(r.dist_km), step=r.step, sigma=r.sigma,
                           det=bool(r.det), post=r.post_trend, src='world'))
        for _, r in sub[sub.kind == 'TG-RSL'].iterrows():
            tid = int(r.code)
            row = PSL[PSL.station == tid]
            if not len(row): continue
            tg.append(dict(kind='TG', code=str(row.iloc[0]['name']),
                           tid=tid, lat=float(row.iloc[0].lat),
                           lon=float(row.iloc[0].lon), dist=float(r.dist_km),
                           step=r.step, sigma=r.sigma, det=bool(r.det),
                           post=r.post_trend, src='world'))
        if e['name'] == 'Камчатка 2025':
            kc = pd.read_csv(f'{BASE}/data/kam_candidates.csv').set_index('code')
            for _, r in kam.iterrows():
                if r.code not in kc.index: continue
                gn.append(dict(kind='ГНСС', code=r.code, lat=float(kc.loc[r.code, 'lat']),
                               lon=float(kc.loc[r.code, 'lon']), dist=float(r.dist),
                               step=r.dU, sigma=r.sdU, det=bool(r.detect),
                               post=np.nan, src='kam'))
            for _, r in es[(es.event == 'Камчатка 2025') & (es.kind == 'TG')].iterrows():
                row = PSL[PSL.station == int(r.id)]
                if not len(row): continue
                tg.append(dict(kind='TG', code=str(row.iloc[0]['name']), tid=int(r.id),
                               lat=float(row.iloc[0].lat), lon=float(row.iloc[0].lon),
                               dist=float(r.dist_km), step=r.step, sigma=r.step_sig,
                               det=bool(abs(r.step) > max(3*r.step_sig, 25)) if pd.notna(r.step) else False,
                               post=r.post_trend, src='kam'))
        # --- дальнее поле из глобального скана (13_farfield.py):
        # подтверждённые (детекция + когерентность) дальние пункты
        ff_path = f'{BASE}/farfield_steps.csv'
        if os.path.exists(ff_path):
            ff = pd.read_csv(ff_path)
            ff = ff[(ff.kind == 'pick') & (ff.det == True) &
                    (ff.coherent == True) & (ff.event == e['name'])]
            # порог закона затухания (10x прогноза) — как в 13_farfield.py
            fit0 = json.load(open(f'{BASE}/distance_fit.json'))
            law0 = lambda rr, mw: fit0['b0H'] * rr ** fit0['slopeH'] * \
                10 ** (0.701 * (mw - 8.8))
            ff = ff[ff.apply(lambda q: abs(q['step']) <=
                             10 * law0(q['dist_km'], q['mw']), axis=1)]
            for _, r in ff.iterrows():
                gn.append(dict(kind='ГНСС', code=str(r.code), lat=float(r.lat),
                               lon=float(r.lon), dist=float(r.dist_km),
                               step=r.step, sigma=r.sigma, det=True,
                               post=np.nan, src='far'))
        if e['name'] == 'Тохоку 2011':
            for _, r in th.iterrows():
                gn.append(dict(kind='ГНСС', code=r.code, lat=r.lat, lon=r.lon,
                               dist=r.dist_km, step=r.step, sigma=r.sigma,
                               det=bool(r.det), post=np.nan, src='tohoku'))
            for _, r in es[(es.event == 'Тохоку 2011') & (es.kind == 'TG')].iterrows():
                row = PSL[PSL.station == int(r.id)]
                if not len(row): continue
                tg.append(dict(kind='TG', code=str(row.iloc[0]['name']), tid=int(r.id),
                               lat=float(row.iloc[0].lat), lon=float(row.iloc[0].lon),
                               dist=float(r.dist_km), step=r.step, sigma=r.step_sig,
                               det=bool(abs(r.step) > max(3*r.step_sig, 25)) if pd.notna(r.step) else False,
                               post=r.post_trend, src='kam'))
        # дубликаты (мир+кам): оставить строку с заполненной ступенью
        for lst in (gn, tg):
            seen = {}
            for x in lst:
                key = x['code']
                if key not in seen or (pd.isna(seen[key]['step']) and pd.notna(x['step'])):
                    seen[key] = x
            lst[:] = list(seen.values())
        data[e['code']] = dict(ev=e, gnss=gn, tg=tg)
    return data

def tau_of(step, post):
    """Время затухания: |step/post_trend| при восстановительном тренде."""
    if pd.isna(step) or pd.isna(post) or post == 0: return np.nan, False
    if np.sign(post) == np.sign(step): return np.nan, False   # не восстанавливается
    t = abs(step / post)
    return (t, True) if t < 30 else (np.nan, True)

# ------------------------------------------------------------ блок 2: карты
def extent_for(ev_x, ev, gn, tg):
    pts = gn + tg
    lats = [p['lat'] for p in pts] + [ev['lat']]
    xs = [p['x'] for p in pts] + [ev_x]
    dlat = max(max(abs(np.array(lats) - ev['lat'])) + 2.4, 3.5)
    dlon = max(max(abs(np.array(xs) - ev_x)) + 2.4, 3.5)
    dlon = min(dlon / max(math.cos(math.radians(ev['lat'])), 0.35), 45)
    dlat = min(dlat, 26)
    return (ev_x - dlon, ev_x + dlon,
            max(ev['lat'] - dlat, -78), min(ev['lat'] + dlat, 82))

def sx_of(shift):
    return (lambda x: x - 360 if (shift and x > 140) else x)

def fig_map(rec):
    ev, gn, tg = rec['ev'], rec['gnss'], rec['tg']
    # --- единая система координат: сначала решаем сдвиг, потом всё переводим
    all_lons = [p['lon'] for p in gn + tg] + [ev['lon']]
    shift = (max(all_lons) - min(all_lons) > 180)  # пересечение антимеридиана
    sx = sx_of(shift)
    ev_x = sx(ev['lon'])
    for p in gn + tg:
        p['x'] = sx(p['lon'])
    lon0, lon1, lat0, lat1 = extent_for(ev_x, ev, gn, tg)
    fig, ax = plt.subplots(figsize=(8.0, 6.9))
    fig.subplots_adjust(left=0.09, right=0.985, top=0.895, bottom=0.135)
    draw_base(ax, lon0, lon1, lat0, lat1, shift)
    gdet = [p for p in gn if p['det'] and pd.notna(p['step'])]
    tdet = [p for p in tg if p['det'] and pd.notna(p['step'])]
    sc_g = max([abs(p['step']) for p in gdet] or [0]) or 1
    span_deg = (lon1 - lon0 + lat1 - lat0) / 2
    kdeg = span_deg * 0.17 / max(sc_g, 1)      # градусов на 1 мм
    for p in gn + tg:
        x, y = p['x'], p['lat']
        if not (lon0 <= x <= lon1 and lat0 <= y <= lat1): continue
        is_gn = p['kind'] == 'ГНСС'
        if pd.isna(p['step']):
            ax.scatter([x], [y], s=15 if is_gn else 40,
                       color='#b5b5b5', marker='o' if is_gn else 's',
                       zorder=6, linewidths=0.4, edgecolor='k')
            continue
        L = abs(p['step']) * kdeg
        up = p['step'] > 0
        col = '#c1121f' if up else '#2868b0'
        ax.annotate('', xy=(x, y + L if up else y - L), xytext=(x, y),
                    arrowprops=dict(arrowstyle='-|>', color=col, lw=1.6,
                                    shrinkA=0, shrinkB=0), zorder=7)
        ax.scatter([x], [y], s=14 if is_gn else 44,
                   color=col, marker='o' if is_gn else 's',
                   edgecolor='k', linewidths=0.5, zorder=8)
        if p['det']:
            off = (L if up else -L)
            ax.annotate(f"{p['code']}\n{p['step']:+.0f} мм",
                        xy=(x, y + off), xytext=(x + 0.5, y + off),
                        fontsize=6.6, zorder=9, va='center',
                        bbox=dict(fc='white', alpha=0.75, ec='none', pad=0.5))
    ax.scatter([ev_x], [ev['lat']], marker='*', s=430, color='#c1121f',
               edgecolor='k', linewidths=0.8, zorder=10)
    from matplotlib.patches import Circle
    r_gnss = r_tg = None
    if gdet:
        r_gnss = max(p['dist'] for p in gdet)
        rdeg = r_gnss / 111.32 / max(math.cos(math.radians(ev['lat'])), 0.35)
        ax.add_patch(Circle((ev_x, ev['lat']), rdeg, fill=False,
                            ec='#c1121f', lw=1.8, zorder=5, alpha=0.9))
    if tdet:
        r_tg = max(p['dist'] for p in tdet)
        rdeg = r_tg / 111.32 / max(math.cos(math.radians(ev['lat'])), 0.35)
        ax.add_patch(Circle((ev_x, ev['lat']), rdeg, fill=False,
                            ec='#2868b0', lw=1.8, ls='--', zorder=5, alpha=0.9))
    ax.set_xlim(lon0, lon1); ax.set_ylim(lat0, lat1)
    ax.set_xlabel('Долгота, °'); ax.set_ylabel('Широта, °')
    fig.suptitle(f"{ev['name']}  M{ev['mw']:.1f}: ступени пунктов и радиус "
                 "влияния", fontsize=12, fontweight='bold')
    handles = [
        Line2D([], [], marker='*', color='none', mfc='#c1121f', mec='k', ms=14,
               label='эпицентр'),
        Line2D([], [], marker='o', color='none', mfc='#c1121f', mec='k', ms=7,
               label='ГНСС (стрелка = ступень)'),
        Line2D([], [], marker='s', color='none', mfc='#2868b0', mec='k', ms=7,
               label='мареограф PSMSL'),
        Line2D([], [], color='#c1121f', lw=1.8, label='радиус влияния ГНСС'),
        Line2D([], [], color='#2868b0', lw=1.8, ls='--', label='радиус влияния TG'),
        Line2D([], [], color='#8a8a8a', lw=1.0, label='границы плит (Bird, 2003)')]
    ax.legend(handles=handles, loc='lower left', fontsize=7.5, framealpha=0.92)
    note = []
    if gdet: note.append(f"ГНСС: ступень у {len(gdet)} пунктов, "
                         f"максимум {r_gnss:.0f} км")
    if tdet: note.append(f"мареографы: {len(tdet)}, максимум {r_tg:.0f} км")
    far = [p for p in gn + tg if p['det'] and
           not (lon0 <= p['x'] <= lon1 and lat0 <= p['lat'] <= lat1)]
    if far:
        f0 = max(far, key=lambda p: p['dist'])
        note.append(f"вне фрагмента: {f0['code']} ({f0['dist']:.0f} км)")
    if not note: note.append('значимых ступеней нет (данные-пробелы)')
    fig.text(0.01, 0.012, '; '.join(note), ha='left', fontsize=7.6,
             bbox=dict(fc='white', alpha=0.9, ec='none', pad=1.5))
    fig.savefig(f"{OUT}/{ev['code']}_map.png", dpi=100)
    plt.close(fig)

# ------------------------------------------------------------ блок 3: ступени
def fig_steps(rec):
    ev, gn, tg = rec['ev'], rec['gnss'], rec['tg']
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(7.6, 7.4), sharex=True)
    fig.suptitle(f"{ev['name']}  M{ev['mw']:.1f}: ступень vs расстояние от эпицентра",
                 fontsize=12.5, fontweight='bold')
    for ax, pts, ttl, col in ((a1, gn, 'ГНСС (высота)', '#c1121f'),
                              (a2, tg, 'Мареографы (RSL)', '#2868b0')):
        dd = [p for p in pts if pd.notna(p['step'])]
        if not dd:
            ax.text(0.5, 0.5, 'нет данных (пробелы фондов до события)',
                    transform=ax.transAxes, ha='center', fontsize=10, color='#555')
            ax.set_title(ttl, fontsize=10.5, loc='left')
            continue
        det = [p for p in dd if p['det']]
        nod = [p for p in dd if not p['det']]
        if nod:
            ax.scatter([p['dist'] for p in nod], [p['step'] for p in nod],
                       s=26, color=col, alpha=0.30, linewidths=0, zorder=4)
        if det:
            ax.errorbar([p['dist'] for p in det], [p['step'] for p in det],
                        yerr=[p['sigma'] for p in det], fmt='o', ms=6,
                        color=col, ecolor=col, elinewidth=0.9, capsize=0, zorder=6)
        ax.axhline(0, color='k', lw=0.7)
        ax.set_title(ttl, fontsize=10.5, loc='left')
        ax.grid(alpha=0.3)
        ax.set_ylabel('Ступень, мм')
        xmax = max(p['dist'] for p in dd) * 1.35
        for i, p in enumerate(pick_labels(dd, n=9)):
            nm = p['code'] if p['kind'] == 'ГНСС' else p['code'][:18]
            smart_label(ax, p['dist'], p['step'],
                        f"{nm} {p['step']:+.0f}", xmax, alt=i)
        r = max(p['dist'] for p in det) if det else None
        if r:
            ax.axvline(r, color=col, ls=':', lw=1.1)
            ax.text(0.99, 0.03, f'радиус значимой ступени: {r:.0f} км',
                    transform=ax.transAxes, ha='right', va='bottom', fontsize=8.5,
                    color=col, fontweight='bold',
                    bbox=dict(fc='white', alpha=0.9, ec=col, lw=0.6, pad=2))
    a2.set_xlabel('Расстояние от эпицентра, км')
    a2.set_xscale('log'); a1.set_xscale('log')
    plain_log_ticks(a1, 'x', (10, 30, 100, 300, 1000, 3000))
    plain_log_ticks(a2, 'x', (10, 30, 100, 300, 1000, 3000))
    fig.subplots_adjust(left=0.105, right=0.985, top=0.92, bottom=0.075, hspace=0.17)
    fig.savefig(f"{OUT}/{ev['code']}_steps.png", dpi=100)
    plt.close(fig)

# ------------------------------------------------------------ блок 4: затухание
def fig_decay(rec):
    ev, gn, tg = rec['ev'], rec['gnss'], rec['tg']
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(7.6, 7.4), sharex=True)
    fig.suptitle(f"{ev['name']}  M{ev['mw']:.1f}: время затухания скачка "
                 r'$\tau = |U_{\rm step} / v_{\rm post}|$', fontsize=12.5,
                 fontweight='bold')
    for ax, pts, ttl in ((a1, gn, 'ГНСС (высота)'), (a2, tg, 'Мареографы (RSL)')):
        pts_tau = []
        n_nopost = 0
        for p in pts:
            if pd.isna(p['step']) or not p['det']: continue
            if pd.isna(p.get('post', np.nan)):
                n_nopost += 1; continue        # пост-тренд не оценивался
            t, recov = tau_of(p['step'], p.get('post', np.nan))
            pts_tau.append((p, t, recov))
        ax.set_title(ttl, fontsize=10.5, loc='left')
        ax.grid(alpha=0.3)
        ax.set_ylabel(r'$\tau$, лет')
        if not pts_tau:
            msg = ('нет значимых ступеней' if not n_nopost else
                   f'значимые ступени есть, но пост-тренды не оценивались '
                   f'({n_nopost} пунктов)')
            ax.text(0.5, 0.5, msg, transform=ax.transAxes, ha='center',
                    fontsize=10, color='#555')
            continue
        xmax = max(p['dist'] for p, _, _ in pts_tau) * 1.35
        for p, t, recov in pts_tau:
            if pd.isna(t):
                # тренд в тот же знак (уплотнение) или тренд ~ 0
                ax.scatter([p['dist']], [5.6], marker='v', s=52, color='#555',
                           zorder=6)
            else:
                ax.scatter([p['dist']], [min(t, 5.0)], s=46, color='#6a994e',
                           edgecolor='k', linewidths=0.4, zorder=6)
        # подписи: 9 самых крупных ступеней + самая дальняя
        det_all = [dict(dist=q[0]['dist'], step=q[0]['step'], det=True,
                        code=q[0]['code'], kind=q[0]['kind'],
                        _obj=q[0]) for q in pts_tau]
        lbl_objs = [x['_obj'] for x in pick_labels(det_all, n=9)]
        for i, p in enumerate(lbl_objs):
            match = [q for q in pts_tau if q[0] is p][0]
            t, recov = match[1], match[2]
            nm = p['code'] if p['kind'] == 'ГНСС' else p['code'][:18]
            if pd.isna(t):
                txt = f"{nm} не восст.{'' if recov else ' (тренд ~0)'}"
                smart_label(ax, p['dist'], 5.6, txt, xmax, col='#555', alt=i)
            else:
                smart_label(ax, p['dist'], min(t, 5.0), f"{nm} {t:.1f} л.",
                            xmax, col='#2d5a27', alt=i)
        ax.axhline(5.0, color='#888', ls=':', lw=1.0)
        ax.text(0.99, 0.97, ('галочки — ступень не восстанавливается '
                             '(тренд в ту же сторону или ~0)'
                             + (f'; без оценки пост-тренда: {n_nopost}' if n_nopost else '')),
                transform=ax.transAxes, ha='right', va='top', fontsize=7.2,
                color='#555')
        ax.set_ylim(-0.4, 6.4)
    a2.set_xlabel('Расстояние от эпицентра, км')
    for ax in (a1, a2):
        ax.set_xscale('log')
        plain_log_ticks(ax, 'x', (10, 30, 100, 300, 1000, 3000))
    fig.subplots_adjust(left=0.105, right=0.985, top=0.92, bottom=0.075, hspace=0.17)
    fig.savefig(f"{OUT}/{ev['code']}_decay.png", dpi=100)
    plt.close(fig)

# ------------------------------------------------------------ блок 5a: ряды
def fig_series(rec):
    ev, gn, tg = rec['ev'], rec['gnss'], rec['tg']
    gn_pick = sorted([p for p in gn if pd.notna(p['step']) and p['det']],
                     key=lambda p: p['dist'])[:3]
    if not gn_pick:
        gn_pick = sorted([p for p in gn if pd.notna(p['step'])],
                         key=lambda p: p['dist'])[:2]
    tg_pick = sorted([p for p in tg if pd.notna(p['step']) and p['det']],
                     key=lambda p: p['dist'])[:2]
    if not tg_pick:
        tg_pick = sorted([p for p in tg if pd.notna(p['step'])],
                         key=lambda p: p['dist'])[:2]
    nrow = len(gn_pick) + len(tg_pick)
    if nrow == 0:
        fig = plt.figure(figsize=(7.6, 2.6))
        fig.suptitle(f"{ev['name']}: рядов в открытых фондах нет (пробел данных)",
                     fontsize=11, fontweight='bold')
        fig.savefig(f"{OUT}/{ev['code']}_series.png", dpi=100)
        plt.close(fig); return
    fig, axes = plt.subplots(nrow, 1, figsize=(7.6, 2.1 * nrow + 1.0),
                             squeeze=False)
    fig.suptitle(f"{ev['name']}  M{ev['mw']:.1f}: примеры рядов "
                 "(вертикальная линия — момент события)", fontsize=11.5,
                 fontweight='bold')
    k = 0
    for p in gn_pick:
        ax = axes[k][0]; k += 1
        path = gnss_path(p['code'])
        if path is None:
            ax.text(0.5, 0.4, f"{p['code']}: файл ряда недоступен",
                    transform=ax.transAxes, ha='center', fontsize=9)
            continue
        g = read_tenv3(path)
        t, y = g.t.values, g.up.values * 1000
        ax.plot(t, y, '-', lw=0.6, color='#2868b0')
        ax.axvline(ev['ev'], color='#c1121f', lw=1.0)
        if pd.notna(p['step']) and p['det']:
            ax.annotate(f"ступень {p['step']:+.0f}±{p['sigma']:.0f} мм "
                        f"({p['dist']:.0f} км)", xy=(0.99, 0.92),
                        xycoords='axes fraction', ha='right', fontsize=8.5,
                        bbox=dict(fc='white', alpha=0.85, ec='none', pad=1))
        ax.set_ylabel(f"{p['code']}\nмм, высота", fontsize=8)
        ax.grid(alpha=0.3)
    for p in tg_pick:
        ax = axes[k][0]; k += 1
        path = tg_path(str(p['tid']))
        if path is None:
            ax.text(0.5, 0.4, f"{p['code']}: файл ряда недоступен",
                    transform=ax.transAxes, ha='center', fontsize=9)
            continue
        d = read_rlr(path)
        ax.plot(d.t, d.sl, '-', lw=0.7, color='#2868b0')
        ax.axvline(ev['ev'], color='#c1121f', lw=1.0)
        if pd.notna(p['step']) and p['det']:
            ax.annotate(f"ступень {p['step']:+.0f}±{p['sigma']:.0f} мм "
                        f"({p['dist']:.0f} км)", xy=(0.99, 0.92),
                        xycoords='axes fraction', ha='right', fontsize=8.5,
                        bbox=dict(fc='white', alpha=0.85, ec='none', pad=1))
        ax.set_ylabel(f"{p['code'][:22]}\nмм, RSL", fontsize=8)
        ax.grid(alpha=0.3)
    for ax in axes[:, 0]:
        ax.set_xlim(min(ax.get_xlim()[0], ev['ev'] - 6),
                    max(ax.get_xlim()[1], ev['ev'] + 6))
    fig.tight_layout(rect=[0, 0, 1, 0.94])
    fig.savefig(f"{OUT}/{ev['code']}_series.png", dpi=100)
    plt.close(fig)

# ------------------------------------------------------------ блок 5b: пост-тренды
def fig_post(rec):
    ev, gn, tg = rec['ev'], rec['gnss'], rec['tg']
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(7.6, 7.0), sharex=True)
    fig.suptitle(f"{ev['name']}  M{ev['mw']:.1f}: постсейсмический тренд vs "
                 "расстояние (зелёный — восстановление, красный — продолжение)",
                 fontsize=11.5, fontweight='bold')
    for ax, pts, ttl in ((a1, gn, 'ГНСС (высота)'), (a2, tg, 'Мареографы (RSL)')):
        ax.set_title(ttl, fontsize=10.5, loc='left')
        ax.grid(alpha=0.3)
        ax.set_ylabel('Пост-тренд, мм/год')
        got = [p for p in pts if pd.notna(p['step']) and p['det'] and
               pd.notna(p.get('post', np.nan))]
        if not got:
            ax.text(0.5, 0.5, 'нет значимых ступеней с оценкой пост-тренда',
                    transform=ax.transAxes, ha='center', fontsize=10, color='#555')
            continue
        xmax = max(p['dist'] for p in got) * 1.35
        for p in got:
            recov = (np.sign(p['post']) != np.sign(p['step']) and p['post'] != 0)
            ax.scatter([p['dist']], [p['post']], s=48,
                       color='#6a994e' if recov else '#c1121f',
                       edgecolor='k', linewidths=0.4, zorder=6)
        for i, p in enumerate(pick_labels(got, n=9)):
            nm = p['code'] if p['kind'] == 'ГНСС' else p['code'][:18]
            smart_label(ax, p['dist'], p['post'], f"{nm} {p['post']:+.0f}",
                        xmax, alt=i)
        ax.axhline(0, color='k', lw=0.7)
    a2.set_xlabel('Расстояние от эпицентра, км')
    for ax in (a1, a2):
        ax.set_xscale('log')
        plain_log_ticks(ax, 'x', (10, 30, 100, 300, 1000, 3000))
    fig.subplots_adjust(left=0.115, right=0.985, top=0.91, bottom=0.08, hspace=0.17)
    fig.savefig(f"{OUT}/{ev['code']}_post.png", dpi=100)
    plt.close(fig)

# ------------------------------------------------------------ блок 5c: таблица
def fig_table(rec):
    ev, gn, tg = rec['ev'], rec['gnss'], rec['tg']
    rows = []
    for p in sorted(gn, key=lambda q: q['dist']):
        if pd.isna(p['step']): continue
        t, _ = tau_of(p['step'], p.get('post', np.nan))
        rows.append(['ГНСС', p['code'], f"{p['dist']:.0f}",
                     f"{p['step']:+.1f}±{p['sigma']:.1f}",
                     'да' if p['det'] else 'нет',
                     f"{p['post']:+.1f}" if pd.notna(p.get('post', np.nan)) else '—',
                     f"{t:.1f}" if pd.notna(t) else '—'])
    for p in sorted(tg, key=lambda q: q['dist']):
        if pd.isna(p['step']): continue
        t, _ = tau_of(p['step'], p.get('post', np.nan))
        rows.append(['TG', p['code'][:26], f"{p['dist']:.0f}",
                     f"{p['step']:+.1f}±{p['sigma']:.1f}",
                     'да' if p['det'] else 'нет',
                     f"{p['post']:+.1f}" if pd.notna(p.get('post', np.nan)) else '—',
                     f"{t:.1f}" if pd.notna(t) else '—'])
    fig, ax = plt.subplots(figsize=(7.8, 0.42 * len(rows) + 1.6))
    ax.axis('off')
    fig.suptitle(f"{ev['name']}  M{ev['mw']:.1f}: ступени пунктов "
                 "(σ — погрешность; τ — время затухания, лет)", fontsize=11,
                 fontweight='bold')
    if rows:
        tab = ax.table(cellText=rows, colLabels=['Тип', 'Пункт', 'Расст., км',
                                                 'Ступень, мм', 'Значимо',
                                                 'Пост-тренд, мм/г', 'τ, лет'],
                       loc='center', cellLoc='center')
        tab.auto_set_font_size(False); tab.set_fontsize(7.8)
        tab.scale(1, 1.35)
        for (r, c), cell in tab.get_celld().items():
            if r == 0:
                cell.set_facecolor('#d9d9d9'); cell.set_text_props(weight='bold')
            elif c == 4 and rows[r-1][4] == 'да':
                cell.set_facecolor('#e8f2e4')
    else:
        ax.text(0.5, 0.5, 'рядов со ступенями нет (данные-пробелы)',
                transform=ax.transAxes, ha='center', fontsize=10, color='#555')
    fig.tight_layout(rect=[0, 0, 1, 0.90])
    fig.savefig(f"{OUT}/{ev['code']}_table.png", dpi=100)
    plt.close(fig)

# ------------------------------------------------------------ полный CSV
def full_csv(data):
    rows = []
    for code, rec in data.items():
        ev = rec['ev']
        for p in rec['gnss'] + rec['tg']:
            if pd.isna(p['step']): continue
            t, _ = tau_of(p['step'], p.get('post', np.nan))
            rows.append(dict(code=code, event=ev['name'], mw=ev['mw'],
                             kind=p['kind'], station=p['code'],
                             dist_km=round(p['dist'], 1),
                             step_mm=round(p['step'], 1),
                             sigma_mm=round(p['sigma'], 1) if pd.notna(p['sigma']) else '',
                             det=p['det'],
                             post_mm_yr=round(p['post'], 1) if pd.notna(p.get('post', np.nan)) else '',
                             tau_yr=round(t, 2) if pd.notna(t) else ''))
    df = pd.DataFrame(rows).sort_values(['code', 'kind', 'dist_km'])
    df.to_csv(f'{BASE}/event_steps_full.csv', index=False)
    print(f'event_steps_full.csv: {len(df)} строк')

if __name__ == '__main__':
    data = gather()
    idx = pd.DataFrame([dict(code=e['code'], name=e['name'], mw=e['mw'],
                             year=str(e['ev']).split('.')[0],
                             lat=e['lat'], lon=e['lon']) for e in EVENTS])
    idx.to_csv(f'{OUT}/events_index.csv', index=False)
    full_csv(data)
    for e in EVENTS:
        rec = data[e['code']]
        print(f"--- {e['code']} {e['name']}: ГНСС {len(rec['gnss'])} "
              f"(дет. {sum(1 for p in rec['gnss'] if p['det'])}), "
              f"TG {len(rec['tg'])} (дет. {sum(1 for p in rec['tg'] if p['det'])})")
        fig_map(rec); fig_steps(rec); fig_decay(rec)
        fig_series(rec); fig_post(rec); fig_table(rec)
    print('DONE: 6 рисунков на событие в fig/events/')
