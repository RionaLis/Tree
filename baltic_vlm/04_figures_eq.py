#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""04_figures_eq.py — рисунки по разделу «Землетрясения и уровень моря»."""
import os, math, json
from gzio import open_txt
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
matplotlib.rcParams['font.family'] = 'DejaVu Sans'
import matplotlib.pyplot as plt

os.environ.setdefault('MPLCONFIGDIR', '/tmp/mpl')
BASE = os.path.dirname(os.path.abspath(__file__))
FIG = f'{BASE}/fig'
os.makedirs(FIG, exist_ok=True)

plt.rcParams.update({'axes.grid': True, 'grid.alpha': 0.25,
                     'axes.titlesize': 11.5, 'axes.labelsize': 10.5, 'font.size': 10})

def read_rlr(path):
    rows = []
    for line in open_txt(path):
        p = [x.strip() for x in line.split(';')]
        if len(p) >= 2:
            try: t, v = float(p[0]), float(p[1])
            except ValueError: continue
            miss = int(p[2]) if len(p) > 2 and p[2].lstrip('-').isdigit() else 0
            if v > -9000 and miss <= 15: rows.append((t, v))
    return pd.DataFrame(rows, columns=['t', 'sl'])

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
    return beta

def design(t):
    t = np.asarray(t)
    return np.column_stack([np.ones_like(t), t - 2010.0,
                            np.sin(2*np.pi*t), np.cos(2*np.pi*t),
                            np.sin(4*np.pi*t), np.cos(4*np.pi*t)])

res = pd.DataFrame(json.load(open(f'{BASE}/events_steps.json')))

def tg_series(tid):
    return read_rlr(f'{BASE}/data/tg/{tid}.rlrdata')

def gnss_up(code):
    rows = []; st = None
    gpath = f'{BASE}/data/gnss/{code}.tenv3'
    if not (os.path.exists(gpath) or os.path.exists(gpath + '.gz')):
        gpath = f'{BASE}/data/gnss/kam/{code}.tenv3'
    from datetime import datetime, timedelta
    def mjd2year(mjd):
        d = datetime(1858, 11, 17) + timedelta(days=float(mjd))
        return d.year + (d.timetuple().tm_yday - 1 + d.hour / 24) / 365.25
    for line in open_txt(gpath):
        p = line.split()
        if len(p) >= 23 and not p[1].startswith('#'):
            if st is None:
                if p[0].isupper() and len(p[0]) == 4 and p[0].isalnum() and p[0] != 'SITE':
                    st = p[0]
                else:
                    continue
            if p[0] == st:
                try: rows.append((mjd2year(float(p[3])), float(p[12])))
                except ValueError: pass
    return pd.DataFrame(rows, columns=['t', 'up'])

# ============================================================ fig6 Камчатка
ev_t = 2025.575
fig, axs = plt.subplots(3, 1, figsize=(11, 11.5), sharex=True,
                        gridspec_kw=dict(height_ratios=[1.15, 1, 1]))

# (a) мареограф Петропавловск
ax = axs[0]
tg = tg_series(824)
sub = tg[(tg.t >= 2015) & (tg.t <= 2026.05)]
sl = sub['sl'].values - sub['sl'].median()
ax.plot(sub.t, sl, 'o-', ms=3.5, lw=0.8, color='#d68a2e', label='месячные MSL (PSMSL RLR)')
mpre = (tg.t >= 2015) & (tg.t <= ev_t - 0.05)
beta = irls_huber(design(tg.t[mpre]), tg.sl[mpre])
tt = np.linspace(2015, 2026.1, 400)
ax.plot(tt, design(tt) @ beta - sub['sl'].median(), '--', color='0.35', lw=1.3,
        label='пред-модель (тренд + сезонные гармоники)')
ax.axvline(ev_t, color='crimson', lw=1.4)
ax.text(ev_t + 0.04, ax.get_ylim()[0]*0 + 320, '29.07.2025  M8.8', color='crimson', fontsize=10)
r = res[(res.event == 'Камчатка 2025') & (res.kind == 'TG')].iloc[0]
ax.annotate(f"ступень RSL: {r['step']:+.0f} ± {r['step_sig']:.0f} мм\n(берег опустился)",
            xy=(ev_t + 0.35, r['step'] - 60), xytext=(2021.2, 210),
            fontsize=10.5, arrowprops=dict(arrowstyle='->', lw=1.1),
            bbox=dict(boxstyle='round', fc='#fff3e6', ec='#d68a2e'))
ax.set_ylabel('уровень отн. медианы, мм')
ax.set_title('(а) Мареограф Петропавловск-Камчатский (PSMSL №824), 126 км от эпицентра')
ax.legend(fontsize=9, loc='lower right')
ax.set_ylim(-350, 420)

