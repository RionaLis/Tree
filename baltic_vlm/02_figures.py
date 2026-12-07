#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""02_figures.py — иллюстрации для доклада: карта, бары, scatter, ряды, профиль."""
import os, json
from gzio import open_txt
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
matplotlib.rcParams['font.family'] = 'DejaVu Sans'
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon as MplPoly
from matplotlib.collections import PatchCollection

os.environ.setdefault('MPLCONFIGDIR', '/tmp/mpl')
BASE = os.path.dirname(os.path.abspath(__file__))
FIG = f'{BASE}/fig'
os.makedirs(FIG, exist_ok=True)

res = pd.read_csv(f'{BASE}/results_pairs.csv')
stats = json.load(open(f'{BASE}/stats.json'))
store = json.load(open_txt(f'{BASE}/series_store.json'))

GNSS_COORDS = {
 'ONSA':(57.3953,11.9253),'VIS0':(57.6541,18.3685),'LOV0':(59.3378,17.8308),
 'MAR6':(60.5952,17.2638),'VAAS':(62.9614,21.7707),'TUOR':(60.4162,22.4438),
 'METS':(60.2174,24.3946),'RIGA':(56.9486,24.0649),'REDZ':(54.4721,17.1181),
 'BUDP':(55.7392,12.4975),'TRO1':(69.6627,18.9397),'VAR1':(70.3750,31.1040),
 'PULK':(59.7723,30.3279),'KIRU':(67.8574,20.9669),'SODA':(67.4209,26.3946),
 'NYAL':(78.9296,11.8651)}

main = res[res['pair'] == 'main'].dropna(subset=['vlm'])
ctx_gn = res[res['country'] == '(GNSS)']
ctx_tg = res[res['country'].str.endswith('(TG)', na=False)]

plt.rcParams.update({'axes.grid': True, 'grid.alpha': 0.25,
                     'axes.titlesize': 12, 'axes.labelsize': 11,
                     'font.size': 10})

# ------------------------------------------------------------------ F1 map
from matplotlib.colors import TwoSlopeNorm
norm_v = TwoSlopeNorm(vmin=-10, vcenter=0, vmax=10)
norm_s = TwoSlopeNorm(vmin=-10, vcenter=0, vmax=10)
cmap_v = plt.get_cmap('RdBu')      # синий = поднятие
cmap_s = plt.get_cmap('RdBu_r')    # красный = подъём уровня

fig, ax = plt.subplots(figsize=(9.8, 10.5))
ax.set_facecolor('#e7f1f6')
try:
    gj = json.load(open(f'{BASE}/data/ne_50m_land.geojson'))
    patches = []
    lon0, lon1, lat0, lat1 = 3.0, 43.0, 53.5, 72.9
    for feat in gj['features']:
        geom = feat['geometry']
        polys = [geom['coordinates']] if geom['type'] == 'Polygon' else geom['coordinates']
        for poly in polys:
            ring = np.asarray(poly[0])
            if ring[:,0].min() > lon1 or ring[:,0].max() < lon0: continue
            if ring[:,1].min() > lat1 or ring[:,1].max() < lat0: continue
            patches.append(MplPoly(ring, closed=True))
    ax.add_collection(PatchCollection(patches, facecolor='#f6f3ec',
                                      edgecolor='#b0a998', linewidth=0.35, zorder=1))
except Exception as e:
    print('coastline skipped:', e)

ax.set_xlim(lon0, lon1); ax.set_ylim(lat0, lat1)
ax.set_aspect(1.0/np.cos(np.radians(63)))

# мареографы (все) — цвет по тренду уровня
for _, r in pd.concat([main, ctx_tg]).iterrows():
    if r['gnss'] == '—':
        tid = int(r['tg_id']); loc = store[f'TG{tid}']['tg_loc']
        val = r['tg_trend_full']
    else:
        loc = store[r['gnss']]['tg_loc']; val = r['tg_trend_ov']
        if np.isnan(val): val = r['tg_trend_full']
    ax.scatter(loc[1], loc[0], s=55, c=[cmap_s(norm_s(val))], edgecolors='k',
               linewidths=0.6, zorder=6)

# векторы VLM от GNSS-станций (пары + контекст)
SCALE = 0.014  # градус ш. на мм/год
for _, r in pd.concat([main, ctx_gn]).iterrows():
    code = r['gnss']
    if code not in GNSS_COORDS or np.isnan(r['vlm']): continue
    lat, lon = GNSS_COORDS[code]
    v = r['vlm']
    ax.annotate('', xy=(lon, lat + v*SCALE), xytext=(lon, lat),
                arrowprops=dict(arrowstyle='-|>', color=cmap_v(norm_v(v)),
                                lw=1.8, mutation_scale=14), zorder=7)
    ax.scatter([lon], [lat], s=26, marker='o', c=[cmap_v(norm_v(v))],
               edgecolors='k', linewidths=0.5, zorder=8)

