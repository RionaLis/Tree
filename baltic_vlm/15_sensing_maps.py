#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
15_sensing_maps.py — карты «чувствительности» (стиль fig10) для каждого
события ансамбля (20 событий, эпоха ГНСС). На каждое событие:

  e##_gnss_h.png   — ГНСС, горизонтальный скачок (EN): векторы длиной ∝ dH,
                     цвет пункта по величине dH, модельные зоны 100/30/10 мм
                     (r(M) = r_K·10^(0.701(M−8.8))), границы плит;
  e##_gnss_u.png   — ГНСС, вертикальный скачок (U): радиаторы вверх/вниз,
                     зоны по вертикали (эталон Камчатки-2025: 200/285/410 км);
  e##_tg_local.png — мареографы региона: цвет = ступень RSL, зоны по
                     вертикальному масштабу (движение берега);
  e##_tg_world.png — мареографы всего мира: цвет = ступень RSL в отдалённых
                     акваториях (радиусы не рисуются, порог 3σ и ≥30 мм).

Дополнительно: en_steps.csv (горизонтальные ступени EN по всем пунктам),
tg_global_steps.csv (ступени RSL по всем постам PSMSL мира, все события).
Кэш: en_steps.csv / tg_global_steps.csv используются при повторных запусках,
сырые ряды не хранятся (скачиваются во временный каталог и удаляются).
"""
import os, json, math, glob, sys
import numpy as np
import pandas as pd
import runpy
import concurrent.futures as cf

import matplotlib
matplotlib.use('Agg')
matplotlib.rcParams['font.family'] = 'DejaVu Sans'
import matplotlib.pyplot as plt
from matplotlib.ticker import FixedLocator, NullFormatter, ScalarFormatter
from matplotlib.lines import Line2D
from matplotlib.patches import Circle, Patch

os.environ.setdefault('MPLCONFIGDIR', '/tmp/mpl')
BASE = os.path.dirname(os.path.abspath(__file__))
OUT = f'{BASE}/fig/events'
os.makedirs(OUT, exist_ok=True)

_08 = runpy.run_path(f'{BASE}/08_world_cases.py', run_name='not_main')
(read_tenv3, read_rlr, gnss_path, tg_path, hav_km, fetch,
 irls_huber, ar1_neff, design4, step_monthly, PSMSL_URL, NGL_URL,
 TG_DIR) = (_08['read_tenv3'], _08['read_rlr'], _08['gnss_path'], _08['tg_path'],
            _08['hav_km'], _08['fetch'], _08['irls_huber'], _08['ar1_neff'],
            _08['design4'], _08['step_monthly'], _08['PSMSL_URL'], _08['NGL_URL'],
            _08['TG_DIR'])

_14 = runpy.run_path(f'{BASE}/14_event_figures.py', run_name='not_main')
EVENTS = _14['EVENTS']
gather = _14['gather']
extent_for = _14['extent_for']
draw_base = _14['draw_base']
tau_of = _14['tau_of']
DATA = _14['DATA'] if 'DATA' in _14 else None

FIT = json.load(open(f'{BASE}/distance_fit.json'))
SLOPE = FIT['slopeH']                       # −1.07
R_H_K = dict(r100=390.0, r30=470.0, r10=1309.0)   # Камчатка-2025, горизонталь
R_U_K = dict(r100=200.0, r30=285.0, r10=410.0)    # Камчатка-2025, вертикаль
B0H = FIT['b0H']

def r_M(r_k, mw):
    """Масштабирование эталонного радиуса по магнитуде (u ∝ √M0)."""
    return r_k * 10 ** (0.701 * (mw - 8.8))

def km2deg(r_km, lat):
    dlat = r_km / 111.32
    dlon = r_km / (111.32 * math.cos(math.radians(lat)))
    return dlat, dlon

def zone_circles(ax, epi, radii, colors, labels, alphas=None):
    th = np.linspace(0, 2*np.pi, 300)
    for r, col, lbl, al in zip(radii, colors, labels,
                               alphas or [0.12]*len(radii)):
        dlat, dlon = km2deg(r, epi[0])
        ax.fill(epi[1] + dlon*np.cos(th), epi[0] + dlat*np.sin(th),
                color=col, alpha=al, zorder=2, linewidth=0)
        ax.plot(epi[1] + dlon*np.cos(th), epi[0] + dlat*np.sin(th),
                color=col, lw=1.2, zorder=3, alpha=0.9)

# ------------------------------------------------- ступени EN по файлам
def step_component(t, y, ev):
    """Ступень одной компоненты: та же схема, что step_daily в 08."""
    out = dict(step=np.nan, sigma=np.nan)
    pre = (t >= ev - 4.0) & (t <= ev - 0.4)
    if len(t) < 30 or t.min() > ev + 0.5 or t.max() < ev + 0.1:
        return out, 'мало данных'
    if pre.sum() < 80:
        w1 = (t >= ev - 0.35) & (t <= ev - 0.02)
        if w1.sum() < 8:
            w1 = (t >= ev - 0.9) & (t <= ev - 0.02)
            if w1.sum() < 4: return out, 'мало данных до события'
        w2 = (t >= ev + 0.02) & (t <= ev + 0.35)
        if w2.sum() < 8:
            w2 = (t >= ev + 0.02) & (t <= ev + 0.55)
            if w2.sum() < 4: return out, 'мало данных после события'
        step = float(np.median(y[w2]) - np.median(y[w1]))
        dv = np.diff(y); s = 1.4826*np.median(np.abs(dv-np.median(dv)))/math.sqrt(2)
        sig = s*math.sqrt(1/w1.sum()+1/w2.sum())
        return dict(step=step, sigma=sig), 'медианные разности'
    beta, s = irls_huber(design4(t[pre]), y[pre])
    res = y - design4(t) @ beta
    rpre = res[(t >= ev-0.4) & (t <= ev-0.1)]
    rpos = res[(t >= ev+0.10) & (t <= ev+0.45)]
    if len(rpos) < 5:
        rpos = res[(t >= ev+0.10) & (t <= ev+0.9)]
        if len(rpos) < 4: return out, 'пробел данных у события'
    ne = max(ar1_neff(rpre), 1)
    sig = s*math.sqrt(1/ne + 1/max(ar1_neff(rpos), 1))
    step = float(np.median(rpos) - np.median(rpre))
    return dict(step=step, sigma=sig), 'ок'

def compute_en(rec):
    """Горизонтальные ступени (dE, dN, dH) по файлам станций события."""
    ev = rec['ev']
    out = []
    for p in rec['gnss']:
        if p.get('src') == 'kam':    # камчатская сеть уже посчитана в 05
            continue
        path = gnss_path(p['code'])
        if path is None: continue
        try:
            g = read_tenv3(path)
        except Exception:
            continue
        if len(g) < 30: continue
        se, fe = step_component(g.t.values, g.e.values * 1000, ev['ev'])
        sn, fn = step_component(g.t.values, g.n.values * 1000, ev['ev'])
        if pd.isna(se['step']) or pd.isna(sn['step']): continue
        dE, dN = se['step'], sn['step']
        sH = math.hypot(se['sigma'], sn['sigma'])
        dH = math.hypot(dE, dN)
        out.append(dict(event=ev['name'], mw=ev['mw'], code=p['code'],
                        lat=p['lat'], lon=p['lon'], dist_km=round(p['dist'], 1),
                        dE=dE, sdE=se['sigma'], dN=dN, sdN=sn['sigma'],
                        dH=dH, sH=sH, flag=fe if fe == fn else fe + '/' + fn))
    return pd.DataFrame(out)

def en_all():
    """EN для всех событий: кэш en_steps.csv + досчёт недостающего."""
    cache_p = f'{BASE}/en_steps.csv'
    data = gather()
    cache = (pd.read_csv(cache_p) if os.path.exists(cache_p)
             else pd.DataFrame())
    new = []
    for e in EVENTS:
        rec = data[e['code']]
        have = set(cache[cache.event == e['name']].code) if len(cache) else set()
        codes = {p['code'] for p in rec['gnss'] if p.get('src') != 'kam'}
        missing = codes - have
        if missing:
            df = compute_en(rec)
            if len(df):
                df = df[~df.code.isin(have)]
                if len(df): new.append(df)
            print(f"  EN {e['name']}: посчитано {len(df)} "
                  f"(в кэше {len(codes & have)})")
    if new:
        cache = pd.concat([cache] + new, ignore_index=True)
        cache = cache.drop_duplicates(subset=['event', 'code'], keep='last')
        cache.to_csv(cache_p, index=False)
    print(f'en_steps.csv: {len(cache)} строк')
    return cache, data

# ------------------------------------------------- глобальный скан TG
def tg_global():
    """Ступени RSL по всем постам PSMSL мира для всех событий."""
    cache_p = f'{BASE}/tg_global_steps.csv'
    psl = pd.read_csv(f'{BASE}/data/psmsl_stations.csv').dropna(subset=['lat', 'lon'])
    psl['station'] = psl['station'].astype(int)
    cache = (pd.read_csv(cache_p) if os.path.exists(cache_p)
             else pd.DataFrame())
    have = set(zip(cache.event, cache.station)) if len(cache) else set()
    TMPD = '/tmp/psmsl_all'
    os.makedirs(TMPD, exist_ok=True)
    # --- скачивание недостающих файлов (один раз на сессию)
    need = []
    for _, r in psl.iterrows():
        tid = r['station']
        p = f'{TMPD}/{tid}.rlrdata'
        if not os.path.exists(p):
            need.append((str(tid), f'{PSMSL_URL}/{tid}.rlrdata', p))
    if need:
        print(f'PSMSL: докачка {len(need)} постов во временный каталог...')
        with cf.ThreadPoolExecutor(10) as ex:
            list(ex.map(lambda j: fetch(j[1], j[2]), need))
        got = sum(1 for _, _, p in need
                  if os.path.exists(p) and os.path.getsize(p) > 500)
        print(f'  доступно файлов: {got}/{len(need)}')
    # --- расчёт
    rows = list(cache.to_dict('records')) if len(cache) else []
    todo = []
    series = {}
    for _, r in psl.iterrows():
        tid = r['station']
        p = f'{TMPD}/{tid}.rlrdata'
        if not os.path.exists(p) or os.path.getsize(p) < 500: continue
        try:
            d = read_rlr(p)
        except Exception:
            continue
        if len(d) < 30: continue
        series[tid] = d
        for e in EVENTS:
            if (e['name'], tid) in have: continue
            todo.append((e, r, tid, d))
    print(f'PSMSL: расчёт {len(todo)} пар «событие–пост»...')
    for k, (e, r, tid, d) in enumerate(todo):
        if k % 3000 == 0 and k:
            print(f'  {k}/{len(todo)}')
        res, fl = step_monthly(d.t.values, d.sl.values, e['ev'])
        dist = hav_km((e['lat'], e['lon']), (r.lat, r.lon))
        rows.append(dict(event=e['name'], mw=e['mw'], station=tid,
                         name=str(r['name'])[:28], lat=r.lat, lon=r.lon,
                         dist_km=round(dist, 1), step=res['step'],
                         sigma=res['sigma'], det=bool(res['det']), flag=fl))
    df = pd.DataFrame(rows)
    df.to_csv(cache_p, index=False)
    print(f'tg_global_steps.csv: {len(df)} строк')
    return df

# ------------------------------------------------- вспом. отрисовка
def base_map(ax, lon0, lon1, lat0, lat1, shift=False):
    ax.set_facecolor('#e8eff5')
    draw_base(ax, lon0, lon1, lat0, lat1, shift)

def setup_extent(ax, lon0, lon1, lat0, lat1):
    ax.set_xlim(lon0, lon1); ax.set_ylim(lat0, lat1)
    ax.set_xlabel('Долгота, °'); ax.set_ylabel('Широта, °')

def color_of(val, det):
    if not det or pd.isna(val): return '0.75'
    if val > 100: return '#c1121f'
    if val > 30: return '#e9793c'
    if val > 10: return '#d9b424'
    return '#9fb8c4'

BINS_H = [Patch(fc='#c1121f', label='> 100 мм'),
          Patch(fc='#e9793c', label='30–100 мм'),
          Patch(fc='#d9b424', label='10–30 мм'),
          Patch(fc='#9fb8c4', label='6–10 мм'),
          Patch(fc='0.75', label='ниже порога')]

def zones_note(h_or_u, kind):
    if h_or_u == 'h':
        return ('зоны: эталон Камчатки-2025 (100/30/10 мм = 390/470/1309 км), '
                'масштаб r(M) = r_K·10^(0.701·(M−8.8))')
    return ('зоны: эталон Камчатки-2025 по вертикали (200/285/410 км), '
            'тот же закон масштабирования')

# ------------------------------------------------- карта ГНСС-EN
def fig_gnss_h(rec, en):
    ev = rec['ev']
    pts = rec['gnss']
    enmap = {r.code: r for _, r in en.iterrows()} if len(en) else {}
    kam = pd.read_csv(f'{BASE}/kam_distance_steps.csv')
    items = []
    for p in pts:
        if p.get('src') == 'kam':
            row = kam[kam.code == p['code']]
            if not len(row) or pd.isna(row.iloc[0].dH): continue
            row = row.iloc[0]
            items.append(dict(code=p['code'], lat=p['lat'], lon=p['lon'],
                              dist=p['dist'], dH=row.dH, dE=row.dE, dN=row.dN,
                              sH=row.sdE, det=bool(row.detect)))
        else:
            r = enmap.get(p['code'])
            if r is None: continue
            items.append(dict(code=p['code'], lat=p['lat'], lon=p['lon'],
                              dist=p['dist'], dH=r.dH, dE=r.dE, dN=r.dN,
                              sH=r.sH, det=bool(r.dH > max(3*r.sH, 6))))
    shift = (max([p['lon'] for p in pts] + [ev['lon']]) -
             min([p['lon'] for p in pts] + [ev['lon']]) > 180)
    sx = (lambda x: x - 360 if (shift and x > 140) else x)
    ex = sx(ev['lon'])
    for it in items: it['x'] = sx(it['lon'])
    lon0, lon1, lat0, lat1 = extent_for(ex, ev, items, items)
    fig, ax = plt.subplots(figsize=(8.0, 6.9))
    fig.subplots_adjust(left=0.09, right=0.985, top=0.905, bottom=0.105)
    base_map(ax, lon0, lon1, lat0, lat1, shift)
    zones = [r_M(R_H_K['r100'], ev['mw']), r_M(R_H_K['r30'], ev['mw']),
             r_M(R_H_K['r10'], ev['mw'])]
    if ev['name'] == 'Камчатка 2025':
        zones = [R_H_K['r100'], R_H_K['r30'], R_H_K['r10']]
    zone_circles(ax, (ev['lat'], ex), zones,
                 ['#d7263d', '#e9793c', '#e6c229'],
                 ['>100 мм', '30–100 мм', '10–30 мм'])
    maxdH = max([abs(it['dH']) for it in items], default=100) or 100
    span = (lon1 - lon0 + lat1 - lat0) / 2
    kdeg = span * 0.17 / max(maxdH, 1)
    for it in items:
        if not (lon0 <= it['x'] <= lon1 and lat0 <= it['lat'] <= lat1): continue
        col = color_of(it['dH'], it['det'])
        if it['det'] and it['dH'] > 6:
            ax.annotate('', xy=(it['x'] + it['dE'] * kdeg,
                                it['lat'] + it['dN'] * kdeg),
                        xytext=(it['x'], it['lat']),
                        arrowprops=dict(arrowstyle='-|>', color=col, lw=1.5,
                                        shrinkA=0, shrinkB=0), zorder=7)
        ax.scatter([it['x']], [it['lat']], s=30 if it['det'] else 18, c=col,
                   edgecolors='k' if it['det'] else '0.6', linewidths=0.5,
                   zorder=8)
    ax.scatter([ex], [ev['lat']], marker='*', s=430, c='#7a0117',
               edgecolors='k', linewidths=0.8, zorder=10)
    setup_extent(ax, lon0, lon1, lat0, lat1)
    fig.suptitle(f"{ev['name']}  M{ev['mw']:.1f}: ГНСС — горизонтальный скачок (E,N)",
                 fontsize=12, fontweight='bold')
    h1 = [Line2D([], [], color='#7a0117', marker='*', ms=15, lw=0,
                 label='эпицентр'),
          Line2D([], [], color='k', lw=1.5, label=f'вектор (E,N), '
                 f'1° ≈ {maxdH:.0f} мм')]
    leg1 = ax.legend(handles=BINS_H, loc='upper right', fontsize=7.5,
                     title='|dH| = √(dE²+dN²)', title_fontsize=8.5,
                     framealpha=0.95)
    ax.add_artist(leg1)
    ax.legend(handles=h1, loc='lower left', fontsize=7.5, framealpha=0.95)
    ax.text(0.99, 0.01, 'зоны: эталон Камчатки-2025 (100/30/10 мм = '
            '390/470/1309 км),\nr(M) = r_K·10^(0.701·(M−8.8)); '
            f'векторы — {len(items)} пунктов',
            transform=ax.transAxes, ha='right', va='bottom', fontsize=7.2,
            bbox=dict(fc='white', alpha=0.9, ec='0.6', pad=2))
    fig.savefig(f"{OUT}/{ev['code']}_gnss_h.png", dpi=100)
    plt.close(fig)

# ------------------------------------------------- карта ГНСС-U
def fig_gnss_u(rec):
    ev = rec['ev']
    pts = [p for p in rec['gnss'] if pd.notna(p['step'])]
    shift = (max([p['lon'] for p in pts] + [ev['lon']]) -
             min([p['lon'] for p in pts] + [ev['lon']]) > 180) if pts else False
    sx = (lambda x: x - 360 if (shift and x > 140) else x)
    ex = sx(ev['lon'])
    for p in pts: p['x'] = sx(p['lon'])
    lon0, lon1, lat0, lat1 = extent_for(ex, ev, pts, [])
    fig, ax = plt.subplots(figsize=(8.0, 6.9))
    fig.subplots_adjust(left=0.09, right=0.985, top=0.905, bottom=0.105)
    base_map(ax, lon0, lon1, lat0, lat1, shift)
    zones = [r_M(R_U_K['r100'], ev['mw']), r_M(R_U_K['r30'], ev['mw']),
             r_M(R_U_K['r10'], ev['mw'])]
    if ev['name'] == 'Камчатка 2025':
        zones = [R_U_K['r100'], R_U_K['r30'], R_U_K['r10']]
    zone_circles(ax, (ev['lat'], ex), zones,
                 ['#d7263d', '#e9793c', '#e6c229'],
                 ['>100 мм', '30–100 мм', '10–30 мм'])
    maxU = max([abs(p['step']) for p in pts], default=100) or 100
    span = (lon1 - lon0 + lat1 - lat0) / 2
    kdeg = span * 0.17 / max(maxU, 1)
    for p in pts:
        if not (lon0 <= p['x'] <= lon1 and lat0 <= p['lat'] <= lat1): continue
        up = p['step'] > 0
        col = color_of(abs(p['step']), p['det'])
        if p['det'] and abs(p['step']) > 5:
            L = abs(p['step']) * kdeg
            ax.annotate('', xy=(p['x'], p['lat'] + L if up else p['lat'] - L),
                        xytext=(p['x'], p['lat']),
                        arrowprops=dict(arrowstyle='-|>', color=col, lw=1.5,
                                        shrinkA=0, shrinkB=0), zorder=7)
        ax.scatter([p['x']], [p['lat']], s=30 if p['det'] else 18, c=col,
                   edgecolors='k' if p['det'] else '0.6', linewidths=0.5,
                   zorder=8)
    ax.scatter([ex], [ev['lat']], marker='*', s=430, c='#7a0117',
               edgecolors='k', linewidths=0.8, zorder=10)
    setup_extent(ax, lon0, lon1, lat0, lat1)
    fig.suptitle(f"{ev['name']}  M{ev['mw']:.1f}: ГНСС — вертикальный скачок (U)",
                 fontsize=12, fontweight='bold')
    h1 = [Line2D([], [], color='#7a0117', marker='*', ms=15, lw=0,
                 label='эпицентр'),
          Line2D([], [], color='#c1121f', lw=1.8, label='вектор: поднятие'),
          Line2D([], [], color='#2868b0', lw=1.8, label='вектор: опускание')]
    leg1 = ax.legend(handles=BINS_H, loc='upper right', fontsize=7.5,
                     title='|dU|, мм', title_fontsize=8.5, framealpha=0.95)
    ax.add_artist(leg1)
    ax.legend(handles=h1, loc='lower left', fontsize=7.5, framealpha=0.95)
    ax.text(0.99, 0.01, 'зоны: эталон Камчатки-2025 по вертикали\n'
            '(200/285/410 км), тот же закон масштабирования; '
            f'пунктов с рядами: {len(pts)}',
            transform=ax.transAxes, ha='right', va='bottom', fontsize=7.2,
            bbox=dict(fc='white', alpha=0.9, ec='0.6', pad=2))
    fig.savefig(f"{OUT}/{ev['code']}_gnss_u.png", dpi=100)
    plt.close(fig)

# ------------------------------------------------- локальная карта TG
def fig_tg_local(rec):
    ev = rec['ev']
    pts = [p for p in rec['tg'] if pd.notna(p['step'])]
    pts_all = [p for p in rec['tg']]
    gn = [p for p in rec['gnss'] if pd.notna(p['step'])]
    if not pts_all:
        return   # постов в выборке нет вовсе
    shift = (max([p['lon'] for p in pts] + [ev['lon']]) -
             min([p['lon'] for p in pts] + [ev['lon']]) > 180)
    sx = (lambda x: x - 360 if (shift and x > 140) else x)
    ex = sx(ev['lon'])
    for p in pts_all + gn: p['x'] = sx(p['lon'])
    lon0, lon1, lat0, lat1 = extent_for(ex, ev, gn + pts_all, [])
    fig, ax = plt.subplots(figsize=(8.0, 6.9))
    fig.subplots_adjust(left=0.09, right=0.985, top=0.905, bottom=0.105)
    base_map(ax, lon0, lon1, lat0, lat1, shift)
    zones = [r_M(R_U_K['r100'], ev['mw']), r_M(R_U_K['r30'], ev['mw']),
             r_M(R_U_K['r10'], ev['mw'])]
    if ev['name'] == 'Камчатка 2025':
        zones = [R_U_K['r100'], R_U_K['r30'], R_U_K['r10']]
    zone_circles(ax, (ev['lat'], ex), zones,
                 ['#d7263d', '#e9793c', '#e6c229'],
                 ['>100 мм', '30–100 мм', '10–30 мм'])
    maxS = max([abs(p['step']) for p in pts], default=100) or 100
    span = (lon1 - lon0 + lat1 - lat0) / 2
    kdeg = span * 0.17 / max(maxS, 1)
    for p in gn:
        if not (lon0 <= p['x'] <= lon1 and lat0 <= p['lat'] <= lat1): continue
        up = p['step'] > 0
        col = '#c1121f' if up else '#2868b0'   # направление, не величина
        if p['det'] and abs(p['step']) > 5:
            L = abs(p['step']) * kdeg
            ax.annotate('', xy=(p['x'], p['lat'] + L if up else p['lat'] - L),
                        xytext=(p['x'], p['lat']),
                        arrowprops=dict(arrowstyle='-|>', color=col, lw=1.3,
                                        shrinkA=0, shrinkB=0), zorder=7)
        ax.scatter([p['x']], [p['lat']], s=20, c=col, alpha=0.8,
                   edgecolors='0.5', linewidths=0.4, zorder=6)
    for p in pts_all:
        if not (lon0 <= p['x'] <= lon1 and lat0 <= p['lat'] <= lat1): continue
        if pd.isna(p['step']):
            ax.scatter([p['x']], [p['lat']], s=52, marker='s', c='0.75',
                       edgecolors='0.5', linewidths=0.6, zorder=9)
            ax.annotate(f"{p['code'][:20]}\n(ряд обрыв/пробел)",
                        xy=(p['x'], p['lat']), xytext=(5, 5),
                        textcoords='offset points', fontsize=6.4, zorder=10,
                        color='#555',
                        bbox=dict(fc='white', alpha=0.8, ec='none', pad=0.5))
            continue
        up = p['step'] > 0
        col = color_of(abs(p['step']), p['det'])
        if p['det'] and abs(p['step']) > 5:
            L = abs(p['step']) * kdeg
            ax.annotate('', xy=(p['x'], p['lat'] + L if up else p['lat'] - L),
                        xytext=(p['x'], p['lat']),
                        arrowprops=dict(arrowstyle='-|>', color=col, lw=1.6,
                                        shrinkA=0, shrinkB=0), zorder=8)
        ax.scatter([p['x']], [p['lat']], s=52, marker='s', c=col,
                   edgecolors='k', linewidths=0.6, zorder=9)
        if p['det']:
            ax.annotate(f"{p['code'][:20]}\n{p['step']:+.0f} мм",
                        xy=(p['x'], p['lat']), xytext=(5, 5),
                        textcoords='offset points', fontsize=6.8, zorder=10,
                        bbox=dict(fc='white', alpha=0.8, ec='none', pad=0.5))
    ax.scatter([ex], [ev['lat']], marker='*', s=430, c='#7a0117',
               edgecolors='k', linewidths=0.8, zorder=10)
    setup_extent(ax, lon0, lon1, lat0, lat1)
    fig.suptitle(f"{ev['name']}  M{ev['mw']:.1f}: мареографы региона "
                 "(уровень моря, RSL)", fontsize=12, fontweight='bold')
    h1 = [Line2D([], [], color='#7a0117', marker='*', ms=15, lw=0,
                 label='эпицентр'),
          Line2D([], [], marker='s', color='none', mfc='#2868b0', mec='k',
                 ms=8, label='мареограф PSMSL (стрелка = ступень RSL)'),
          Line2D([], [], marker='o', color='none', mfc='#c1121f', mec='k',
                 ms=6, label='ГНСС (для сопоставления)')]
    leg1 = ax.legend(handles=BINS_H, loc='upper right', fontsize=7.5,
                     title='|ступень RSL|, мм', title_fontsize=8.5,
                     framealpha=0.95)
    ax.add_artist(leg1)
    ax.legend(handles=h1, loc='lower left', fontsize=7.5, framealpha=0.95)
    ax.text(0.99, 0.01, 'зоны — масштаб по вертикали (движение берега\n'
            'даёт основной вклад в RSL; в бухтах отклик ×2–3)',
            transform=ax.transAxes, ha='right', va='bottom', fontsize=7.2,
            bbox=dict(fc='white', alpha=0.9, ec='0.6', pad=2))
    fig.savefig(f"{OUT}/{ev['code']}_tg_local.png", dpi=100)
    plt.close(fig)

# ------------------------------------------------- мировая карта TG
def fig_tg_world(rec, tgG):
    ev = rec['ev']
    g = tgG[(tgG.event == ev['name'])].dropna(subset=['step'])
    if not len(g):
        return
    local_ids = {p['tid'] for p in rec['tg']}
    fig, ax = plt.subplots(figsize=(10.6, 6.4))
    fig.subplots_adjust(left=0.05, right=0.985, top=0.90, bottom=0.10)
    base_map(ax, -180, 180, -60, 82)
    lim = max(60, min(600, g.step.abs().max()))
    for _, r in g.iterrows():
        det = bool(r.det)
        if det:
            v = np.clip(r.step / lim, -1, 1)
            col = plt.cm.RdBu(int((v + 1) / 2 * 255))
            ax.scatter([r.lon], [r.lat], s=26, c=[col],
                       edgecolors='k', linewidths=0.4, zorder=8)
        else:
            ax.scatter([r.lon], [r.lat], s=8, c='0.72',
                       edgecolors='none', zorder=5)
    ax.scatter([ev['lon']], [ev['lat']], marker='*', s=430, c='#7a0117',
               edgecolors='k', linewidths=0.8, zorder=10)
    sig = g[g.det == True]
    far = sig.nlargest(2, 'dist_km')
    for i, (_, r) in enumerate(far.iterrows()):
        ax.annotate(f"{r['name']} {r.step:+.0f} мм\n({r.dist_km:.0f} км)",
                    xy=(r.lon, r.lat),
                    xytext=(6, -14 if i else 8), textcoords='offset points',
                    fontsize=7.0, zorder=11,
                    bbox=dict(fc='white', alpha=0.85, ec='none', pad=0.6))
    ax.set_xlim(-180, 180); ax.set_ylim(-60, 82)
    ax.set_xlabel('Долгота, °'); ax.set_ylabel('Широта, °')
    fig.suptitle(f"{ev['name']}  M{ev['mw']:.1f}: мареографы мира — "
                 "ступени уровня моря (возмущение в отдалённых акваториях)",
                 fontsize=12, fontweight='bold')
    sm = plt.cm.ScalarMappable(cmap='RdBu',
                               norm=plt.Normalize(-lim, lim))
    cb = fig.colorbar(sm, ax=ax, fraction=0.022, pad=0.01)
    cb.set_label('ступень RSL, мм (значимые: 3σ и ≥30 мм)', fontsize=8.5)
    far_sig = sig[sig.dist_km > 1500]
    note = (f'постов рассчитано: {len(g)} (3σ и ≥30 мм: {len(sig)}, '
            f'дальше 1500 км: {len(far_sig)}); серые — ниже порога\n'
            'ВНИМАНИЕ: ступени дальше ~1500 км — преимущественно '
            'океанометеорология (сгоны, ЭН/ЛА-Нинья); сейсмический сигнал '
            f'ожидаем в пределах r₃₀ ≈ {r_M(R_U_K["r30"], ev["mw"]):.0f} км')
    if len(g) < 100:
        note += ('; для этого события месячные ряды PSMSL после события '
                 'ещё не накоплены (выборка мала)')
    ax.text(0.01, 0.01, note, transform=ax.transAxes, fontsize=7.0, va='bottom',
            bbox=dict(fc='white', alpha=0.92, ec='0.6', pad=2))
    fig.savefig(f"{OUT}/{ev['code']}_tg_world.png", dpi=100)
    plt.close(fig)

# ------------------------------------------------- сводка по событию
def print_summary(rec, en, tgG):
    ev = rec['ev']
    ene = en[en.event == ev['name']] if len(en) else pd.DataFrame()
    nH = len(ene)
    detH = int((ene.dH > 3*ene.sH + 0).sum()) if nH else 0
    g = tgG[(tgG.event == ev['name'])].dropna(subset=['step']) if len(tgG) else pd.DataFrame()
    sigg = g[g.det == True]
    msg = f"{ev['name']}: EN пунктов {nH} (значимых {detH})"
    if len(g):
        msg += f"; TG мир {len(g)} (значимых {len(sigg)})"
        if len(sigg):
            f = sigg.nlargest(1, 'dist_km').iloc[0]
            msg += f", дальше: {f['name']} {f.step:+.0f} мм @ {f.dist_km:.0f} км"
    print(msg)

if __name__ == '__main__':
    en, data = en_all()
    tgG = tg_global()
    for e in EVENTS:
        rec = data[e['code']]
        fig_gnss_h(rec, en[en.event == e['name']] if len(en) else pd.DataFrame())
        fig_gnss_u(rec)
        fig_tg_local(rec)
        fig_tg_world(rec, tgG)
        print_summary(rec, en, tgG)
    print('DONE: карты чувствительности в fig/events/')
