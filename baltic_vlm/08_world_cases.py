#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
08_world_cases.py — Часть 4. Мировые кейсы: как реагируют мареографы и ГНСС
на значимые землетрясения по всему миру (ступень, знак, радиус, восстановление).

Станции выбираются АВТОМАТИЧЕСКИ из каталогов data/psmsl_stations.csv
(мареографы, ближайшие к эпицентру) и data/ngl_stations_coords.csv (ГНСС),
файлы докачиваются при отсутствии (NGL/PSMSL). Ступень ГНСС — робастная
модель «тренд+годовая гармоника» по 4 годам ДО события + медиана остатков
после события (fallback — медианные разности в адаптивных окнах, как в
05_distance.py); ступень мареографа — та же схема по месячным данным PSMSL.
Выход: world_cases_steps.csv, world_cases_summary.json,
fig/fig12_world_cases.png, fig/fig13_examples.png.
"""
import os, math, json, glob, sys, gzip
from gzio import open_txt, resolve as gz_resolve
import numpy as np
import pandas as pd
import urllib.request
import concurrent.futures as cf

import matplotlib
matplotlib.use('Agg')
matplotlib.rcParams['font.family'] = 'DejaVu Sans'
import matplotlib.pyplot as plt
from matplotlib.ticker import FixedLocator, NullFormatter, ScalarFormatter

def plain_log_ticks(ax, axis='x', ticks=(10, 100, 1000, 10000)):
    """На лог-осях подписи 10, 100, 1000 вместо степенных."""
    axaxis = ax.xaxis if axis == 'x' else ax.yaxis
    axaxis.set_major_locator(FixedLocator(list(ticks)))
    axaxis.set_major_formatter(ScalarFormatter())
    axaxis.set_minor_formatter(NullFormatter())

os.environ.setdefault('MPLCONFIGDIR', '/tmp/mpl')
BASE = os.path.dirname(os.path.abspath(__file__))
GNSS_DIR = f'{BASE}/data/world/gnss'
TG_DIR = f'{BASE}/data/world/tg'
NGL_URL = 'https://geodesy.unr.edu/gps_timeseries/IGS20/tenv3/IGS20'
PSMSL_URL = 'https://psmsl.org/data/obtaining/rlr.monthly.data'
os.makedirs(GNSS_DIR, exist_ok=True); os.makedirs(TG_DIR, exist_ok=True)

# ---------------------------------------------------------------- события
EVENTS = [
 dict(name='Суматра-Андаман 2004', mw=9.1, ev=2004.991, lat=3.30,  lon=95.98,
      r_gnss=4500, r_tg=800, n_gnss=6, n_tg=4,
      extra_gnss=['NTUS', 'COCO', 'DGAR', 'IISC', 'BAKO'], extra_tg=[446, 2222]),
 dict(name='Ниас 2005',            mw=8.6, ev=2005.240, lat=2.09,  lon=97.11, r_gnss=800,  r_tg=500, n_gnss=5, n_tg=3),
 dict(name='Токачи-оки 2003',      mw=8.0, ev=2003.734, lat=41.81, lon=144.05, r_gnss=400, r_tg=300, n_gnss=6, n_tg=4),
 dict(name='Симиушир 2006',        mw=8.3, ev=2006.878, lat=46.62, lon=153.24, r_gnss=900, r_tg=0,   n_gnss=6, n_tg=0),
 dict(name='Самоа 2009',           mw=8.1, ev=2009.744, lat=-15.49, lon=-172.10, r_gnss=800, r_tg=600, n_gnss=6, n_tg=3),
 dict(name='Мауле 2010',           mw=8.8, ev=2010.160, lat=-36.12, lon=-72.90, r_gnss=400, r_tg=350, n_gnss=6, n_tg=2),
 dict(name='Икике 2014',           mw=8.2, ev=2014.249, lat=-19.64, lon=-70.76, r_gnss=400, r_tg=300, n_gnss=6, n_tg=3),
 dict(name='Ильяпель 2015',        mw=8.3, ev=2015.711, lat=-31.55, lon=-71.85, r_gnss=400, r_tg=350, n_gnss=6, n_tg=2),
 dict(name='Кайкоура 2016',        mw=7.8, ev=2016.871, lat=-42.30, lon=173.85, r_gnss=300, r_tg=500, n_gnss=6, n_tg=4),
 dict(name='Чигник 2021',          mw=8.2, ev=2021.576, lat=55.36, lon=-158.49, r_gnss=600, r_tg=400, n_gnss=6, n_tg=3),
 dict(name='Турция 2023',          mw=7.8, ev=2023.099, lat=37.174, lon=37.042, r_gnss=600, r_tg=700, n_gnss=8, n_tg=4),
 dict(name='Кермадек 2021',        mw=8.1, ev=2021.172, lat=-29.735, lon=-177.282, r_gnss=300, r_tg=1200, n_gnss=6, n_tg=4),
 dict(name='Чиапас 2017',          mw=8.2, ev=2017.685, lat=15.022, lon=-93.899, r_gnss=600, r_tg=600, n_gnss=6, n_tg=4),
 dict(name='Арекипа 2001',         mw=8.4, ev=2001.476, lat=-16.264, lon=-73.647, r_gnss=400, r_tg=600, n_gnss=6, n_tg=3),
 dict(name='Биак 1996',            mw=8.2, ev=1996.129, lat=-1.85,  lon=136.35, r_gnss=600, r_tg=800, n_gnss=5, n_tg=3),
 dict(name='Ното 2024',            mw=7.6, ev=2024.004, lat=37.50,  lon=137.24, r_gnss=200, r_tg=300, n_gnss=6, n_tg=4),
 dict(name='Хуалянь 2024',         mw=7.4, ev=2024.168, lat=24.03,  lon=121.59, r_gnss=300, r_tg=400, n_gnss=5, n_tg=3),
 dict(name='Бенгкулу 2007',        mw=8.5, ev=2007.699, lat=-4.49,  lon=101.61, r_gnss=600, r_tg=500, n_gnss=6, n_tg=2),
]

# ---------------------------------------------------------------- utils
def hav_km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, [a[0], a[1], b[0], b[1]])
    return 6371*2*math.asin(math.sqrt(math.sin((la2-la1)/2)**2 +
             math.cos(la1)*math.cos(la2)*math.sin((lo2-lo1)/2)**2))

def mjd2year(mjd):
    from datetime import datetime, timedelta
    d = datetime(1858, 11, 17) + timedelta(days=float(mjd))
    return d.year + (d.timetuple().tm_yday - 1 + d.hour / 24) / 365.25

def read_tenv3(path):
    rows = []
    with open_txt(path) as fh:
        for line in fh:
            p = line.split()
            if len(p) >= 23 and not p[1].startswith('#'):
                try:
                    rows.append((mjd2year(float(p[3])), float(p[8]), float(p[10]), float(p[12])))
                except (ValueError, IndexError): pass
    g = pd.DataFrame(rows, columns=['t','e','n','up']).dropna()
    return g.sort_values('t').reset_index(drop=True)

def read_rlr(path):
    rows = []
    with open_txt(path) as fh:
        for line in fh:
            p = [x.strip() for x in line.split(';')]
            if len(p) >= 2:
                try: t, v = float(p[0]), float(p[1])
                except ValueError: continue
                miss = int(p[2]) if len(p) > 2 and p[2].lstrip('-').isdigit() else 0
                if v > -9000 and miss <= 15:
                    rows.append((t, v))
    return pd.DataFrame(rows, columns=['t','sl']).sort_values('t').reset_index(drop=True)

def irls_huber(X, y, c=1.345, niter=25):
    w = np.ones(len(y))
    beta = np.linalg.lstsq(X * w[:, None], y * w, rcond=None)[0]
    for _ in range(niter):
        r = y - X @ beta
        s = 1.4826 * np.median(np.abs(r - np.median(r)))
        if s <= 0: break
        rr = np.abs(r) / (c * s)
        w = np.where(rr <= 1, 1.0, 1.0 / np.maximum(rr, 1e-12))
        beta = np.linalg.lstsq(X * w[:, None], y * w, rcond=None)[0]
    return beta, s

def design4(t):
    t = np.asarray(t, float)
    return np.column_stack([np.ones_like(t), t - 2000.0,
                            np.sin(2*np.pi*t), np.cos(2*np.pi*t)])

def neff_pre(r, n):
    """Эффективное число месячных наблюдений в пре-окне (AR(1))."""
    if n > 24:
        r1 = float(np.corrcoef(r[:-1], r[1:])[0, 1])
        r1 = min(max(r1, -0.99), 0.99)
        return max(n * (1 - r1) / (1 + r1), 1)
    return max(n, 1)

def ar1_neff(r):
    n = len(r)
    if n < 20: return max(n, 1)
    r1 = float(np.corrcoef(r[:-1], r[1:])[0, 1])
    r1 = min(max(r1, -0.99), 0.99)
    return max(n * (1 - r1) / (1 + r1), 2)

# ---------------------------------------------------------------- скачивание
def fetch(url, path):
    if (os.path.exists(path) and os.path.getsize(path) > 2000) or \
       (os.path.exists(path + '.gz') and os.path.getsize(path + '.gz') > 1500):
        return 'cached'
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=40) as r:
            data = r.read()
        head = data[:400].decode('utf-8', 'ignore').lower()
        if '<html' in head or 'not found' in head or len(data) < 2000:
            return '404'
        if path.endswith('.tenv3'):
            data = gzip.compress(data); path += '.gz'
        with open(path, 'wb') as f:
            f.write(data)
        return 'ok'
    except Exception:
        return '404'

def gnss_path(code):
    for p in (f'{GNSS_DIR}/{code}.tenv3', f'{GNSS_DIR}/{code}.tenv3.gz',
              f'{BASE}/data/gnss/{code}.tenv3', f'{BASE}/data/gnss/{code}.tenv3.gz',
              f'{BASE}/data/gnss/kam/{code}.tenv3', f'{BASE}/data/gnss/kam/{code}.tenv3.gz'):
        if os.path.exists(p): return p
    return None

def tg_path(tid):
    for p in (f'{TG_DIR}/{tid}.rlrdata', f'{BASE}/data/tg/{tid}.rlrdata'):
        if os.path.exists(p): return p
    return None

def select_and_download():
    tg_cat = pd.read_csv(f'{BASE}/data/psmsl_stations.csv').dropna(subset=['lat', 'lon'])
    gn_cat = pd.read_csv(f'{BASE}/data/ngl_stations_coords.csv')
    gn_cat = gn_cat[gn_cat['type'].isin([1, 2])].dropna(subset=['lat', 'lon'])
    jobs_gnss, jobs_tg = [], []
    sel = {}
    for e in EVENTS:
        epi = (e['lat'], e['lon'])
        code_latlon = {}
        if e['n_gnss'] or e.get('extra_gnss'):
            gfull = gn_cat.assign(d=gn_cat.apply(lambda r: hav_km(epi, (r.lat, r.lon)), axis=1))
            g = gfull[gfull.d <= e['r_gnss']].nsmallest(e['n_gnss'], 'd')
            codes = list(g.code)
            for c in e.get('extra_gnss', []):
                if c in set(gn_cat.code): codes.append(c)
            # --- дальние пункты: равномерно по расстоянию до 1500 км
            r0 = max(e['r_gnss'], 300)
            far_cfg = ([(r0, 800, 3), (800, 1500, 4)] if r0 < 800
                       else [(r0, 1500, 4)])
            for lo, hi, k in far_cfg:
                gf = gfull[(gfull.d > lo) & (gfull.d <= hi)].sort_values('d')
                if len(gf) == 0: continue
                stp = max(1, len(gf) // k)
                codes += list(gf.iloc[::stp].head(k).code)
            codes = list(dict.fromkeys(codes))
            print(f"  {e['name']}: ГНСС {len(codes)} станций "
                  f"(до {max(gfull[gfull.code.isin(codes)].d):.0f} км)")
            for c in codes:
                row = gn_cat[gn_cat.code == c].iloc[0]
                code_latlon[c] = (float(row.lat), float(row.lon))
                if gnss_path(c) is None:
                    jobs_gnss.append((c, f'{NGL_URL}/{c}.tenv3', f'{GNSS_DIR}/{c}.tenv3'))
        tg_sel = {}
        if e['n_tg'] or e.get('extra_tg'):
            tfull = tg_cat.assign(d=tg_cat.apply(lambda r: hav_km(epi, (r.lat, r.lon)), axis=1))
            t = tfull[tfull.d <= e['r_tg']].nsmallest(e['n_tg'], 'd')
            ids = [int(v) for v in t.station]
            if 0 < e['r_tg'] < 800:
                tf2 = tfull[(tfull.d > e['r_tg']) & (tfull.d <= 800)].nsmallest(2, 'd')
                ids += [int(v) for v in tf2.station]
            for i in e.get('extra_tg', []): ids.append(int(i))
            ids = sorted(set(ids))
            for i in ids:
                row = tg_cat[tg_cat.station.astype(int) == i].iloc[0]
                tg_sel[i] = dict(name=str(row['name']), lat=float(row.lat), lon=float(row.lon))
                if tg_path(i) is None:
                    jobs_tg.append((str(i), f'{PSMSL_URL}/{i}.rlrdata', f'{TG_DIR}/{i}.rlrdata'))
        e['_gnss'] = code_latlon; e['_tg'] = tg_sel
        sel[e['name']] = e
    jobs_gnss = sorted(set(jobs_gnss)); jobs_tg = sorted(set(jobs_tg))
    print(f'К скачиванию: ГНСС {len(jobs_gnss)}, мареографы {len(jobs_tg)}')
    done = 0
    with cf.ThreadPoolExecutor(8) as ex:
        futs = {ex.submit(fetch, u, p): c for c, u, p in jobs_gnss + jobs_tg}
        for fut in cf.as_completed(futs):
            done += 1
            if done % 20 == 0: print(f'  скачано {done}/{len(futs)}')
    ok = sum(1 for fut, _ in futs.items() if fut.result() in ('ok', 'cached'))
    print(f'  доступно файлов: {ok}/{len(futs)} (остальные — нет в открытых фондах)')
    return sel

# ---------------------------------------------------------------- анализ
def step_daily(t, y, ev, sig_min=6.0):
    """Ступень по суточным рядам (ГНСС, мм): пре-модель 4 года + остатки."""
    out = dict(step=np.nan, sigma=np.nan, det=False, flag='', post_trend=np.nan,
               resid2y=np.nan, resid5y=np.nan)
    if len(t) < 30: return out, 'мало данных'
    if t.min() > ev + 0.5: return out, 'ряд начинается после события'
    if t.max() < ev + 0.1: return out, 'ряд кончается до события'
    pre = (t >= ev - 4.0) & (t <= ev - 0.4)
    if pre.sum() < 80:
        # fallback: медианные разности в адаптивных окнах (метод 05)
        w1 = (t >= ev - 0.35) & (t <= ev - 0.02)
        if w1.sum() < 8:
            w1 = (t >= ev - 0.9) & (t <= ev - 0.02)
            if w1.sum() < 4: return out, 'мало данных до события'
        w2 = (t >= ev + 0.02) & (t <= ev + 0.35)
        if w2.sum() < 8:
            w2 = (t >= ev + 0.02) & (t <= ev + 0.55)
            if w2.sum() < 4: return out, 'мало данных после события'
        dv = np.diff(y); s = 1.4826*np.median(np.abs(dv-np.median(dv)))/math.sqrt(2)
        ne = ar1_neff(np.concatenate([y[w1], y[w2]]))/2
        step = float(np.median(y[w2]) - np.median(y[w1]))
        sig = s*math.sqrt(1/w1.sum()+1/w2.sum())/math.sqrt(ne/len(np.concatenate([y[w1],y[w2]])))
        out.update(step=step, sigma=sig, det=bool(abs(step) > max(3*sig, sig_min)),
                   flag='медианные разности (окна)')
    else:
        beta, s = irls_huber(design4(t[pre]), y[pre])
        res = y - design4(t) @ beta
        rpre = res[(t >= ev-0.4) & (t <= ev-0.1)]
        rpos = res[(t >= ev+0.10) & (t <= ev+0.45)]
        if len(rpos) < 5:
            rpos = res[(t >= ev+0.10) & (t <= ev+0.9)]
            if len(rpos) < 4: return out, 'пробел данных у события'
        ne = ar1_neff(res[pre])
        sig = s*math.sqrt(1/max(ar1_neff(rpre), 1)+1/max(ar1_neff(rpos), 1))
        step = float(np.median(rpos) - np.median(rpre))
        post = (t >= ev+0.45) & (t <= min(ev+2.5, t.max()))
        if post.sum() > 40:
            b2, _ = irls_huber(np.column_stack([np.ones(post.sum()), t[post]-ev]),
                               res[post])
            out['post_trend'] = float(b2[1])
        w2y = (t >= ev+1.7) & (t <= ev+2.3); w5y = (t >= ev+4.7) & (t <= ev+5.3)
        if w2y.sum() >= 20: out['resid2y'] = float(np.median(res[w2y]))
        if w5y.sum() >= 20: out['resid5y'] = float(np.median(res[w5y]))
        out.update(step=step, sigma=sig, det=bool(abs(step) > max(3*sig, sig_min)))
        if not ((t >= ev-0.2) & (t <= ev+0.2)).sum():
            out['flag'] = 'пробел у события'
    return out, out['flag'] or 'ок'

def step_monthly(t, y, ev, sig_min=25.0):
    """Ступень по месячным рядам (PSMSL, мм): пре-модель 5 лет + остатки."""
    out = dict(step=np.nan, sigma=np.nan, det=False, flag='', post_trend=np.nan,
               resid2y=np.nan, resid5y=np.nan)
    if len(t) < 30: return out, 'мало данных'
    if t.max() < ev + 0.6: return out, 'ряд обрывается на/до события'
    pre = (t >= ev - 5.0) & (t <= ev - 0.5)
    if pre.sum() < 40: return out, 'мало данных до события'
    beta, s = irls_huber(design4(t[pre]), y[pre])
    res = y - design4(t) @ beta
    rpre = res[(t >= ev-0.5) & (t <= ev-0.15)]
    if len(rpre) < 2:
        rpre = res[(t >= ev-1.2) & (t <= ev-0.15)]
    if len(rpre) < 2:
        return out, 'пробел данных у события'
    rpos = res[(t >= ev+0.15) & (t <= ev+0.85)]
    if len(rpos) < 4:
        return out, 'данные прерваны у события (нет 4 мес после)'
    sig = s*math.sqrt(1/max(neff_pre(res[pre], int(pre.sum())), 1) +
                      1/max(ar1_neff(rpos), 1))
    step = float(np.median(rpos) - np.median(rpre))
    post = (t >= ev+0.9) & (t <= min(ev+4.0, t.max()))
    if post.sum() >= 12:
        b2, _ = irls_huber(np.column_stack([np.ones(post.sum()), t[post]-ev]), res[post])
        out['post_trend'] = float(b2[1])
    w2y = (t >= ev+1.7) & (t <= ev+2.3); w5y = (t >= ev+4.6) & (t <= ev+5.4)
    if w2y.sum() >= 4: out['resid2y'] = float(np.median(res[w2y]))
    if w5y.sum() >= 4: out['resid5y'] = float(np.median(res[w5y]))
    out.update(step=step, sigma=sig,
               det=bool(abs(step) > max(3*sig, sig_min)))
    return out, out['flag'] or 'ок'

def run():
    sel = select_and_download()
    rows = []
    for e in EVENTS:
        epi = (e['lat'], e['lon'])
        ev = e['ev']
        # ГНСС
        for code, ll in e['_gnss'].items():
            p = gnss_path(code)
            if p is None: continue
            try: g = read_tenv3(p)
            except Exception: continue
            if len(g) < 30: continue
            d = hav_km(epi, ll)
            res, flag = step_daily(g.t.values, g.up.values*1000, ev, sig_min=6.0)
            row = dict(event=e['name'], mw=e['mw'], kind='GNSS-U', code=code,
                       dist_km=round(d, 1), **res)
            # горизонталь: тот же подход, суммарно
            he, fe = step_daily(g.t.values, g.e.values*1000, ev, sig_min=15.0)
            hn, fn = step_daily(g.t.values, g.n.values*1000, ev, sig_min=15.0)
            if not np.isnan(he['step']) and not np.isnan(hn['step']):
                row['dH'] = math.hypot(he['step'], hn['step'])
                row['detH'] = bool((he['det'] or hn['det']) and row['dH'] > 15.0)
            row['flag'] = flag
            rows.append(row)
        # мареографы
        for tid, info in e['_tg'].items():
            p = tg_path(tid)
            if p is None: continue
            try: tg = read_rlr(p)
            except Exception: continue
            if len(tg) < 30: continue
            d = hav_km(epi, (info['lat'], info['lon']))
            res, flag = step_monthly(tg.t.values, tg.sl.values, ev, sig_min=25.0)
            row = dict(event=e['name'], mw=e['mw'], kind='TG-RSL', code=str(tid),
                       tg_name=info['name'], dist_km=round(d, 1))
            row.update(res); row['flag'] = flag
            rows.append(row)
    df = pd.DataFrame(rows)
    df.to_csv(f'{BASE}/world_cases_steps.csv', index=False)
    print(f'\nСтрок результата: {len(df)}; значимых: '
          f'{int(pd.Series(df["det"]).fillna(False).sum() + pd.Series(df.get("detH")).fillna(False).sum() if "detH" in df else df["det"].fillna(False).sum())}')
    # сводка по событиям
    summ = {}
    for e in EVENTS:
        sub = df[df.event == e['name']]
        g = sub[sub.kind == 'GNSS-U']
        t = sub[sub.kind == 'TG-RSL']
        gd = g[(g.det == True) | (g.get('detH', pd.Series(False, index=g.index)) == True)] if len(g) else g
        td = t[t.det == True] if len(t) else t
        summ[e['name']] = dict(
            mw=e['mw'], ev=e['ev'],
            n_gnss=int(len(g)), n_gnss_det=int(len(gd)),
            r_gnss=float(gd.dist_km.max()) if len(gd) else np.nan,
            n_tg=int(len(t)), n_tg_det=int(len(td)),
            r_tg=float(td.dist_km.max()) if len(td) else np.nan,
            key_tg=[f"{r.code}:{r.tg_name}({r.dist_km:.0f}км){r.step:+.0f}мм" for r in td.itertuples()][:4],
            key_gnss=[f"{r.code}({r.dist_km:.0f}км)dU={r.step:+.0f}мм" for r in
                      gd.nlargest(3, 'dist_km').itertuples()],
        )
        s = summ[e['name']]
        print(f"{e['name']}: ГНСС {s['n_gnss_det']}/{s['n_gnss']} знач."
              f"{', радиус ' + f'{s[chr(114)+chr(95)+chr(103)+chr(110)+chr(115)+chr(115)]:.0f} км' if s['n_gnss_det'] else ''} | "
              f"мареографы {s['n_tg_det']}/{s['n_tg']}"
              f"{', радиус ' + f'{s[chr(114)+chr(95)+chr(116)+chr(103)]:.0f} км' if s['n_tg_det'] else ''}")
        tgd = t[t.det == True] if len(t) else t
        s['key_tg'] = [f"{r.tg_name}({r.dist_km:.0f}км){r.step:+.0f}±{r.sigma:.0f}мм"
                       + ('' if r.det else '*') for r in tgd.itertuples()][:4]
    json.dump(summ, open(f'{BASE}/world_cases_summary.json', 'w'), ensure_ascii=False, indent=1)
    return df, summ

# ---------------------------------------------------------------- графика
def figures(df, summ):
    CMAP = plt.get_cmap('tab20')
    events = [e['name'] for e in EVENTS]
    colors = {n: CMAP(i % 20) for i, n in enumerate(events)}

    # fig12: ступень vs расстояние
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.2, 6.0))
    fig.suptitle('Часть 4. Как реагируют мареографы и ГНСС на значимые землетрясения мира',
                 fontsize=13.5, fontweight='bold')
    sub = df[df.kind == 'TG-RSL'].dropna(subset=['step'])
    for n in events:
        s = sub[sub.event == n]
        if not len(s): continue
        ax1.scatter(s.dist_km, s.step.abs(), s=42, color=colors[n],
                    edgecolor='k', linewidth=0.5, label=n, zorder=5)
    ax1.set_xscale('log'); ax1.set_yscale('symlog', linthresh=25)
    plain_log_ticks(ax1, 'x'); plain_log_ticks(ax1, 'y', (10, 100, 1000))
    ax1.set_ylim(0, 3200)
    ax1.axhline(0, color='k', lw=0.7)
    ax1.axhline(50, color='grey', ls=':', lw=0.8)
    ax1.text(120, 58, 'порог значимости (примерно)', fontsize=8, color='grey')
    BB = dict(fc='white', alpha=0.82, ec='none', pad=0.8)
    ax1.annotate('Суматра-2004: Ко Тапхао Ной −96, Лумут +82\n(500–572 км), Пулау-Пинанг +56', xy=(525, 82),
                 xytext=(63, 950), fontsize=8, bbox=BB,
                 arrowprops=dict(arrowstyle='->', lw=0.7))
    ax1.annotate('Самоа-2009: Апиа −56±27', xy=(188, 56), xytext=(63, 95),
                 fontsize=8, bbox=BB, arrowprops=dict(arrowstyle='->', lw=0.7))
    ax1.annotate('Чигник-2021: +62…+63 мм (127–314 км):\nрост, но ниже порога значимости',
                 xy=(314, 63), xytext=(150, 1700), fontsize=8, bbox=BB,
                 arrowprops=dict(arrowstyle='->', lw=0.7))
    ax1.annotate('Кермадек-2021 (M8.1): Нукуалофа −51±12\nна 979 км (Тонга)',
                 xy=(979, 51.2), xytext=(105, 400),
                 fontsize=8, bbox=BB, arrowprops=dict(arrowstyle='->', lw=0.7))

    ax1.set_xlabel('Расстояние от эпицентра, км'); ax1.set_ylabel('|ступень RSL|, мм (лог. шкала)')
    ax1.set_title('а) мареографы PSMSL (кружки)', fontsize=11)
    ax1.grid(alpha=0.3, which='both')
    sub2 = df[df.kind == 'GNSS-U'].dropna(subset=['step'])
    for n in events:
        s = sub2[sub2.event == n]
        if not len(s): continue
        u = s.dropna(subset=['step'])
        ax2.scatter(u.dist_km, u.step.abs(), s=36, marker='o', color=colors[n],
                    edgecolor='k', linewidth=0.4, label=n, zorder=5)
        if 'dH' in s:
            h = s.dropna(subset=['dH'])
            ax2.scatter(h.dist_km, h.dH.abs(), s=22, marker='^', color=colors[n],
                        alpha=0.75, linewidth=0, zorder=4)
    ax2.set_xscale('log'); ax2.set_yscale('symlog', linthresh=10)
    plain_log_ticks(ax2, 'x'); plain_log_ticks(ax2, 'y', (10, 100, 1000))
    ax2.set_ylim(-20, 6000)
    ax2.axhline(0, color='k', lw=0.7)
    BB = dict(fc='white', alpha=0.82, ec='none', pad=0.8)
    ax2.annotate('Кайкоура-2016: KAIK\n+728 (высота), 985 (гориз.)', xy=(30, 728),
                 xytext=(3.2, 1500), fontsize=8, bbox=BB,
                 arrowprops=dict(arrowstyle='->', lw=0.7))
    ax2.annotate('Ниас-2005: поднятие\n+1.6…+2.8 м (80–94 км)', xy=(94, 2786),
                 xytext=(7, 4200), fontsize=8, bbox=BB,
                 arrowprops=dict(arrowstyle='->', lw=0.7))
    ax2.annotate('дальнее поле M9.1-2004:\nCOCO −10 (1725 км),\nIISC −6 (2294 км)',
                 xy=(1725, 10), xytext=(60, 2.0), fontsize=8, bbox=BB,
                 arrowprops=dict(arrowstyle='->', lw=0.7))
    ax2.annotate('Симиушир-2006: J119 −12 (687 км)', xy=(687, 12), xytext=(2.2, 0.35),
                 fontsize=8, bbox=BB, arrowprops=dict(arrowstyle='->', lw=0.7))
    ax2.text(4, 22, 'ближнее поле Суматры-2004: станции NGL\nначинают наблюдения уже ПОСЛЕ события\n(LEWK 2005.09, BSIM 2005.08)',
             fontsize=7.5, style='italic', bbox=BB)

    handles, labels = ax1.get_legend_handles_labels()
    fig.legend(handles, labels, loc='lower center', ncol=5, fontsize=8.5,
               frameon=False, bbox_to_anchor=(0.5, -0.005))
    fig.subplots_adjust(left=0.065, right=0.985, top=0.90, bottom=0.24, wspace=0.22)
    fig.savefig(f'{BASE}/fig/fig12_world_cases.png', dpi=150)
    plt.close(fig)
    print('fig12 done')

    # fig13: примеры рядов
    cases = [
        ('Кайкоура 2016', 'GNSS', 'KAIK', 'Кайкоура KAIK, высота'),
        ('Ното 2024', 'GNSS', 'J253', 'Ното J253 (7 км), высота'),
        ('Самоа 2009', 'TG', '539', 'Самоа 2009: Паго-Паго'),
        ('Суматра-Андаман 2004', 'TG', '446', 'Ко Тапхао Ной (Таиланд)'),
        ('Кермадек 2021', 'TG', '1842', 'Нукуалофа B (Тонга, 979 км)'),
        ('Токачи-оки 2003', 'TG', '1296', 'Уракава II'),
    ]
    fig, axes = plt.subplots(2, 3, figsize=(12.2, 6.4))
    fig.suptitle('Часть 4. Примеры откликов: ступень, восстановление, обрывы данных',
                 fontsize=13.5, fontweight='bold')
    evmap = {e['name']: e for e in EVENTS}
    for ax, (evn, kind, code, title) in zip(axes.flat, cases):
        e = evmap[evn]; ev = e['ev']
        if kind == 'GNSS':
            p = gnss_path(code)
            g = read_tenv3(p)
            t, y = g.t.values, g.up.values*1000
            ax.plot(t, y, '-', lw=0.6, color='#2868b0')
            pre = (t >= ev-4) & (t <= ev-0.4)
            if pre.sum() > 80:
                beta, _ = irls_huber(design4(t[pre]), y[pre])
                ax.plot(t, design4(t)@beta, '--', lw=1.0, color='grey')
        else:
            p = tg_path(int(code))
            tg = read_rlr(p)
            t, y = tg.t.values, tg.sl.values
            ax.plot(t, y, '-', lw=0.8, color='#2868b0')
            pre = (t >= ev-5) & (t <= ev-0.5)
            if pre.sum() > 40:
                beta, _ = irls_huber(design4(t[pre]), y[pre])
                ax.plot(t, design4(t)@beta, '--', lw=1.0, color='grey')
        ax.axvline(ev, color='#c1121f', lw=1.2)
        ax.set_title(title, fontsize=9.5)
        ax.set_xlim(ev-5.5, min(ev+5.5, np.nanmax(t)))
        ax.grid(alpha=0.3)
        ax.tick_params(labelsize=8)
    fig.subplots_adjust(left=0.06, right=0.985, top=0.90, bottom=0.07, wspace=0.24, hspace=0.34)
    fig.savefig(f'{BASE}/fig/fig13_examples.png', dpi=150)
    plt.close(fig)
    print('fig13 done')

if __name__ == '__main__':
    df, summ = run()
    figures(df, summ)
    print('DONE')