# подписи портов
label_off = {'ONSA':(0.3,-0.42),'VIS0':(0.3,0.28),'LOV0':(0.35,0.42),'MAR6':(0.3,0.3),
             'VAAS':(0.3,-0.35),'TUOR':(0.35,-0.5),'METS':(0.3,0.42),'BUDP':(0.25,-0.55),
             'TRO1':(0.3,0.32),'VAR1':(0.35,0.32),'RIGA':(0.28,0.35),'REDZ':(0.2,-0.45),
             'PULK':(0.28,-0.45),'KIRU':(0.3,0.3),'SODA':(0.3,-0.38)}
for _, r in main.iterrows():
    lat, lon = GNSS_COORDS[r['gnss']]
    ax.annotate(r['name'], (lon, lat), xytext=(lon+0.25, lat+0.30), fontsize=8.3,
                color='#222', zorder=9,
                bbox=dict(boxstyle='round,pad=0.15', fc='white', ec='0.7', alpha=0.85))
for _, r in ctx_tg.iterrows():
    if r['gnss'] != '—':
        continue
    tid = int(r['tg_id']); loc = store[f'TG{tid}']['tg_loc']
    ax.annotate(r['name'], (loc[1], loc[0]), xytext=(loc[1]+0.2, loc[0]-0.42),
                fontsize=7.3, color='#555', zorder=9)

sm_v = plt.cm.ScalarMappable(cmap=cmap_v, norm=norm_v); sm_v.set_array([])
sm_s = plt.cm.ScalarMappable(cmap=cmap_s, norm=norm_s); sm_s.set_array([])
c1 = fig.colorbar(sm_v, ax=ax, fraction=0.032, pad=0.02, shrink=0.5)
c1.set_label('Движение коры по высоте (ГНСС), мм/год', fontsize=9)
c1.ax.tick_params(labelsize=8)
c2 = fig.colorbar(sm_s, ax=ax, fraction=0.032, pad=0.09, shrink=0.5)
c2.set_label('Тренд относительного уровня моря (мареограф), мм/год', fontsize=9)
c2.ax.tick_params(labelsize=8)
ax.annotate('', xy=(6.2, 69.3), xytext=(6.2, 69.3 - 10*SCALE),
            arrowprops=dict(arrowstyle='-|>', color='k', lw=1.6, mutation_scale=14))
ax.text(6.35, 69.05, '10 мм/год', fontsize=8)
ax.set_title('Движения земной коры по высоте и относительный уровень моря\n'
             'Балтика — Скандинавия (ГНСС NGL/IGS20 + PSMSL RLR)', fontsize=12.5)
ax.set_xlabel('Долгота, °E'); ax.set_ylabel('Широта, °N')
fig.tight_layout()
fig.savefig(f'{FIG}/fig1_map.png', dpi=170, bbox_inches='tight')
plt.close(fig)
print('fig1 done')

# ------------------------------------------------------------------ F2 bars
m2 = main.copy()
m2['lat_g'] = [GNSS_COORDS[c][0] for c in m2['gnss']]
m2 = m2.sort_values('lat_g')
labels = [f"{r['name']}" for _, r in m2.iterrows()]
x = np.arange(len(m2)); w = 0.38
fig, ax = plt.subplots(figsize=(11, 6.2))
ax.bar(x - w/2, m2['vlm'], w, color=cmap_v(norm_v(m2['vlm'])),
       edgecolor='k', linewidth=0.5, label='Движение коры по высоте (ГНСС)')
ax.bar(x + w/2, m2['tg_trend_ov'], w, color=cmap_s(norm_s(m2['tg_trend_ov'])),
       edgecolor='k', linewidth=0.5, label='Отн. уровень моря (мареограф)')
ax.scatter(x, m2['abs_sl'], marker='D', s=48, color='#2a2a2a', zorder=5,
           label="«Абсолютный» уровень (RSL + VLM)")
ax.axhline(0, color='k', lw=0.8)
ax.set_xticks(x); ax.set_xticklabels(labels, rotation=28, ha='right', fontsize=9)
ax.set_ylabel('мм/год')
ax.set_title(f"Компоненты высотного баланса по портам (эпоха совпадения рядов)  |  "
             f"средний «абсолютный» подъём {stats['abs_mean']:.1f} ± {stats['abs_std']:.1f} мм/год")
ax.legend(fontsize=9, loc='lower left')
fig.tight_layout()
fig.savefig(f'{FIG}/fig2_bars.png', dpi=170)
plt.close(fig)
print('fig2 done')

# ------------------------------------------------------------------ F3 scatter
fig, ax = plt.subplots(figsize=(8.6, 7.2))
for _, r in main.iterrows():
    ax.scatter(r['vlm'], r['tg_trend_ov'], s=62,
               c=[cmap_v(norm_v(r['vlm']))], edgecolors='k', linewidths=0.6, zorder=5)
    dx, dy = 0.25, 0.22
    if r['name'] in ('Турку',): dx, dy = 0.25, -0.45
    if r['name'] in ('Форсмарк',): dx, dy = 0.3, 0.28
    ax.annotate(r['name'], (r['vlm'], r['tg_trend_ov']),
                xytext=(r['vlm']+dx, r['tg_trend_ov']+dy), fontsize=8.6)