# (b) GNSS PETT
ax = axs[1]
g = gnss_up('PETT'); g['up'] *= 1000
g = g[g.t >= 2015]
g['up'] -= g[g.t < ev_t]['up'].median()
ax.plot(g.t, g.up, '.', ms=1.4, color='0.55', alpha=0.5)
r = res[(res.event == 'Камчатка 2025') & (res.kind == 'GNSS-U') & (res.st == 'PETT')].iloc[0]
ax.annotate(f"ступень по высоте (U): {r['step']:+.0f} ± {r['step_sig']:.0f} мм;\n"
            f"горизонталь ≈ 1.0 м к очагу;\nпостсейсмическая скорость {r['post_trend']:+.0f} мм/год",
            xy=(ev_t + 0.1, -60), xytext=(2019.6, -88), fontsize=9.5,
            arrowprops=dict(arrowstyle='->', lw=1.1),
            bbox=dict(boxstyle='round', fc='#e8f0fe', ec='#1f77b4'))
ax.axvline(ev_t, color='crimson', lw=1.4)
ax.set_ylim(-100, 60)
ax.set_ylabel('PETT (Петропавловск), мм')
ax.set_title('(б) ГНСС PETT — высота (NGL, IGS20)')

# (c) GNSS SKUR
ax = axs[2]
g = gnss_up('SKUR'); g['up'] *= 1000
g = g[g.t >= 2015]
g['up'] -= g[g.t < ev_t]['up'].median()
ax.plot(g.t, g.up, '.', ms=1.4, color='0.55', alpha=0.5)
r = res[(res.event == 'Камчатка 2025') & (res.kind == 'GNSS-U') & (res.st == 'SKUR')].iloc[0]
ax.annotate(f"ступень по высоте (U): {r['step']:+.0f} ± {r['step_sig']:.0f} мм; горизонталь ≈ 2.0 м;\n"
            f"постсейсмическая скорость {r['post_trend']:+.0f} мм/год",
            xy=(ev_t + 0.1, -155), xytext=(2019.3, -238), fontsize=9.5,
            arrowprops=dict(arrowstyle='->', lw=1.1),
            bbox=dict(boxstyle='round', fc='#e8f0fe', ec='#1f77b4'))
ax.axvline(ev_t, color='crimson', lw=1.4)
ax.set_ylim(-260, 50)
ax.set_ylabel('SKUR (Озерновский), мм')
ax.set_xlabel('год')
ax.set_title('(в) ГНСС SKUR — высота, 340 км от эпицентра')
ax.set_xlim(2015, 2026.95)
fig.suptitle('Камчатское землетрясение M8.8 (29.07.2025): косейсмическая ступень '
             'и постсейсмическая релаксация', fontsize=12.5)
fig.tight_layout(rect=(0, 0, 1, 0.95))
fig.savefig(f'{FIG}/fig6_kamchatka.png', dpi=170)
plt.close(fig)
print('fig6 done')

# ============================================================ fig7 Тохоку
ev_t = 2011.193
tg_ids = [(131, 'Аюукава'), (1345, 'Сома'), (635, 'Онахама'), (1364, 'Офунато II'), (1149, 'Мияко II')]
fig, axs = plt.subplots(2, 3, figsize=(13.5, 7.6))
for (tid, name), ax in zip(tg_ids, axs.ravel()):
    tg = tg_series(tid)
    sub = tg[(tg.t >= 2005) & (tg.t <= 2026.05)]
    base = sub[sub.t < ev_t]['sl'].median()
    sl = sub['sl'].values - base
    ax.plot(sub.t, sl, 'o-', ms=2.6, lw=0.7, color='#d68a2e')
    mpre = (tg.t >= ev_t - 12) & (tg.t <= ev_t - 0.05)
    beta = irls_huber(design(tg.t[mpre]), tg.sl[mpre])
    tt = np.linspace(2005, 2018, 300)
    ax.plot(tt, design(tt) @ beta - base, '--', color='0.4', lw=1.0)
    ax.axvline(ev_t, color='crimson', lw=1.2)
    r = res[(res.event == 'Тохоку 2011') & (res.id == tid)].iloc[0]
    txt = f"ступень: {r['step']:+.0f}±{r['step_sig']:.0f} мм"
    if not pd.isna(r['post_trend']):
        txt += f"\nвосстановление: {r['post_trend']:+.0f} мм/год"
    ax.annotate(txt, xy=(0.03, 0.94), xycoords='axes fraction', va='top', fontsize=9,
                bbox=dict(boxstyle='round', fc='#fff3e6', ec='#d68a2e', alpha=0.9))
    if not pd.isna(r['gap_yr']) and r['gap_yr'] > 0.2:
        ax.annotate(f"перерыв {r['gap_yr']:.1f} г", xy=(0.03, 0.06), xycoords='axes fraction',
                    fontsize=8.5, color='crimson')
    ax.set_title(name, fontsize=11)
    ax.set_xlim(2005, 2026.1)
    from matplotlib.ticker import MaxNLocator
    ax.xaxis.set_major_locator(MaxNLocator(6))
