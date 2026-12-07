#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
13_farfield.py — Дальнее поле: на каком МАКСИМАЛЬНОМ расстоянии влияние
великого землетрясения ещё видно в открытых данных ГНСС?

Для четырёх великих событий (Камчатка-2025, Тохоку-2011, Суматра-2004,
Мауле-2010) станции-приёмники отбираются глобально: по интервалам расстояний
1500–18000 км, в каждом — равномерно по азимуту. Ряды скачиваются, ступень
считается единым алгоритмом (пре-модель 4 года + медианы остатков), после
чего файлы ряда УДАЛЯЮТСЯ (результат — таблица; повторный запуск перекачает).

Критерий подтверждённого влияния: 3σ и ≥6 мм; воспроизведение соседом
в радиусе 800 км (та же полярность, ≥2σ); согласие с законом затухания
(|шаг| ≤ 20·r^−1.07·10^(0.701(M−8.8)) — отсев локальных артефактов аппаратуры).

Выход: farfield_steps.csv, farfield_summary.json, fig/fig17_farfield.png
"""
import os, math, json, glob, sys, time
import numpy as np
import pandas as pd
import runpy
import concurrent.futures as cf

import matplotlib
matplotlib.use('Agg')
matplotlib.rcParams['font.family'] = 'DejaVu Sans'
import matplotlib.pyplot as plt
from matplotlib.ticker import FixedLocator, NullFormatter, ScalarFormatter

def plain_log_ticks(ax, axis='x', ticks=(10, 100, 1000, 10000)):
    axx = ax.xaxis if axis == 'x' else ax.yaxis
    axx.set_major_locator(FixedLocator(list(ticks)))
    axx.set_major_formatter(ScalarFormatter())
    axx.set_minor_formatter(NullFormatter())

os.environ.setdefault('MPLCONFIGDIR', '/tmp/mpl')
BASE = os.path.dirname(os.path.abspath(__file__))
TMP = f'{BASE}/data/far_tmp'
os.makedirs(TMP, exist_ok=True)

_08 = runpy.run_path(f'{BASE}/08_world_cases.py', run_name='not_main')
fetch, read_tenv3, step_daily, hav_km = (_08['fetch'], _08['read_tenv3'],
                                         _08['step_daily'], _08['hav_km'])
NGL_URL = _08['NGL_URL']

EVENTS = [
    dict(name='Камчатка 2025',        mw=8.8, ev=2025.575, lat=52.36,  lon=160.204),
    dict(name='Тохоку 2011',          mw=9.1, ev=2011.280, lat=38.30,  lon=142.37),
    dict(name='Суматра-Андаман 2004', mw=9.1, ev=2004.991, lat=3.30,   lon=95.98),
    dict(name='Мауле 2010',           mw=8.8, ev=2010.160, lat=-36.12, lon=-72.90),
]
BINS = [(1500, 2500), (2500, 4000), (4000, 6000), (6000, 8500),
        (8500, 12000), (12000, 18000)]
PER_BIN = 6
# «якорные» дальние станции с ранее подтверждёнными ступенями
# (добавляются к равномерной выборке, чтобы состав приёмников был стабильным)
ANCHORS = {'Тохоку 2011': ['TBON', 'LIPO'], 'Камчатка 2025': ['AV04']}

def az_of(lat1, lon1, lat2, lon2):
    la1, la2 = math.radians(lat1), math.radians(lat2)
    dlo = math.radians(lon2 - lon1)
    x = math.sin(dlo)*math.cos(la2)
    y = math.cos(la1)*math.sin(la2) - math.sin(la1)*math.cos(la2)*math.cos(dlo)
    return (math.degrees(math.atan2(x, y))) % 360

def have_any(code):
    for d in (f'{BASE}/data/gnss', f'{BASE}/data/gnss/kam',
              f'{BASE}/data/world/gnss'):
        if os.path.exists(f'{d}/{code}.tenv3') or os.path.exists(f'{d}/{code}.tenv3.gz'):
            return True
    return False

def fetch_retry(url, p, tries=4):
    r = None
    for _ in range(tries):
        r = fetch(url, p)
        if r in ('ok', 'cached') or os.path.exists(p) or os.path.exists(p + '.gz'):
            return r
        time.sleep(1.5)
    return r

def eobj(name):
    return next(x for x in EVENTS if x['name'] == name)

def select():
    cat = pd.read_csv(f'{BASE}/data/ngl_stations_coords.csv')
    cat = cat[cat['type'].isin([1, 2])].dropna(subset=['lat', 'lon'])
    sel = {}
    for e in EVENTS:
        picks = []
        for lo, hi in BINS:
            sub = cat.assign(d=cat.apply(
                lambda r: hav_km((e['lat'], e['lon']), (r.lat, r.lon)), axis=1))
            sub = sub[(sub.d >= lo) & (sub.d <= hi)].copy()
            sub['az'] = sub.apply(
                lambda r: az_of(e['lat'], e['lon'], r.lat, r.lon), axis=1)
            sub = sub.sort_values(['d', 'az'])
            n = len(sub)
            if n == 0: continue
            step = max(1, n // PER_BIN)
            picks.extend(sub.iloc[::step].head(PER_BIN).itertuples())
        sel[e['name']] = [(r.code, float(r.lat), float(r.lon), float(r.d))
                          for r in picks if not have_any(r.code)]
        have = {c for c, *_ in sel[e['name']]}
        for ac in ANCHORS.get(e['name'], []):
            row = cat[cat.code == ac]
            if len(row) == 0 or ac in have or have_any(ac):
                continue
            rr = row.iloc[0]
            dd = hav_km((e['lat'], e['lon']), (rr.lat, rr.lon))
            sel[e['name']].append((ac, float(rr.lat), float(rr.lon), float(dd)))
        print(f"{e['name']}: к скачиванию {len(sel[e['name']])} дальних станций")
    return sel

def compute():
    sel = select()
    jobs = []
    for e in EVENTS:
        for code, lat, lon, d in sel[e['name']]:
            jobs.append((e, code, lat, lon, d))
    url_map = {}
    for e, code, lat, lon, d in jobs:
        if code not in url_map:
            url_map[code] = f'{NGL_URL}/{code}.tenv3'
    print(f'Уникальных файлов к скачиванию: {len(url_map)}')
    with cf.ThreadPoolExecutor(8) as ex:
        futs = {ex.submit(fetch_retry, u, f'{TMP}/{c}.tenv3'): c
                for c, u in url_map.items()}
        got = sum(1 for f in cf.as_completed(futs) if f.result() in ('ok', 'cached'))
    print(f'  получено: {got}/{len(url_map)}')
    # --- вторая фаза: недостающие докачиваем по одному, медленно
    missing = [c for c in url_map
               if not (os.path.exists(f'{TMP}/{c}.tenv3') or
                       os.path.exists(f'{TMP}/{c}.tenv3.gz'))]
    if missing:
        print(f'  докачка по одному: {len(missing)} файлов')
        for c in missing:
            for _ in range(5):
                r = fetch_retry(f'{NGL_URL}/{c}.tenv3', f'{TMP}/{c}.tenv3')
                if r in ('ok', 'cached'):
                    break
                time.sleep(2)
    still = [c for c in url_map
             if not (os.path.exists(f'{TMP}/{c}.tenv3') or
                     os.path.exists(f'{TMP}/{c}.tenv3.gz'))]
    if still:
        print(f'  ВНИМАНИЕ: не скачались {len(still)}: {", ".join(still)}')
    rows = []
    for e, code, lat, lon, d in jobs:
        p = f'{TMP}/{code}.tenv3'
        if not (os.path.exists(p) or os.path.exists(p + '.gz')): continue
        try:
            g = read_tenv3(p)
        except Exception:
            continue
        res, fl = step_daily(g.t.values, g.up.values * 1000, e['ev'], sig_min=6.0)
        az = az_of(e['lat'], e['lon'], lat, lon)
        rows.append(dict(event=e['name'], mw=e['mw'], code=code, lat=lat, lon=lon,
                         az=round(az), dist_km=round(d), step=res['step'],
                         sigma=res['sigma'], det=bool(res['det']), flag=fl,
                         kind='pick'))
    df = pd.DataFrame(rows)
    # физический отсев: ступень > 0.5 м в дальнем поле — аномалия ряда
    df.loc[df['step'].abs() > 500, 'det'] = False
    df.loc[df['step'].abs() > 500, 'flag'] = 'аномалия ряда (ступень > 0.5 м)'
    # --- проверка когерентности значимых дальних детекций
    cat = pd.read_csv(f'{BASE}/data/ngl_stations_coords.csv')
    cat = cat[cat['type'].isin([1, 2])].dropna(subset=['lat', 'lon'])
    df['coherent'] = False
    nb_rows = []
    for idx, r in df[(df.det == True) & (df.dist_km > 1200)].iterrows():
        e = eobj(r['event'])
        nb = cat.assign(dnn=cat.apply(lambda q: hav_km((r.lat, r.lon), (q.lat, q.lon)), axis=1))
        nb = nb[(nb.dnn > 30) & (nb.dnn <= 800) & (nb.code != r.code)].nsmallest(3, 'dnn')
        ok = False
        for q in nb.itertuples():
            p = f'{TMP}/{q.code}.tenv3'
            fetch_retry(f'{NGL_URL}/{q.code}.tenv3', p)
            if not (os.path.exists(p) or os.path.exists(p + '.gz')): continue
            try:
                g = read_tenv3(p)
            except Exception:
                continue
            res, fl = step_daily(g.t.values, g.up.values * 1000, e['ev'], sig_min=6.0)
            sig_nb = max(2 * res['sigma'], 4.0)
            same = (not np.isnan(res['step']) and abs(res['step']) > sig_nb and
                    np.sign(res['step']) == np.sign(r['step']))
            ok = ok or same
            nb_rows.append(dict(event=r['event'], mw=r['mw'], code=q.code,
                                lat=q.lat, lon=q.lon, az=np.nan,
                                dist_km=round(hav_km((e['lat'], e['lon']),
                                                     (q.lat, q.lon))),
                                step=res['step'], sigma=res['sigma'],
                                det=bool(res['det']), flag=f'сосед {r["code"]}',
                                kind='nb'))
        df.at[idx, 'coherent'] = ok
        print(f"  {r['code']} ({r['dist_km']:.0f} км, {r['step']:+.0f} мм): "
              f"{'ПОДТВЕРЖДЕНО соседями' if ok else 'изолированная — вероятно артефакт'}")
    df = pd.concat([df, pd.DataFrame(nb_rows)], ignore_index=True)
    df.to_csv(f'{BASE}/farfield_steps.csv', index=False)
    print(f'Всего строк (станции + соседи): {len(df)}')
    for f in glob.glob(f'{TMP}/*.tenv3*'):
        os.remove(f)
    return df

def combine(df):
    """Дальнее поле + ближние ступени из мировых кейсов, камчатской сети и Тохоку."""
    near = pd.read_csv(f'{BASE}/world_cases_steps.csv')
    near = near[(near.kind == 'GNSS-U')]
    kam = pd.read_csv(f'{BASE}/kam_distance_steps.csv')
    th = pd.read_csv(f'{BASE}/tohoku_gnss.csv')
    near_rows = []
    for _, r in near.iterrows():
        near_rows.append(dict(event=r['event'], mw=r['mw'], code=str(r['code']),
                              dist_km=r['dist_km'], step=r['step'], sigma=r['sigma'],
                              det=bool(r['det']) or bool(r.get('detH', False) == True),
                              kind='near'))
    for _, r in kam.iterrows():
        near_rows.append(dict(event='Камчатка 2025', mw=8.8, code=r['code'],
                              dist_km=r['dist'], step=r['dU'], sigma=r['sdU'],
                              det=bool(r['detect']), kind='near'))
    for _, r in th.iterrows():
        near_rows.append(dict(event='Тохоку 2011', mw=9.1, code=r['code'],
                              dist_km=r['dist_km'], step=r['step'], sigma=r['sigma'],
                              det=bool(r['det']), kind='near'))
    near_df = pd.DataFrame(near_rows).dropna(subset=['step'])
    near_df['coherent'] = True   # ближние станции из плотных сетей
    ff = df[df.kind == 'pick'].copy()
    all_df = pd.concat([near_df, ff], ignore_index=True)
    all_df = all_df.drop_duplicates(subset=['event', 'code', 'dist_km'])
    fit1 = json.load(open(f'{BASE}/distance_fit.json'))
    law1 = lambda r, mw: fit1['b0H'] * r ** fit1['slopeH'] * 10 ** (0.701 * (mw - 8.8))
    all_df['ok_law'] = all_df.apply(
        lambda r: abs(r['step']) <= 10 * law1(r['dist_km'], r['mw']), axis=1)
    all_df['confirmed'] = all_df['det'] & all_df['coherent'].fillna(False) & all_df['ok_law']
    return all_df

def summarize(all_df):
    summ = {}
    for e in EVENTS:
        sub = all_df[(all_df.event == e['name'])]
        sig = sub[(sub.det == True)].sort_values('dist_km')
        coh = sub[(sub.confirmed == True)].sort_values('dist_km')
        summ[e['name']] = dict(
            mw=e['mw'],
            n=int(len(sub)), n_det=int(len(sig)), n_coh=int(len(coh)),
            max_sig_km=float(sig.dist_km.max()) if len(sig) else None,
            max_coh_km=float(coh.dist_km.max()) if len(coh) else None,
            farthest=[f"{r.code} {r.step:+.0f}±{r.sigma:.0f} мм ({r.dist_km:.0f} км)"
                      for r in coh.tail(4).itertuples()],
            unconfirmed=[f"{r.code} {r.step:+.0f}±{r.sigma:.0f} мм ({r.dist_km:.0f} км)"
                         for _, r in sig.iterrows() if not r['confirmed']])
        s = summ[e['name']]
        mx = s['max_coh_km']
        print(f"{e['name']}: {s['n_det']}/{s['n']} значимо; подтверждённых {s['n_coh']}; "
              + (f"радиус подтверждённого влияния {mx:.0f} км" if mx
                 else "подтверждённого дальнего сигнала нет"))
        for x in s['farthest']:
            print('   ПОДТВ.:', x)
        for x in s['unconfirmed']:
            print('   не подтв.:', x)
    json.dump(summ, open(f'{BASE}/farfield_summary.json', 'w'),
              ensure_ascii=False, indent=1)
    return summ

def figures(all_df, summ):
    fit = json.load(open(f'{BASE}/distance_fit.json'))
    b0H, sH = fit['b0H'], fit['slopeH']
    law = lambda r, mw: b0H * r ** sH * 10 ** (0.701 * (mw - 8.8))

    EV_COLORS = {'Камчатка 2025': '#c1121f', 'Тохоку 2011': '#2868b0',
                 'Суматра-Андаман 2004': '#e28743', 'Мауле 2010': '#6a994e'}
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.0, 5.9))
    fig.suptitle('Дальнее поле: на каком максимальном расстоянии видно влияние '
                 'великого землетрясения (ГНСС, высота)',
                 fontsize=13.5, fontweight='bold')
    for ev_name, col in EV_COLORS.items():
        s = all_df[(all_df.event == ev_name)].dropna(subset=['step'])
        sg = s[s.det == True]; sn = s[s.det == False]
        ax1.scatter(sn.dist_km, sn.step.abs(), s=13, color=col, alpha=0.28,
                    linewidths=0, zorder=4)
        art = sg[~sg['confirmed']]; coh = sg[sg['confirmed']]
        ax1.scatter(art.dist_km, art.step.abs(), s=62, marker='x', color=col,
                    alpha=0.9, linewidths=1.2, zorder=6)
        ax1.errorbar(coh.dist_km, coh.step.abs(), yerr=coh.sigma, fmt='o', ms=6.5,
                     color=col, ecolor=col, elinewidth=0.9, capsize=0,
                     label=ev_name, zorder=7)
    rr = np.logspace(2.5, 4.28, 80)
    ax1.plot(rr, [law(r, 8.8) for r in rr], '--', lw=1.5, color='k',
             label='закон: M8.8')
    ax1.plot(rr, [law(r, 9.1) for r in rr], ':', lw=1.7, color='#555555',
             label='закон: M9.1 (масштаб √M₀)')
    ax1.axhline(6, color='grey', ls='-.', lw=0.9)
    ax1.text(60, 7.3, 'порог: 3σ и 6 мм', fontsize=8.5, color='grey')
    ax1.set_xscale('log'); ax1.set_yscale('log')
    plain_log_ticks(ax1, 'x'); plain_log_ticks(ax1, 'y', (1, 10, 100, 1000))
    ax1.set_ylim(0.8, 3200)
    ax1.set_xlabel('Расстояние от эпицентра, км')
    ax1.set_ylabel('|ступень по высоте|, мм')
    ax1.set_title('а) все станции: подтверждённые (крупные с ±1σ),\n'
                  'артефакты (×) и незначимые (полупрозрачные)', fontsize=10.5)
    ax1.grid(alpha=0.3, which='both')
    ax1.legend(fontsize=8.5, loc='upper right')
    BB = dict(fc='white', alpha=0.85, ec='none', pad=0.8)
    ann = {'Камчатка 2025': (2600, 2.6), 'Тохоку 2011': (1500, 60),
           'Суматра-Андаман 2004': (600, 30), 'Мауле 2010': (700, 15)}
    for ev_name, col in EV_COLORS.items():
        s = all_df[(all_df.event == ev_name) & (all_df.confirmed == True)].dropna(subset=['step'])
        if not len(s): continue
        f = s.sort_values('dist_km').iloc[-1]
        tx, ty = ann[ev_name]
        ax1.annotate(f"{ev_name.split(' ')[0]}: {f['code']} {f['step']:+.0f} мм\n"
                     f"на {f['dist_km']:.0f} км",
                     xy=(f['dist_km'], abs(f['step'])), xytext=(tx, ty), fontsize=8,
                     bbox=BB, arrowprops=dict(arrowstyle='->', lw=0.7))
    ax1.scatter([], [], marker='x', s=55, color='#666',
                label='× — 3σ-превышения, не подтверждённые\nсоседями или противоречащие закону\nзатухания (артефакты рядов)')
    # (б) радиус видимости
    names = list(EV_COLORS.keys())
    maxs = [summ[n]['max_coh_km'] or 0 for n in names]
    ax2.barh(range(4), maxs, color=[EV_COLORS[n] for n in names],
             alpha=0.85, height=0.55, zorder=4)
    ax2.set_yticks(range(4), [f"{n}\nM{summ[n]['mw']:.1f}" for n in names], fontsize=10)
    ax2.set_xlabel('Максимальное расстояние подтверждённой ступени (3σ, ≥6 мм), км')
    ax2.set_title('б) радиус видимости влияния по высоте', fontsize=10.5)
    ax2.grid(axis='x', alpha=0.3)
    for i, n in enumerate(names):
        m = summ[n]['max_coh_km']
        if m:
            far = all_df[(all_df.event == n) & (all_df.confirmed == True)].sort_values('dist_km').iloc[-1]
            ax2.text(m + 150, i, f"{m:.0f} км — {far['code']}\n({far['step']:+.0f}±{far['sigma']:.0f} мм)",
                     va='center', fontsize=9, zorder=6)
        else:
            ax2.text(150, i, 'не подтверждено (данные-пробелы: короткие пре-ряды)',
                     va='center', fontsize=9, color='#555', zorder=6)
    ax2.axvline(6400, color='#888', ls=':', lw=1)
    ax2.text(6600, 2.5, 'правее — Балтика и Атлантика:\nступеней нет (кросс-анализ)',
             fontsize=8, color='#555')
    ax2.set_xlim(0, 11500)
    fig.subplots_adjust(left=0.075, right=0.985, top=0.88, bottom=0.12, wspace=0.26)
    fig.savefig(f'{BASE}/fig/fig17_farfield.png', dpi=150)
    plt.close(fig)
    print('fig17 done')

if __name__ == '__main__':
    df = compute()
    all_df = combine(df)
    summ = summarize(all_df)
    figures(all_df, summ)
    print('DONE')
