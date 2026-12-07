#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
10_maps.py — Карты влияния: зоны значимого косейсмического отклика
(обобщение закона затухания Камчатки-2025 масштабированием по сейсмическому
моменту: r(M) = r_K·10^(0.701·(M−8.8)), т.е. u ∝ √M0) с границами литосферных
плит (Bird, 2003) и измеренными ступенями станций ГНСС (стрелки: вверх —
поднятие, вниз — опускание; длина пропорциональна величине ступени,
масштаб свой для каждой карты).
Выход: fig/fig15_zones_world.png, fig/fig16_maps_arrows.png, zones_model.csv
"""
import os, math, json, runpy
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
matplotlib.rcParams['font.family'] = 'DejaVu Sans'
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

os.environ.setdefault('MPLCONFIGDIR', '/tmp/mpl')
BASE = os.path.dirname(os.path.abspath(__file__))

fit = json.load(open(f'{BASE}/distance_fit.json'))
R100_K, R10_K = fit['r100'], fit['r10']

EVENTS = [
 dict(name='Суматра-Андаман 2004', mw=9.1, ev=2004.991, lat=3.30,  lon=95.98,  region='id'),
 dict(name='Тохоку 2011',          mw=9.1, ev=2011.280, lat=38.30, lon=142.37, region='jp'),
 dict(name='Камчатка 2025',        mw=8.8, ev=2025.575, lat=52.36, lon=160.204, region='kam'),
 dict(name='Мауле 2010',           mw=8.8, ev=2010.160, lat=-36.12, lon=-72.90, region='am'),
 dict(name='Ниас 2005',            mw=8.6, ev=2005.240, lat=2.09,  lon=97.11,  region='id'),
 dict(name='Бенгкулу 2007',        mw=8.5, ev=2007.699, lat=-4.49, lon=101.61, region='id'),
 dict(name='Симиушир 2006',        mw=8.3, ev=2006.878, lat=46.62, lon=153.24, region='kam'),
 dict(name='Ильяпель 2015',        mw=8.3, ev=2015.711, lat=-31.55, lon=-71.85, region='am'),
 dict(name='Чигник 2021',          mw=8.2, ev=2021.576, lat=55.36, lon=-158.49, region='am'),
 dict(name='Икике 2014',           mw=8.2, ev=2014.249, lat=-19.64, lon=-70.76, region='am'),
 dict(name='Самоа 2009',           mw=8.1, ev=2009.744, lat=-15.49, lon=-172.10, region='am'),
 dict(name='Токачи-оки 2003',      mw=8.0, ev=2003.734, lat=41.81, lon=144.05, region='jp'),
 dict(name='Кайкоура 2016',        mw=7.8, ev=2016.871, lat=-42.30, lon=173.85, region='am'),
 dict(name='Ното 2024',            mw=7.6, ev=2024.004, lat=37.50, lon=137.24, region='jp'),
 dict(name='Хуалянь 2024',         mw=7.4, ev=2024.168, lat=24.03, lon=121.59, region='jp'),
 dict(name='Турция 2023',          mw=7.8, ev=2023.099, lat=37.174, lon=37.042, region='me'),
 dict(name='Кермадек 2021',        mw=8.1, ev=2021.172, lat=-29.735, lon=-177.282, region='oc'),
 dict(name='Чиапас 2017',          mw=8.2, ev=2017.685, lat=15.022, lon=-93.899, region='am'),
 dict(name='Арекипа 2001',         mw=8.4, ev=2001.476, lat=-16.264, lon=-73.647, region='am'),
 dict(name='Биак 1996',            mw=8.2, ev=1996.129, lat=-1.85,  lon=136.35, region='id'),
]

def r_zone(mw, r_k):
    """Радиус зоны для события с Mw (обобщение закона Камчатки-2025)."""
    return r_k * 10 ** (0.701 * (mw - 8.8))

def circle_pts(lat, lon, r_km, n=72):
    """Окружность радиуса r_km на сфере (параметрическая)."""
    az = np.linspace(0, 2*np.pi, n)
    dlat = r_km*np.cos(az)/111.32
    dlon = r_km*np.sin(az)/(111.32*np.cos(math.radians(lat)))
    return lon + dlon, lat + dlat

def load_plates():
    d = json.load(open(f'{BASE}/data/plate_boundaries.json'))
    lines = []
    for f in d['features']:
        g = f['geometry']
        if g['type'] == 'LineString':
            lines.append(g['coordinates'])
        elif g['type'] == 'MultiLineString':
            lines.extend(g['coordinates'])
    return lines

def draw_plates(ax, lines, lon_l, lon_r, shift=0.0, max_gap=40):
    for seg in lines:
        arr = np.array(seg)
        if shift and (arr[:, 0] > 140).all():
            arr[:, 0] -= 360
        elif shift and (arr[:, 0] > 140).any():
            # сегмент пересекает сдвиг — рисуем обе части
            pass
        dl = np.abs(np.diff(arr[:, 0]))
        if (dl > max_gap).any():
            idx = np.where(dl > max_gap)[0]
            chunks = np.split(arr, idx+1)
        else:
            chunks = [arr]
        for c in chunks:
            if len(c) < 2: continue
            if c[:, 0].max() < lon_l - 20 or c[:, 0].min() > lon_r + 20: continue
            if c[:, 1].max() < ax.get_ylim()[0] - 20 or c[:, 1].min() > ax.get_ylim()[1] + 20:
                continue
            ax.plot(c[:, 0], c[:, 1], color='#8a8a8a', lw=0.8, zorder=3)

def load_land():
    d = json.load(open(f'{BASE}/data/ne_50m_land.geojson'))
    polys = []
    for f in d['features']:
        g = f['geometry']
        if g['type'] == 'Polygon':
            polys.append(g['coordinates'][0])
        elif g['type'] == 'MultiPolygon':
            for poly in g['coordinates']:
                polys.append(poly[0])
    return polys

def draw_land(ax, polys, lon_l, lon_r, shift=0.0):
    for ring in polys:
        arr = np.array(ring)
        if shift and (arr[:, 0] > 140).all():
            arr[:, 0] -= 360
        dl = np.abs(np.diff(arr[:, 0]))
        if (dl > 40).any():
            idx = np.where(dl > 40)[0]
            chunks = np.split(arr, idx+1)
        else:
            chunks = [arr]
        for c in chunks:
            if len(c) < 3: continue
            if c[:, 0].max() < lon_l - 10 or c[:, 0].min() > lon_r + 10: continue
            if c[:, 1].max() < ax.get_ylim()[0] - 10 or c[:, 1].min() > ax.get_ylim()[1] + 10:
                continue
            ax.fill(c[:, 0], c[:, 1], color='#f2efe6', ec='#b0a998', lw=0.3, zorder=1)

def draw_zones(ax, e, alpha_f=0.08):
    r100, r10 = r_zone(e['mw'], R100_K), r_zone(e['mw'], R10_K)
    for r, color, ls in ((r10, '#e28743', '--'), (r100, '#c1121f', '-')):
        if r > 4000: continue
        xs, ys = circle_pts(e['lat'], e['lon'], r)
        ax.plot(xs, ys, ls, color=color, lw=0.9, alpha=0.75, zorder=4)
        if ls == '-':
            ax.fill(xs, ys, color='#c1121f', alpha=alpha_f, zorder=2)

# ================================================================ fig15
def fig15():
    fig, ax = plt.subplots(figsize=(13.2, 7.2))
    ax.set_xlim(-180, 180); ax.set_ylim(-62, 72)
    land = load_land(); plates = load_plates()
    draw_land(ax, land, -180, 180)
    draw_plates(ax, plates, -180, 180)
    for e in EVENTS:
        draw_zones(ax, e)
        ax.scatter(e['lon'], e['lat'], marker='*', s=260, color='#c1121f',
                   edgecolor='k', linewidths=0.5, zorder=6)
    # подписи событий со смещениями (избегаем наложений)
    offs = {'Мауле 2010': (4.5, -3.8), 'Ильяпель 2015': (-14.5, 0.8),
            'Икике 2014': (-13.5, 1.8), 'Арекипа 2001': (5.0, -5.0),
            'Чиапас 2017': (3.5, 2.6),
            'Самоа 2009': (-17.0, 3.2), 'Чигник 2021': (-17.0, 2.8),
            'Кайкоура 2016': (-20.0, 3.0), 'Кермадек 2021': (-15.5, 3.0),
            'Суматра-Андаман 2004': (-23.0, 4.0), 'Ниас 2005': (3.4, 2.9),
            'Бенгкулу 2007': (3.4, -4.0), 'Биак 1996': (3.5, 2.4),
            'Тохоку 2011': (4.5, 2.8),
            'Камчатка 2025': (-11.5, 4.4), 'Симиушир 2006': (2.0, 4.8),
            'Токачи-оки 2003': (-28.0, -6.0),
            'Ното 2024': (-22.0, -5.4), 'Хуалянь 2024': (3.5, -4.0),
            'Турция 2023': (3.5, 2.6)}
    for e in EVENTS:
        dx, dy = offs.get(e['name'], (3.0, 2.4))
        ax.text(e['lon'] + dx, e['lat'] + dy, f"{e['name']}  M{e['mw']:.1f}",
                fontsize=7.6, zorder=7,
                bbox=dict(fc='white', alpha=0.75, ec='none', pad=0.6))
    handles = [
        Line2D([], [], marker='*', color='none', markerfacecolor='#c1121f',
               markeredgecolor='k', markersize=13, label='эпицентр'),
        Line2D([], [], color='#8a8a8a', lw=1.1, label='границы литосферных плит (Bird, 2003)'),
        Line2D([], [], color='#c1121f', lw=1.2, label='модельная зона ступени >100 мм'),
        Line2D([], [], color='#e28743', lw=1.0, ls='--', label='модельная зона ступени >10 мм')]
    ax.legend(handles=handles, loc='lower left', fontsize=9, framealpha=0.92)
    ax.set_title('Зоны значимого косейсмического отклика мареографов и ГНСС:\n'
                 'модельные изолинии r(M) = r$_K$·10$^{0.701(M-8.8)}$ (обобщение закона '
                 'Камчатки-2025 по сейсмическому моменту)',
                 fontsize=12.5, fontweight='bold')
    ax.set_xlabel('Долгота, °'); ax.set_ylabel('Широта, °')
    ax.grid(alpha=0.2, lw=0.4)
    fig.subplots_adjust(left=0.05, right=0.985, top=0.90, bottom=0.07)
    fig.savefig(f'{BASE}/fig/fig15_zones_world.png', dpi=150)
    plt.close(fig)
    print('fig15 done')
    # таблица модельных зон
    rows = [dict(event=e['name'], mw=e['mw'], lat=e['lat'], lon=e['lon'],
                 r100_km=round(r_zone(e['mw'], R100_K), 0),
                 r10_km=round(r_zone(e['mw'], R10_K), 0)) for e in EVENTS]
    pd.DataFrame(rows).to_csv(f'{BASE}/zones_model.csv', index=False)

# ================================================================ fig16
def collect_arrows():
    """Измеренные ступени: (event_name -> list[dict(code,lat,lon,step,det)])"""
    kam = pd.read_csv(f'{BASE}/kam_distance_steps.csv')
    kc = pd.read_csv(f'{BASE}/data/kam_candidates.csv').set_index('code')
    out = {}
    arr = []
    for _, r in kam.iterrows():
        if r.code not in kc.index: continue
        arr.append(dict(code=r.code, lat=kc.loc[r.code, 'lat'], lon=kc.loc[r.code, 'lon'],
                        step=r.dU, det=bool(r.detect)))
    out['Камчатка 2025'] = arr
    th = pd.read_csv(f'{BASE}/tohoku_gnss.csv')
    out['Тохоку 2011'] = [dict(code=r.code, lat=r.lat, lon=r.lon, step=r.step,
                               det=bool(r.det)) for _, r in th.iterrows()]
    w = pd.read_csv(f'{BASE}/world_cases_steps.csv')
    gn_cat = pd.read_csv(f'{BASE}/data/ngl_stations_coords.csv').set_index('code')
    for e in EVENTS:
        if e['name'] in out: continue
        sub = w[(w.event == e['name']) & (w.kind == 'GNSS-U')]
        arr = []
        for _, r in sub.iterrows():
            if r.code not in gn_cat.index: continue
            step = r.dU if 'dU' in w.columns and pd.notna(r.get('dU')) else r.step
            det = bool(r.det) or bool(r.get('detH', False))
            arr.append(dict(code=r.code, lat=float(gn_cat.loc[r.code, 'lat']),
                            lon=float(gn_cat.loc[r.code, 'lon']), step=step, det=det))
        out[e['name']] = arr
    return out

PANELS = [
 dict(title='а) Япония и Тайвань: Тохоку-2011, Токачи-2003,\nНото-2024, Хуалянь-2024',
      xlim=(119, 156), ylim=(20, 56), scale=500, thr=200, shift=False,
      events=['Тохоку 2011', 'Токачи-оки 2003', 'Ното 2024', 'Хуалянь 2024']),
 dict(title='б) Камчатка и Курилы: Камчатка-2025, Симиушир-2006\n(+сеть Части 3)',
      xlim=(138, 168), ylim=(40, 58), scale=100, thr=45, shift=False,
      events=['Камчатка 2025', 'Симиушир 2006']),
 dict(title='в) Индонезия и Папуа: Суматра-Андаман-2004, Ниас-2005,\nБенгкулу-2007, Биак-1996',
      xlim=(88, 142), ylim=(-12, 9), scale=1000, thr=400, shift=False,
      events=['Суматра-Андаман 2004', 'Ниас 2005', 'Бенгкулу 2007', 'Биак 1996']),
 dict(title='г) Латинская Америка: Чиапас-2017, Арекипа-2001, Икике-2014,\nИльяпель-2015, Мауле-2010',
      xlim=(-105, -60), ylim=(-55, 18), scale=250, thr=100, shift=False,
      events=['Чиапас 2017', 'Арекипа 2001', 'Икике 2014', 'Ильяпель 2015', 'Мауле 2010']),
 dict(title='д) Океания и Сев. Пацифика: Чигник-2021, Самоа-2009,\nКайкоура-2016, Кермадек-2021',
      xlim=(-190, -160), ylim=(-52, 62), scale=250, thr=100, shift=True,
      events=['Чигник 2021', 'Самоа 2009', 'Кайкоура 2016', 'Кермадек 2021']),
 dict(title='е) Ближний Восток: Турция-2023 (дуплет М7.8/М7.5)',
      xlim=(22, 46), ylim=(30, 44), scale=100, thr=45, shift=False,
      events=['Турция 2023']),
]

def fig16():
    arrows = collect_arrows()
    land = load_land(); plates = load_plates()
    fig, axes = plt.subplots(2, 3, figsize=(15.6, 11.6))
    for ax, P in zip(axes.flat, PANELS):
        xl, xr = P['xlim']; yb, yt = P['ylim']
        ax.set_xlim(xl, xr); ax.set_ylim(yb, yt)
        draw_land(ax, land, xl, xr, shift=P['shift'])
        draw_plates(ax, plates, xl, xr, shift=P['shift'])
        for en in P['events']:
            e = next(x for x in EVENTS if x['name'] == en)
            draw_zones(ax, e, alpha_f=0.10)
        for en in P['events']:
            e = next(x for x in EVENTS if x['name'] == en)
            for a in arrows.get(en, []):
                if a['step'] is None or (isinstance(a['step'], float) and math.isnan(a['step'])):
                    continue
                dx = a['lon'] - 360 if P['shift'] and a['lon'] > 140 else a['lon']
                if not (xl <= dx <= xr and yb <= a['lat'] <= yt):
                    continue
                L = abs(a['step']) / P['scale']
                col = '#c1121f' if a['step'] > 0 else '#2868b0'
                if a['det']:
                    ytip = min(max(a['lat'] + (L if a['step'] > 0 else -L), yb), yt)
                    ax.annotate('', xy=(dx, ytip), xytext=(dx, a['lat']),
                                arrowprops=dict(arrowstyle='-|>', color=col, lw=1.5,
                                                mutation_scale=10), zorder=7)
                    ax.scatter([dx], [a['lat']], s=14, color=col, zorder=7)
                    if abs(a['step']) >= P['thr']:
                        va = 'bottom' if a['step'] > 0 else 'top'
                        off = 0.18 if a['step'] > 0 else -0.18
                        tx = dx + 0.22 if dx < xr - 3 else dx - 0.22
                        ax.text(tx, a['lat'] + off, f"{a['code']} {a['step']:+.0f}",
                                fontsize=6.2, va=va, ha='left' if dx < xr - 3 else 'right',
                                zorder=8, bbox=dict(fc='white', alpha=0.55, ec='none', pad=0.25))
                else:
                    ax.scatter([dx], [a['lat']], s=8, color='#b5b5b5', zorder=6)
        for en in P['events']:
            e = next(x for x in EVENTS if x['name'] == en)
            dx = e['lon'] - 360 if P['shift'] and e['lon'] > 140 else e['lon']
            ax.scatter(dx, e['lat'], marker='*', s=260, color='#c1121f',
                       edgecolor='k', linewidths=0.5, zorder=9)
            nm = e['name'] + f" M{e['mw']:.1f}"
            ty = (e['lat'] + 2.2 if (e['lat'] < yb + 10 or e['lat'] > yt - 4)
                  else e['lat'] - 1.7)
            tx = dx + 0.6 if dx < xr - 10 else dx - 0.6
            ax.text(tx, ty, nm, fontsize=8.3, fontweight='bold', ha='left' if dx < xr - 10 else 'right',
                    zorder=9, bbox=dict(fc='white', alpha=0.8, ec='none', pad=0.5))
        sc = P['scale']
        ax.text(0.015, 0.015, f'масштаб стрелок: 1° = {sc} мм\n(красная вверх — поднятие, синяя вниз — опускание)',
                transform=ax.transAxes, fontsize=8,
                bbox=dict(fc='white', alpha=0.85, ec='k', lw=0.5, pad=3), zorder=10)
        ax.set_title(P['title'], fontsize=10)
        ax.set_xlabel('Долгота, °', fontsize=9); ax.set_ylabel('Широта, °', fontsize=9)
        ax.grid(alpha=0.2, lw=0.4)
        ax.tick_params(labelsize=8)
    axes.flat[5].axis('off')
    axes.flat[5].text(0.02, 0.90,
        'Пояснения:\n'
        '• стрелки — измеренная ступень станции ГНСС\n'
        '  по высоте (длина пропорц. величине);\n'
        '• серые точки — станции без значимой ступени;\n'
        '• красные зоны — модельная ступень >100 мм,\n'
        '  оранжевые пунктиры — >10 мм (масштабирование\n'
        '  закона Камчатки-2025 по сейсм. моменту);\n'
        '• серые линии — границы плит (Bird, 2003);\n'
        '• звёзды — эпицентры.\n\n'
        'Характерно: значимые ступени сосредоточены\n'
        'в зонах контакта плит (субдукция); зоны\n'
        '>100 мм — ближнее поле, дальний сигнал >10 мм\n'
        'тянется вдоль границ плит. Примеры: Ното\n'
        '+1.26 м (20 км); Тохоку −0.57 м (117 км);\n'
        'Камчатка SKUR −0.18 м (340 км).',
        fontsize=10, va='top',
        bbox=dict(fc='#f7f5f0', ec='#999', lw=0.6, pad=10))
    fig.suptitle('Косейсмические ступени станций ГНСС по регионам мира: границы плит (Bird, 2003),\n'
                 'модельные зоны 100/10 мм (рис. 15) и измеренные векторы станций',
                 fontsize=13.5, fontweight='bold', y=0.985)
    fig.subplots_adjust(left=0.04, right=0.995, top=0.885, bottom=0.045,
                        hspace=0.20, wspace=0.14)
    fig.savefig(f'{BASE}/fig/fig16_maps_arrows.png', dpi=150)
    plt.close(fig)
    print('fig16 done')

def gen_tohoku():
    """Ступени J-станций у Тохоку-2011 (для панели а fig16)."""
    if os.path.exists(f'{BASE}/tohoku_gnss.csv'): return
    import glob, sys
    sys.path.insert(0, BASE)
    ns = runpy.run_path(f'{BASE}/08_world_cases.py', run_name='not_main')
    cat = pd.read_csv(f'{BASE}/data/kam_candidates.csv').set_index('code')
    rows = []
    for p in sorted(glob.glob(f'{BASE}/data/gnss/kam/*.tenv3')):
        code = os.path.basename(p)[:-6]
        if not code.startswith('J') or code not in cat.index: continue
        ll = (float(cat.loc[code, 'lat']), float(cat.loc[code, 'lon']))
        d = ns['hav_km']((38.30, 142.37), ll)
        if d > 1000: continue
        g = ns['read_tenv3'](p)
        if len(g) < 30: continue
        res, fl = ns['step_daily'](g.t.values, g.up.values*1000, 2011.280, sig_min=6.0)
        rows.append(dict(code=code, lat=ll[0], lon=ll[1], dist_km=round(d, 0),
                         step=res['step'], sigma=res['sigma'], det=res['det'], flag=fl))
    pd.DataFrame(rows).sort_values('dist_km').to_csv(f'{BASE}/tohoku_gnss.csv', index=False)
    print('tohoku_gnss.csv generated')

if __name__ == '__main__':
    gen_tohoku()
    fig15()
    fig16()
    print('DONE')