xx = np.linspace(-1.2, 10.4, 50)
ax.plot(xx, stats['slope']*xx + stats['b0'], color='crimson', lw=1.8,
        label=f"МНК-аппроксимация: наклон {stats['slope']:.2f},  r = {stats['r_corr']:.2f}")
for c in (2, 4, 6):
    ax.plot(xx, c - xx, ls='--', color='0.55', lw=1.0)
    ax.text(xx[8], c - xx[8] + 0.15, f"ABS = {c} мм/год", fontsize=7.8, color='0.45')
ax.axhline(0, color='k', lw=0.8); ax.axvline(0, color='k', lw=0.8)
ax.set_xlabel('Движение земной коры по высоте (ГНСС), мм/год')
ax.set_ylabel('Тренд относительного уровня моря, мм/год')
ax.set_title('Чем быстрее поднимается суша — тем быстрее «падает» уровень\n'
             'наклон ≈ −1 подтверждает геодезическую согласованность ГНСС и мареографов')
ax.legend(fontsize=9, loc='upper right')
ax.set_xlim(-1.2, 10.4); ax.set_ylim(-5.4, 5.6)
fig.tight_layout()
fig.savefig(f'{FIG}/fig3_scatter.png', dpi=170)
plt.close(fig)
print('fig3 done')

# ------------------------------------------------------------------ F4 series
def plot_series(code, ax):
    s = store[code]
    gn = s['gn']; tg = s['tg']
    if gn is not None and len(gn['t']):
        t = np.array(gn['t']); up = np.array(gn['up'])*1000
        up -= np.median(up)
        ax.plot(t, up, '.', ms=1.6, color='0.6', alpha=0.45, rasterized=True)
        A = np.column_stack([np.ones_like(t), t-2010,
                             np.sin(2*np.pi*t), np.cos(2*np.pi*t)])
        b = np.linalg.lstsq(A, up, rcond=None)[0]
        ax.plot(t, A@b, color='#1f77b4', lw=1.6,
                label=f"ГНСС {code}: {b[1]:+.1f} мм/год")
    if tg is not None and len(tg['t']):
        t2 = np.array(tg['t']); sl = np.array(tg['sl'])
        sl -= np.median(sl)
        ax.plot(t2, sl, '.', ms=3.0, color='#d68a2e', alpha=0.75)
        A2 = np.column_stack([np.ones_like(t2), t2-2010,
                              np.sin(2*np.pi*t2), np.cos(2*np.pi*t2)])
        b2 = np.linalg.lstsq(A2, sl, rcond=None)[0]
        ax.plot(t2, A2@b2, color='#b34d00', lw=1.6,
                label=f"мареограф (весь ряд): {b2[1]:+.1f} мм/год")
    ax.set_title(s['name'], fontsize=11)
    ax.legend(fontsize=8, loc='lower left')
    ax.set_xlim(1992, 2027)

fig, axs = plt.subplots(2, 2, figsize=(11.5, 8))
for code, ax in zip(['LOV0', 'VAAS', 'VAR1', 'ONSA'], axs.ravel()):
    plot_series(code, ax)
fig.suptitle('Примеры рядов: движения станций ГНСС по высоте и относительный уровень моря\n'
             '(отсчитаны от медианы; линии — линейный тренд с сезонными гармониками)',
             fontsize=12)
fig.tight_layout(rect=(0, 0, 1, 0.94))
fig.savefig(f'{FIG}/fig4_series.png', dpi=170)
plt.close(fig)
print('fig4 done')

# ------------------------------------------------------------------ F5 profile
fig, ax = plt.subplots(figsize=(8.6, 5.6))
codes = [c for c in list(main['gnss']) + list(ctx_gn['gnss']) if c in GNSS_COORDS]
vals  = [float(res[res['gnss'] == c]['vlm'].iloc[0]) for c in codes]
lats  = [GNSS_COORDS[c][0] for c in codes]
ispair = [c in list(main['gnss']) for c in codes]
for lat, v, p, c in zip(lats, vals, ispair, codes):
    ax.scatter(lat, v, s=70 if p else 46, marker='o' if p else '^',
               c=[cmap_v(norm_v(v))], edgecolors='k', linewidths=0.6, zorder=5)
    dxy = {'VAR1': (-0.8, -0.85), 'TRO1': (0.25, 0.3), 'ONSA': (0.25, -0.6),
           'VIS0': (-0.75, 0.35), 'LOV0': (-0.75, 0.3)}.get(c, (0.15, 0.3))
    ax.annotate(c, (lat, v), xytext=(lat+dxy[0], v+dxy[1]), fontsize=8)
ax.axhline(0, color='k', lw=0.8)
ax.set_xlabel('Широта станции, °N')
ax.set_ylabel('Движение по высоте, мм/год')
ax.set_title('Широтный профиль движений по высоте:\n'
             'максимум голоценового поднятия в Ботническом заливе (~63–66° с.ш.)')
ax.set_xlim(53.5, 80.5); ax.set_ylim(-2.2, 11.4)
fig.tight_layout()
fig.savefig(f'{FIG}/fig5_profile.png', dpi=170)
plt.close(fig)
print('fig5 done')
print('ALL FIGURES DONE')
