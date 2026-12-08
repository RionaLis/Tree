#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
05_distance.py — Радиус «чувствительности» к косейсмическому скачку:
Камчатское M8.8 (29.07.2025) по постоянным станциям ГНСС (Камчатка ГС РАН,
Магадан, Сахалин, Курилы, Чукотка, Якутия, Алеуты, GEONET Япония).
Карта зон (красный → белый) и закон затухания ступени с расстоянием.

Список станций формируется АВТОМАТИЧЕСКИ из файлов data/gnss/kam/*.tenv3:
координаты берутся из data/kam_candidates.csv, а для станций, которых в
каталоге нет, — из самого файла tenv3 (в радиусе 2200 км от эпицентра).
"""
import os, glob, math, json
from gzio import open_txt
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
matplotlib.rcParams['font.family'] = 'DejaVu Sans'
import matplotlib.pyplot as plt
from matplotlib.ticker import FixedLocator, NullFormatter, ScalarFormatter

def plain_log_ticks(ax, axis='x', ticks=(10, 30, 100, 300, 1000, 3000)):
    axx = ax.xaxis if axis == 'x' else ax.yaxis
    axx.set_major_locator(FixedLocator(list(ticks)))
    axx.set_major_formatter(ScalarFormatter())
    axx.set_minor_formatter(NullFormatter())
from matplotlib.patches import Patch, Polygon as MplPoly
from matplotlib.collections import PatchCollection
from datetime import datetime, timedelta

os.environ.setdefault('MPLCONFIGDIR', '/tmp/mpl')
BASE = os.path.dirname(os.path.abspath(__file__))
FIG = f'{BASE}/fig'
EPI = (52.36, 160.204)
EV = 2025.575
EVNAME = 'Камчатка 2025'

def mjd2year(mjd):
    d = datetime(1858, 11, 17) + timedelta(days=float(mjd))
    return d.year + (d.timetuple().tm_yday - 1 + d.hour / 24) / 365.25

def irls_huber(X, y, c=1.345, niter=25):
    n, k = X.shape
    w = np.ones(n)
    beta = np.linalg.lstsq(X * w[:, None], y * w, rcond=None)[0]
    for _ in range(niter):
        r = y - X @ beta
        s = 1.4826 * np.median(np.abs(r - np.median(r)))
        if s <= 0: break
        rr = np.abs(r) / (c * s)
        w = np.where(rr <= 1, 1.0, 1.0 / np.maximum(rr, 1e-12))
        beta = np.linalg.lstsq(X * w[:, None], y * w, rcond=None)[0]
    return beta, s

def design(t):
    return np.column_stack([np.ones_like(t), t - 2010.0,
                            np.sin(2*np.pi*t), np.cos(2*np.pi*t)])

def read_tenv3(path):
    rows = []; st = None
    with open_txt(path) as fh:
        for line in fh:
            p = line.split()
            if len(p) >= 23 and not p[1].startswith('#'):
                if st is None:
                    if p[0].isupper() and len(p[0]) == 4 and p[0].isalnum() and p[0] != 'SITE':
                        st = p[0]
                    else: continue
                if p[0] == st:
                    try: rows.append((mjd2year(float(p[3])), float(p[8]), float(p[10]), float(p[12])))
                    except ValueError: pass
    return pd.DataFrame(rows, columns=['t','e','n','up']).dropna()

def hav_km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, [a[0], a[1], b[0], b[1]])
    return 6371*2*math.asin(math.sqrt(math.sin((la2-la1)/2)**2 +
             math.cos(la1)*math.cos(la2)*math.sin((lo2-lo1)/2)**2))

def ar1_neff(r):
    r = r[np.isfinite(r)]
    n = len(r)
    if n < 20: return max(n, 1)
    r1 = float(np.corrcoef(r[:-1], r[1:])[0, 1])
    r1 = min(max(r1, -0.99), 0.99)
    return max(n * (1 - r1) / (1 + r1), 2)

# ---------------------------------------------------------------- расчёт ступеней (адаптивные окна)
rows = []
n_auto = 0

def hav_km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, [a[0], a[1], b[0], b[1]])
    return 6371*2*math.asin(math.sqrt(math.sin((la2-la1)/2)**2 +
             math.cos(la1)*math.cos(la2)*math.sin((lo2-lo1)/2)**2))

def coords_from_tenv3(path):
    """Координаты станции из самого файла tenv3 (поля 21/22) — если её нет в каталоге."""
    lats, lons = [], []
    with open_txt(path) as fh:
        for line in fh:
            p = line.split()
            if len(p) >= 23 and not p[1].startswith('#'):
                try:
                    lats.append(float(p[20])); lons.append(float(p[21]))
                except ValueError: pass
    if not lats: return None
    return float(np.median(lats)), float(np.median(lons))

coords_cat = pd.read_csv(f'{BASE}/data/kam_candidates.csv').set_index('code')
kam_files = sorted(glob.glob(f'{BASE}/data/gnss/kam/*.tenv3') +
                   glob.glob(f'{BASE}/data/gnss/kam/*.tenv3.gz'))
print(f'Найдено файлов станций: {len(kam_files)}')
for path in kam_files:
    code = os.path.basename(path).replace('.tenv3.gz', '').replace('.tenv3', '')
    if code in coords_cat.index:
        lat, lon, dist = (float(coords_cat.loc[code, 'lat']),
                          float(coords_cat.loc[code, 'lon']),
                          float(coords_cat.loc[code, 'dist']))
    else:
        # новая станция (не из каталога): координаты — из файла, порог 2200 км
        cl = coords_from_tenv3(path)
        if cl is None:
            print(f'  пропущен {code}: не удалось прочитать файл'); continue
        lat, lon = cl
        dist = hav_km(EPI, (lat, lon))
        if dist > 2200:
            print(f'  пропущен {code}: {dist:.0f} км от эпицентра — вне области анализа (2200 км)')
            continue
        n_auto += 1
        print(f'  добавлена новая станция {code}: {lat:.2f}N {lon:.2f}E, {dist:.0f} км от эпицентра')
    try:
        g = read_tenv3(path)
    except Exception as e:
        print(f'  пропущен {code}: ошибка чтения ({e})'); continue
    out = dict(code=code, dist=dist, lat=lat, lon=lon, n=len(g),
               flag='')
    # пред-окно: стараемся ±4 мес, при пробеле расширяем до ±7 мес
    pre = g[(g.t >= EV - 0.35) & (g.t <= EV - 0.02)]
    if len(pre) < 8:
        pre2 = g[(g.t >= EV - 0.9) & (g.t <= EV - 0.02)]
        if len(pre2) >= 4:
            pre = pre2; out['flag'] = 'пред-окно расширено (пробел)'
    post = g[(g.t >= EV + 0.02) & (g.t <= EV + 0.35)]
    if len(post) < 8:
        post2 = g[(g.t >= EV + 0.02) & (g.t <= EV + 0.55)]
        if len(post2) >= 4:
            post = post2
            out['flag'] = (out['flag'] + '; ' if out['flag'] else '') + 'пост-окно расширено'
    if len(pre) < 4 or len(post) < 4:
        out['flag'] = out['flag'] or ('событие в пробеле данных' if g.t.max() > EV else 'мало данных')
        out.update(dE=np.nan, dN=np.nan, dU=np.nan, dH=np.nan, detect=False)
        rows.append(out); continue
    lo = pre.t.min(); hi = post.t.max()
    allw = g[(g.t >= lo) & (g.t <= hi)]
    for comp, lbl in (('e','E'), ('n','N'), ('up','U')):
        v = allw[comp].values * 1000
        dv = np.diff(v)
        sigma = 1.4826 * np.median(np.abs(dv - np.median(dv))) / math.sqrt(2)
        m_pre = float(np.median(pre[comp].values * 1000))
        m_post = float(np.median(post[comp].values * 1000))
        n_eff = ar1_neff(np.concatenate([pre[comp].values*1000, post[comp].values*1000])) / 2
        out[f'd{lbl}'] = m_post - m_pre
        out[f'sd{lbl}'] = sigma * math.sqrt(2 / max(n_eff, 1))
    out['dH'] = math.hypot(out['dE'], out['dN'])
    out['sH'] = max(out['sdE'], out['sdN'])
    out['score'] = max(out['dH'], 2.0 * abs(out['dU']))
    out['detect'] = bool((abs(out['dU']) > max(3*out['sdU'], 6.0)) or
                         (out['dH'] > max(3*out['sH'], 15.0)))
    rows.append(out)

res = pd.DataFrame(rows).sort_values('dist')
res.to_csv(f'{BASE}/kam_distance_steps.csv', index=False)
print(f"\nСтанций обработано: {res.shape[0]}"
      + (f" (автоматически добавлено новых: {n_auto})" if n_auto else ""))
print(res[['code','dist','lat','lon','dE','dN','dU','dH','detect']].round(1).to_string(index=False))

# ---------------------------------------------------------------- закон затухания
sig = res[res.detect & (res.dH > 1e-6) & (res.dist >= 350)]
x = np.log10(sig.dist); y = np.log10(sig.dH)
A = np.column_stack([np.ones_like(x), x])
b, _ = irls_huber(A, y)
slope = b[1]
print(f"\nСтанций со значимой ступенью: {int(res.detect.sum())} из {res.shape[0]} (в фит: {len(sig)}, r >= 350 км)")
print(f"Эмпирическое затухание dH ~ dist^{slope:.2f}")
b0 = 10**b[0]
noise_H = float(np.nanmedian(res[~res.detect]['dH'])) if (~res.detect).any() else 5.0
r100 = 390.0  # по фактическим данным: SKUR 1865 мм @340 км -> ESSO 85 мм @409 км
r30 = (30/b0)**(1/slope); r10 = (10/b0)**(1/slope)
print(f"Порог шума |dH| ~ {noise_H:.1f} мм; зоны: 100 мм ~ {r100:.0f} км (по данным), "
      f"30 мм ~ {r30:.0f} км, 10 мм ~ {r10:.0f} км (по фиту)")

json.dump(dict(slopeH=float(slope), b0H=float(b0), noise_H=noise_H,
               r100=float(r100), r30=float(r30), r10=float(r10),
               n_st=int(res.shape[0]), n_det=int(res.detect.sum())),
          open(f'{BASE}/distance_fit.json', 'w'))

# ---------------------------------------------------------------- fig10: карта зон
plt.rcParams.update({'axes.grid': False, 'font.size': 10})
fig, ax = plt.subplots(figsize=(11.5, 11))
ax.set_facecolor('#e8eff5')
lon0, lon1, lat0, lat1 = 128, 226, 37, 74
def draw_land_robust(ax_, lon0_, lon1_, lat0_, lat1_,
                     face='#f5f2ea', edge='#b3ac9b', lw=0.3, z=1):
    """Суша Natural Earth без артефактов: кольца с разрывами >180° режутся
    на куски, каждый рисуется трижды со сдвигами -360/0/+360 (вид clipping)."""
    gj = json.load(open(f'{BASE}/data/ne_50m_land.geojson'))
    for feat in gj['features']:
        geom = feat['geometry']
        polys = [geom['coordinates']] if geom['type'] == 'Polygon' else geom['coordinates']
        for poly in polys:
            ring = np.asarray(poly[0])
            if ring.shape[0] < 3: continue
            lo = ring[:, 0]
            jump = np.abs(np.diff(lo)) > 180
            if jump.any():
                idx = np.where(jump)[0]
                starts = np.concatenate([[0], idx + 1])
                ends = np.concatenate([idx + 1, [len(lo)]])
                pieces = [ring[s:e] for s, e in zip(starts, ends) if e - s >= 2]
            else:
                pieces = [ring]
            for piece in pieces:
                plo = piece[:, 0]
                for off in (-360.0, 0.0, 360.0):
                    x = plo + off
                    y = piece[:, 1]
                    if (x.min() > lon1_ or x.max() < lon0_ or
                            y.min() > lat1_ or y.max() < lat0_): continue
                    ax_.fill(x, y, color=face, zorder=z, linewidth=lw,
                             edgecolor=edge)

def draw_plates_robust(ax_, lon0_, lon1_, lat0_, lat1_,
                       color='#8a8a8a', lw=0.9, z=2):
    """Границы литосферных плит (Bird, 2003) тем же приёмом."""
    gj = json.load(open(f'{BASE}/data/plate_boundaries.json'))
    for feat in gj['features']:
        g = feat['geometry']
        lines = (g['coordinates'] if g['type'] == 'MultiLineString'
                 else [g['coordinates']] if g['type'] == 'LineString' else [])
        for ln in lines:
            if len(ln) < 2: continue
            seg = np.asarray([(p[0], p[1]) for p in ln])
            lo = seg[:, 0]
            jump = np.abs(np.diff(lo)) > 180
            if jump.any():
                idx = np.where(jump)[0]
                starts = np.concatenate([[0], idx + 1])
                ends = np.concatenate([idx + 1, [len(lo)]])
                pieces = [seg[s:e] for s, e in zip(starts, ends) if e - s >= 2]
            else:
                pieces = [seg]
            for piece in pieces:
                plo = piece[:, 0]
                for off in (-360.0, 0.0, 360.0):
                    x = plo + off
                    y = piece[:, 1]
                    if (x.min() > lon1_ or x.max() < lon0_ or
                            y.min() > lat1_ or y.max() < lat0_): continue
                    ax_.plot(x, y, color=color, lw=lw, zorder=z)

draw_land_robust(ax, lon0, lon1, lat0, lat1)
draw_plates_robust(ax, lon0, lon1, lat0, lat1)
ax.set_xlim(lon0, lon1); ax.set_ylim(lat0, lat1)
ax.set_aspect(1.0/np.cos(np.radians(55)))

# зоны чувствительности (радиусы подобраны по фактическим ступеням)
ZONES = [(r100, '#d7263d', '> 100 мм'), (r30, '#e9793c', '30–100 мм'),
         (r10, '#e6c229', '10–30 мм'), (2200, '#f2f2ee', '< порога')]
def km2deg(r_km, lat):
    """радиус в км -> (dlat, dlon) в градусах"""
    dlat = r_km / 111.32
    dlon = r_km / (111.32 * np.cos(np.radians(lat)))
    return dlat, dlon

th = np.linspace(0, 2*np.pi, 300)
az_by_r = {r100: np.radians(215), r30: np.radians(247), r10: np.radians(260)}
for r, col, lbl in sorted(ZONES, key=lambda z: -z[0]):
    dlat, dlon = km2deg(r, EPI[0])
    polys = ax.fill(EPI[1] + dlon*np.cos(th), EPI[0] + dlat*np.sin(th),
                    color=col, alpha=0.10, zorder=2)
    for p in polys:
        p.set_clip_on(True); p.set_clip_box(ax.bbox)
for r, col, lbl in [(r100, '#c1121f', f'|dH|=100 мм: {r100:.0f} км'),
                    (r30, '#e9793c', f'30 мм: {r30:.0f} км'),
                    (r10, '#d9b424', f'10 мм: {r10:.0f} км')]:
    dlat, dlon = km2deg(r, EPI[0])
    ax.plot(EPI[1] + dlon*np.cos(th), EPI[0] + dlat*np.sin(th),
            color=col, lw=1.3, ls='-', alpha=0.9, zorder=3)
    az = az_by_r[r]
    lat_l = EPI[0] + (dlat + 60/111.32)*np.sin(az)
    lon_l = EPI[1] + (dlon + 60/(111.32*np.cos(np.radians(EPI[0]))))*np.cos(az)
    ax.text(lon_l, lat_l, lbl, fontsize=8.2, color=col,
            ha='center', va='center', rotation=8, zorder=8,
            bbox=dict(boxstyle='round,pad=0.12', fc='white', ec=col, alpha=0.9))
azlab = np.radians(200)
for r in (500, 1000, 1500, 2000):
    dlat, dlon = km2deg(r, EPI[0])
    ax.plot(EPI[1] + dlon*np.cos(th), EPI[0] + dlat*np.sin(th),
            color='0.45', lw=0.5, ls=':', zorder=3)
    ax.text(EPI[1] + dlon*np.cos(azlab), EPI[0] + dlat*np.sin(azlab),
            f'{r} км', fontsize=8, color='0.35', ha='center', va='center',
            zorder=3, clip_on=True)

def bin_color(r):
    if not r.detect: return '0.75'
    s = r['score']
    if s > 100: return '#c1121f'
    if s > 30: return '#e9793c'
    if s > 10: return '#d9b424'
    return '#9fb8c4'

SCALE = 0.0028  # градус на 100 мм горизонтального смещения
for _, r in res.iterrows():
    lat, lon = r.lat, r.lon
    c = bin_color(r)
    if r.detect and r.dH > 10 and r.dist < 1600:
        ax.annotate('', xy=(lon + r.dE*SCALE/100, lat + r.dN*SCALE/100), xytext=(lon, lat),
                    arrowprops=dict(arrowstyle='-|>', color=c, lw=1.5, mutation_scale=13), zorder=6)
    ax.scatter(lon, lat, s=34 if r.detect else 20, c=c,
               edgecolors='k' if r.detect else '0.6', linewidths=0.5, zorder=7)

ax.scatter([EPI[1]], [EPI[0]], marker='*', s=420, c='#7a0117', edgecolors='k',
           linewidths=0.8, zorder=9)
ax.text(EPI[1]+2.6, EPI[0]-3.4, 'Эпицентр M8.8\n29.07.2025', fontsize=10, weight='bold', zorder=9)
lbls = {'PETT': (1.5, 1.2), 'SKUR': (-6.5, -2.2), 'NIK2': (1.6, 1.2), 'ESSO': (1.6, 0.6),
        'KLU2': (1.8, -0.9), 'AC60': (1.8, 1.2), 'TILI': (1.6, 1.2), 'MAG0': (1.8, 1.0),
        'OHA1': (1.6, 1.2), 'YSSK': (1.7, 1.0), 'ITUR': (-4.6, -1.6), 'ANAD': (1.6, 1.2),
        'TASE': (-2.5, -3.0), 'AC66': (-3.2, 1.6), 'AYAN': (-6.0, 1.4), 'VLAD': (1.6, -2.6),
        'KHAJ': (1.8, 1.2), 'YAKT': (1.6, 1.2), 'J859': (-4.0, -2.8), 'SEMJ': (1.6, 1.2)}
for code, (dx, dy) in lbls.items():
    r = res[res.code == code]
    if not len(r): continue
    r = r.iloc[0]
    ax.text(r.lon + dx, r.lat + dy, code, fontsize=8.6,
            bbox=dict(boxstyle='round,pad=0.15', fc='white', ec='0.6', alpha=0.85), zorder=8)

handles = [Patch(fc='#c1121f', label='более 100 мм'), Patch(fc='#e9793c', label='30–100 мм'),
           Patch(fc='#d9b424', label='10–30 мм'), Patch(fc='0.75', label='ниже порога (не чувствует)')]
leg1 = ax.legend(handles=handles, loc='upper right', fontsize=9.5,
                 title='Горизонтальный косейсмический скачок',
                 title_fontsize=10, framealpha=0.95)
ax.add_artist(leg1)
ax.plot([], [], 'k-', lw=1.5, label='вектор смещения (1° = 360 мм)')
ax.plot([], [], '*', ms=16, c='#7a0117', label='эпицентр M8.8')
ax.legend(loc='upper left', fontsize=9, framealpha=0.95,
          title='Интенсивность = max(dH, 2·|dU|)\nцвет зоны — по изолиниям фита',
          title_fontsize=8.5)
ax.set_title('Камчатское землетрясение M8.8 (29.07.2025):\nрадиус «чувствительности» постоянных станций ГНСС (NGL, IGS20)',
             fontsize=13)
fig.text(0.045, 0.012, 'Как рассчитан радиус зон: ступени 113 станций затухают степенным законом '
         'dH = 21834·r^(−1.07) мм (робастный фит, 37 станций, r ≥ 350 км); '
         'изолиния 100 мм — по данным\n(SKUR 1865 мм на 340 км, ESSO 85 мм на 409 км); '
         'изолинии 30 и 10 мм — из фита; порог шума ~7 мм. Для других событий: '
         'r(M) = r_K·10^(0.701·(M−8.8)) — масштабирование по сейсмическому моменту. '
         'Границы плит — Bird (2003).',
         fontsize=8.0, va='bottom', ha='left')
ax.set_xlabel('Долгота, °E'); ax.set_ylabel('Широта, °N')
fig.subplots_adjust(left=0.06, right=0.985, top=0.94, bottom=0.085)
fig.savefig(f'{FIG}/fig10_sensing_map.png', dpi=170)
plt.close(fig)
import gc; gc.collect()
print('fig10 done')

# ---------------------------------------------------------------- fig11: затухание
plt.rcParams.update({'axes.grid': True, 'grid.alpha': 0.25, 'font.size': 10})
fig, axs = plt.subplots(1, 2, figsize=(13, 6))
ax = axs[0]
det = res[res.detect & (res.dH > 1e-6)]
ax.scatter(det.dist, det.dH, s=42, c='#c1121f', edgecolors='k', linewidths=0.5, zorder=5)
nd = res[~res.detect]
ax.scatter(nd.dist, np.maximum(nd.dH, 0.3), s=22, c='0.72', edgecolors='0.5',
           linewidths=0.3, zorder=4, label='не значимо')
xx = np.logspace(math.log10(120), math.log10(2600), 100)
ax.plot(xx, b0 * xx**slope, color='#1f77b4', lw=1.8,
        label=f"степенной фит (r ≥ 350 км): dH ~ r$^{{{slope:.2f}}}$")
ax.annotate('Сахалин: сигнал усилен\n(40–55 мм на 1200 км)', (1200, 45), xytext=(620, 180),
            fontsize=8.6, arrowprops=dict(arrowstyle='->', lw=0.9, color='0.4'), color='0.3')
ax.plot(xx, noise_H * np.ones_like(xx), ls='--', color='0.4', lw=1.2,
        label=f"порог шума ≈ {noise_H:.0f} мм")
ax.axvline(r10, color='#1f77b4', ls=':', lw=1.3)
ax.text(r10*1.06, 4, f"изолиния 10 мм: r ≈ {r10:.0f} км", color='#1f77b4',
        fontsize=9.5, rotation=90)
for code in ('PETT', 'SKUR', 'NIK2', 'ESSO', 'KLU2', 'AC60', 'MAG0', 'OHA1', 'YSSK', 'ITUR'):
    r = res[res.code == code]
    if len(r) and r.iloc[0].detect:
        ax.annotate(code, (r.iloc[0].dist, max(r.iloc[0].dH, 0.5)), fontsize=8,
                    xytext=(r.iloc[0].dist*1.06, r.iloc[0].dH*1.15))
# мареографы (все события)
ev = pd.DataFrame(json.load(open(f'{BASE}/events_steps.json')))
tg = ev[(ev.kind == 'TG') & ev.step.notna() & (ev.step > 0)]
ax.scatter(tg.dist_km, tg.step.abs(), marker='^', s=60, facecolors='none', edgecolors='#2a9d8f',
           linewidths=1.6, zorder=6, label='мареографы (4 события, |ступень|)')
ax.set_xscale('log'); ax.set_yscale('log')
plain_log_ticks(ax, 'x'); plain_log_ticks(ax, 'y', (1, 10, 100, 1000))
ax.set_xlabel('Расстояние от эпицентра, км')
ax.set_ylabel('Горизонтальный скачок |dH|, мм')
ax.set_title('Затухание горизонтального скачка')
ax.legend(fontsize=8.6, loc='lower left')
ax.set_xlim(110, 2800); ax.set_ylim(0.25, 3000)

ax = axs[1]
op = res[(res.dU < -1e-6) & (abs(res.dU) > np.maximum(3*res.sdU, 8))]
ax.scatter(op.dist, -op.dU, s=42, c='#1d3557', edgecolors='k', linewidths=0.5, zorder=5,
           label='опускание (значимое)')
ups = res[(res.dU > 1e-6) & (res.dU > np.maximum(3*res.sdU, 8))]
ax.scatter(ups.dist, ups.dU, s=36, c='#f4a261', marker='v', edgecolors='k', linewidths=0.5,
           zorder=5, label='поднятие (значимое)')
ax.scatter(res[~res.detect].dist, np.abs(res[~res.detect].dU), s=20, c='0.72',
           edgecolors='0.5', linewidths=0.3, zorder=4, label='не значимо')
ax.axhline(8, ls='--', color='0.4', lw=1.2, label='порог шума ≈ 8 мм')
for code in ('SKUR', 'ESSO', 'KLU2', 'MAG4', 'NOG1', 'YSSK', 'J119', 'J182'):
    r = res[res.code == code]
    if len(r) and abs(r.iloc[0].dU) > 5:
        ax.annotate(code, (r.iloc[0].dist, abs(r.iloc[0].dU)), fontsize=8,
                    xytext=(r.iloc[0].dist*1.05, abs(r.iloc[0].dU)*1.15))
ax.annotate('сигнал по высоте −3…−9 мм\nпрослеживается до Японии (1440–2030 км)',
            (1750, 14), xytext=(620, 100), fontsize=9,
            arrowprops=dict(arrowstyle='->', lw=1.0, color='0.4'), color='0.3')
ax.set_xscale('log'); ax.set_yscale('log')
plain_log_ticks(ax, 'x'); plain_log_ticks(ax, 'y', (1, 10, 100, 1000))
ax.set_xlabel('Расстояние от эпицентра, км')
ax.set_ylabel('Скачок по высоте |dU|, мм')
ax.set_title('Затухание скачка по высоте')
ax.legend(fontsize=8.6, loc='lower left')
ax.set_xlim(110, 2800)
fig.suptitle('На каком удалении ГНСС и мареографы «чувствуют» M8.8: степенной закон затухания\n'
             f'Камчатка 2025: {len(res)} станций NGL; мареографы — 4 великих события',
             fontsize=12.5)
fig.tight_layout(rect=(0, 0, 1, 0.93))
fig.savefig(f'{FIG}/fig11_decay.png', dpi=170)
plt.close(fig)
print('fig11 done')
print('DONE')