fig.delaxes(axs.ravel()[5])
ax6 = fig.add_subplot(2, 3, 6)
ax6.axis('off')
ax6.text(0.05, 0.85, 'Тохоку M9.1 (11.03.2011):', fontsize=11, weight='bold')
ax6.text(0.05, 0.72, '• ступени RSL +0.50…+0.83 м на\n  расстояниях 76–200 км', fontsize=10)
ax6.text(0.05, 0.54, '• у разрушенных цунами постов —\n  перерывы 2–4.6 года', fontsize=10)
ax6.text(0.05, 0.36, '• частичное восстановление\n  (−22…−67 мм/год), остаточные\n  ступени сохраняются 15 лет', fontsize=10)
fig.suptitle('Косейсмические ступени уровня моря на мареографах севера Хонсю (Тохоку, 2011)',
             fontsize=12.5)
fig.tight_layout(rect=(0, 0, 1, 0.94))
fig.savefig(f'{FIG}/fig7_tohoku.png', dpi=170)
plt.close(fig)
print('fig7 done')

# ============================================================ fig8 Аляска + Чили
fig, axs = plt.subplots(2, 2, figsize=(12.5, 8.2))
# Аляска 1964
ev_t = 1964.242
for (tid, name), ax, xlim in [((445, 'Якутат'), axs[0][0], (1950, 1976)),
                               ((426, 'Ситка'), axs[0][1], (1950, 1976))]:
    tg = tg_series(tid)
    sub = tg[(tg.t >= xlim[0]) & (tg.t <= xlim[1])]
    base = sub[sub.t < ev_t]['sl'].median()
    ax.plot(sub.t, sub.sl - base, 'o-', ms=3, lw=0.7, color='#8c564b')
    mpre = (tg.t >= ev_t - 14) & (tg.t <= ev_t - 0.05)
    beta = irls_huber(design(tg.t[mpre]), tg.sl[mpre])
    tt = np.linspace(xlim[0], xlim[1], 300)
    ax.plot(tt, design(tt) @ beta - base, '--', color='0.4', lw=1.0)
    ax.axvline(ev_t, color='crimson', lw=1.2)
    r = res[(res.event == 'Аляска 1964') & (res.id == tid)].iloc[0]
    txt = f"ступень: {r['step']:+.0f}±{r['step_sig']:.0f} мм"
    if not pd.isna(r['gap_yr']) and r['gap_yr'] > 0.2:
        txt += f"\nперерыв {r['gap_yr']:.1f} г"
    ax.annotate(txt, xy=(0.03, 0.94), xycoords='axes fraction', va='top', fontsize=9.5,
                bbox=dict(boxstyle='round', fc='#f7ece7', ec='#8c564b', alpha=0.9))
    ax.set_title(f'{name} — Аляска M9.2 (28.03.1964)', fontsize=11)
    ax.set_xlim(xlim); ax.set_ylabel('мм')
# Чили 2010
ev_t = 2010.159
for (tid, name), ax in [((571, 'Талькауано'), axs[1][0]), ((499, 'Вальпараисо'), axs[1][1])]:
    tg = tg_series(tid)
    sub = tg[(tg.t >= 2003) & (tg.t <= 2016)]
    base = sub[sub.t < ev_t]['sl'].median()
    ax.plot(sub.t, sub.sl - base, 'o-', ms=3, lw=0.7, color='#2ca02c')
    mpre = (tg.t >= ev_t - 12) & (tg.t <= ev_t - 0.05)
    beta = irls_huber(design(tg.t[mpre]), tg.sl[mpre])
    tt = np.linspace(2003, 2016, 300)
    ax.plot(tt, design(tt) @ beta - base, '--', color='0.4', lw=1.0)
    ax.axvline(ev_t, color='crimson', lw=1.2)
    r = res[(res.event == 'Мауле 2010') & (res.id == tid)].iloc[0]
    ax.annotate(f"ступень: {r['step']:+.0f}±{r['step_sig']:.0f} мм",
                xy=(0.03, 0.94), xycoords='axes fraction', va='top', fontsize=9.5,
                bbox=dict(boxstyle='round', fc='#e9f5e9', ec='#2ca02c', alpha=0.9))
    ax.set_title(f'{name} — Мауле M8.8 (27.02.2010)', fontsize=11)
    ax.set_xlim(2003, 2016); ax.set_ylabel('мм')
fig.suptitle('Аляска 1964 и Мауле 2010: ступени в фондах RLR (оговорка: возможное '
             'перенивелирование datum при восстановлении постов)', fontsize=12)
fig.tight_layout(rect=(0, 0, 1, 0.94))
fig.savefig(f'{FIG}/fig8_alaska_chile.png', dpi=170)
plt.close(fig)
print('fig8 done')

# ============================================================ fig9 сводка
fig, ax = plt.subplots(figsize=(11, 7.6))
colors = {'Аляска 1964': '#8c564b', 'Мауле 2010': '#2ca02c',
          'Тохоку 2011': '#1f77b4', 'Камчатка 2025': '#d62728',
          'Калининград 2004': '0.45', 'Озерновский 2026': '0.45'}
seen = set()
for ev_name, grp in res.groupby('event'):
    for _, r in grp.iterrows():
        if pd.isna(r['step']):
            continue
        kind = str(r['kind'])
        if kind.startswith('GNSS') and not kind.endswith('-U'):
            continue  # только вертикаль GNSS
        is_gnss = kind == 'GNSS-U'
        lbl = f"{ev_name} (M{r['M']:.1f})" + (' — ГНСС (высота)' if is_gnss else ' — мареограф (RSL)')
        ax.errorbar(r['dist_km'], r['step'], yerr=r['step_sig'],
                    marker='^' if is_gnss else 'o', ms=10 if r['M'] >= 8.8 else 7,
                    mfc=colors[ev_name], mec='k', mew=0.6, lw=1.1, capsize=3,
                    ls='none', zorder=5, label=(lbl if lbl not in seen else None))
        seen.add(lbl)
ax.axhline(0, color='k', lw=0.8)
labels_pts = {
    ('Тохоку 2011', 'Офунато II'): ('Офунато', (8, 15)),
    ('Тохоку 2011', 'Онахама'): ('Онахама', (10, 12)),
    ('Тохоку 2011', 'Аюукава'): ('Аюукава', (-8, 16)),
    ('Тохоку 2011', 'Сома'): ('Сома', (-6, 18)),
    ('Камчатка 2025', 'Петропавловск-Камчатский'): ('Петропавловск (RSL)', (10, 10)),
    ('Камчатка 2025', 'PETT'): ('PETT (GNSS)', (12, -4)),
    ('Камчатка 2025', 'SKUR'): ('SKUR (GNSS)', (14, -12)),
    ('Аляска 1964', 'Ситка'): ('Ситка', (-6, -30)),
    ('Аляска 1964', 'Якутат'): ('Якутат', (10, 12)),
    ('Мауле 2010', 'Талькауано'): ('Талькауано', (-6, -30)),
    ('Мауле 2010', 'Вальпараисо'): ('Вальпараисо', (8, 14)),
    ('Озерновский 2026', 'SKUR'): ('SKUR (контроль)', (12, 10)),
}
for (evname, stname), (label, off) in labels_pts.items():
    sub = res[(res.event == evname) & (res.st == stname)].dropna(subset=['step'])
    for _, r in sub.iterrows():
        kind = str(r['kind'])
        if kind.startswith('GNSS') and not kind.endswith('-U'):
            continue
        ax.annotate(label, (r['dist_km'], r['step']),
                    xytext=(r['dist_km'] + off[0], r['step'] + off[1]), fontsize=8.8)
ax.annotate('Калининград M5.4: ступени нет\n(мареограф: пробел данных 1991–2016)',
            (14, 60), xytext=(30, 320), fontsize=9, color='0.4',
            arrowprops=dict(arrowstyle='->', lw=0.9, color='0.5'))
ax.set_xlabel('Расстояние от эпицентра, км')
ax.set_ylabel('Косейсмическая ступень, мм\n(RSL: «+» = берег опустился / уровень вырос; ГНСС-U: «−» = опускание по высоте)')
ax.set_title('Косейсмические ступени: единая картина по четырем великим землетрясениям\n'
             'и отрицательные контроли (M5.4 Балтика; глубокий M6.9 — ступень < 15 мм)')
ax.set_ylim(-450, 980)
ax.set_xlim(-15, 900)
ax.legend(fontsize=8.6, ncol=2, loc='upper right')
fig.tight_layout()
fig.savefig(f'{FIG}/fig9_summary.png', dpi=170)
plt.close(fig)
print('fig9 done')
print('ALL EQ FIGURES DONE')
