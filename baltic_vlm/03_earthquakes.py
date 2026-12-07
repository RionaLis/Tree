#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
03_earthquakes.py — Косейсмические ступени уровня моря и вертикальных движений
земной коры, постсейсмическая релаксация по данным мареографов (PSMSL) и GNSS (NGL).
События: Аляска 1964 M9.2, Мауле 2010 M8.8, Тохоку 2011 M9.1, Камчатка 2025 M8.8;
контрольные случаи: Калининград 2004 M5.4, Озерновский 2026 M6.9 (глубокий).
"""
import os, math, json
from gzio import open_txt
import numpy as np
import pandas as pd
from datetime import datetime, timedelta

os.environ.setdefault('MPLCONFIGDIR', '/tmp/mpl')
BASE = os.path.dirname(os.path.abspath(__file__))

# ---------------------------------------------------------------- utils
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
    return beta

def design(t):
    t = np.asarray(t)
    return np.column_stack([np.ones_like(t), t - 2010.0,
                            np.sin(2*np.pi*t), np.cos(2*np.pi*t),
                            np.sin(4*np.pi*t), np.cos(4*np.pi*t)])

def robust_level_sigma(r):
    """Робастный уровень и его ошибка (учёт красного шума AR(1))."""
    r = r[np.isfinite(r)]
    n = len(r)
    med = np.median(r)
    mad = 1.4826 * np.median(np.abs(r - med))
    if n > 20:
        r1 = float(np.corrcoef(r[:-1], r[1:])[0, 1])
        r1 = min(max(r1, -0.99), 0.99)
        n_eff = max(n * (1 - r1) / (1 + r1), 2)
    else:
        n_eff = max(n, 1)
    return med, mad / math.sqrt(n_eff), mad, n

def robust_trend(t, y):
    t = np.asarray(t); y = np.asarray(y)
    ok = np.isfinite(y); t, y = t[ok], y[ok]
    beta = irls_huber(design(t), y)
    r = y - design(t) @ beta
    return float(beta[1]), r

def read_tenv3(path):
    rows = []; st = None
    with open_txt(path) as fh:
        for line in fh:
            p = line.split()
            if len(p) >= 23 and not p[1].startswith('#'):
                if st is None:
                    if p[0].isupper() and len(p[0]) == 4 and p[0].isalnum() and p[0] != 'SITE':
                        st = p[0]
                    else:
                        continue
                if p[0] == st:
                    try:
                        rows.append((mjd2year(float(p[3])), float(p[8]), float(p[10]), float(p[12])))
                    except ValueError:
                        pass
    return pd.DataFrame(rows, columns=['t','e','n','up']).dropna()

def read_rlr(path):
    rows = []
    with open_txt(path) as fh:
        for line in fh:
            p = [x.strip() for x in line.split(';')]
            if len(p) >= 2:
                try: t, v = float(p[0]), float(p[1])
                except ValueError: continue
                miss = int(p[2]) if len(p) > 2 and p[2].lstrip('-').isdigit() else 0
                if v > -9000 and miss <= 15: rows.append((t, v))
    return pd.DataFrame(rows, columns=['t','sl'])

def hav_km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, [a[0], a[1], b[0], b[1]])
    return 6371*2*math.asin(math.sqrt(math.sin((la2-la1)/2)**2 +
             math.cos(la1)*math.cos(la2)*math.sin((lo2-lo1)/2)**2))

# ---------------------------------------------------------------- config
TG_NAMES = {824:'Петропавловск-Камчатский', 131:'Аюукава', 1345:'Сома',
            635:'Онахама', 1364:'Офунато II', 1149:'Мияко II', 571:'Талькауано',
            499:'Вальпараисо', 445:'Якутат', 426:'Ситка', 266:'Сьюард',
            1067:'Анкоридж', 566:'Кордова', 1719:'Калининград'}
TG_COORDS = {824:(52.983,158.65), 131:(38.297,141.505), 1345:(37.831,140.962),
             635:(36.938,140.892), 1364:(39.02,141.753), 1149:(39.643,141.975),
             571:(-36.683,-73.1), 499:(-33.027,-71.626), 445:(59.548,-139.733),
             426:(57.052,-135.342), 266:(60.12,-149.427), 1067:(61.238,-149.89),
             566:(60.558,-145.752), 1719:(54.700,20.483)}
GNSS_COORDS = {'PETT':(53.0804,158.6402), 'SKUR':(50.6680,156.1142)}

EVENTS = [
 dict(name='Аляска 1964',   M=9.2, t=1964.242, lat=61.02,  lon=-147.65, tg=[445,426,266,1067,566]),
 dict(name='Мауле 2010',    M=8.8, t=2010.159, lat=-36.122,lon=-72.898, tg=[571,499]),
 dict(name='Тохоку 2011',   M=9.1, t=2011.193, lat=38.297, lon=142.373, tg=[131,1345,635,1364,1149]),
 dict(name='Камчатка 2025', M=8.8, t=2025.575, lat=52.36,  lon=160.204, tg=[824],
      gnss=['PETT','SKUR'], gnss_pre=4.8),
]
CONTROLS = [
 dict(name='Калининград 2004', M=5.4, t=2004.723, lat=54.60, lon=20.35, tg=[1719]),
 dict(name='Озерновский 2026', M=6.9, t=2026.790, lat=52.0153, lon=157.133,
      tg=[824], gnss=['SKUR','PETT'], rawdiff=True, rawdiff_half=0.08),
]

def step_analysis(t, y, ev, pre_years=12.0, cos_win=None,
                  pre_anom=(2.5, 0.15), post_win=(0.3, 8.0), cos_len=1.2,
                  resume_max=3.0, min_n=4):
    """
    Косейсмическая ступень по «первому кластеру данных после события».
    Если сразу после события данных нет (разрушение/перерыв), ступень
    оценивается по данным после возобновления ряда, с флагом задержки.
    """
    t = np.asarray(t, dtype=float); y = np.asarray(y, dtype=float)
    ok = np.isfinite(y); t, y = t[ok], y[ok]
    out = dict(step=np.nan, step_sig=np.nan, pre_anom=np.nan, pre_anom_sig=np.nan,
               post_trend=np.nan, resid_last=np.nan, lag_yr=np.nan, gap_yr=np.nan,
               n_pre=0, n_cos=0, flag='')
    if t.max() < ev + 0.03:
        out['flag'] = 'нет данных после события'
        a = (t >= ev - pre_anom[0]) & (t <= ev - pre_anom[1])
        if a.sum() >= 8:
            beta0 = irls_huber(design(t[(t >= ev - pre_years) & (t <= ev - pre_anom[1])]),
                               y[(t >= ev - pre_years) & (t <= ev - pre_anom[1])])
            res0 = y - design(t) @ beta0
            med, sig, _, _ = robust_level_sigma(res0[a])
            out.update(pre_anom=med, pre_anom_sig=sig)
        return out
    if t.min() > ev + 0.05:
        out['flag'] = f'ряд начинается через {t.min()-ev:.1f} г после события'
        return out
    if cos_win is None: cos_win = (0.08, 0.08 + cos_len)
    m_pre = (t >= ev - pre_years) & (t <= ev - pre_anom[1])
    out['n_pre'] = int(m_pre.sum())
    if m_pre.sum() < 30:
        out['flag'] = 'событие в пробеле данных' if out['n_pre'] < 12 else 'мало данных до события'
        return out
    beta = irls_huber(design(t[m_pre]), y[m_pre])
    resid = y - design(t) @ beta
    a = (t >= ev - pre_anom[0]) & (t <= ev - pre_anom[1])
    if a.sum() >= 8:
        med, sig, _, _ = robust_level_sigma(resid[a])
        out.update(pre_anom=med, pre_anom_sig=sig)
    # кластер после события
    post_mask = t >= ev + cos_win[0]
    if post_mask.any():
        t0 = t[post_mask].min()
        out['lag_yr'] = float(t0 - ev)
        if t0 > ev + 0.15:
            last_pre = t[t <= ev].max()
            out['gap_yr'] = float(t0 - last_pre)
        c = (t >= t0) & (t <= t0 + cos_len)
        med, sig, _, n = robust_level_sigma(resid[c])
        if n >= min_n:
            out.update(step=med, step_sig=sig, n_cos=int(n))
        if out['gap_yr'] and out['gap_yr'] > 0.2:
            out['flag'] = f"перерыв наблюдений {out['gap_yr']:.1f} г, ступень по данным после возобновления"
    else:
        out['flag'] = 'нет данных после события'
    p = (t >= ev + post_win[0]) & (t <= min(ev + post_win[1], t.max()))
    if p.sum() >= 24:
        tr, rp = robust_trend(t[p], resid[p])
        out['post_trend'] = tr
        last = (t >= t.max() - 0.35) & (t <= t.max())
        if last.sum() >= 4:
            out['resid_last'] = float(np.median(resid[last]))
    return out

def rawdiff_analysis(t, y, ev, half=0.10):
    """Разность робастных средних до/после события (для коротких интервалов)."""
    t = np.asarray(t, dtype=float); y = np.asarray(y, dtype=float)
    ok = np.isfinite(y); t, y = t[ok], y[ok]
    out = dict(step=np.nan, step_sig=np.nan, pre_anom=np.nan, pre_anom_sig=np.nan,
               post_trend=np.nan, resid_last=np.nan, lag_yr=np.nan, gap_yr=np.nan,
               n_pre=0, n_cos=0, flag='')
    if t.max() < ev + 0.03:
        out['flag'] = 'нет данных после события'; return out
    pre = y[(t >= ev - half) & (t < ev - 0.003)]
    post = y[(t >= ev + 0.003) & (t <= ev + half)]
    if len(pre) < 5 or len(post) < 5:
        out['flag'] = 'недостаточно точек до/после'; return out
    m1, s1, _, _ = robust_level_sigma(pre)
    m2, s2, _, _ = robust_level_sigma(post)
    out.update(step=float(m2 - m1), step_sig=float(math.hypot(s1, s2)),
               n_pre=len(pre), n_cos=len(post),
               flag='метод разности средних (±{:.0f} сут)'.format(half*365.25))
    return out

# ---------------------------------------------------------------- run
rows = []
for ev in EVENTS + CONTROLS:
    epi = (ev['lat'], ev['lon'])
    for tid in ev.get('tg', []):
        tg = read_rlr(f'{BASE}/data/tg/{tid}.rlrdata')
        if not len(tg): continue
        r = step_analysis(tg['t'].values, tg['sl'].values, ev['t'])
        rows.append(dict(event=ev['name'], M=ev['M'], kind='TG', st=TG_NAMES[tid],
                         id=tid, dist_km=round(hav_km(epi, TG_COORDS[tid]), 0),
                         **{k: (round(v, 1) if isinstance(v, float) and not math.isnan(v) else v)
                            for k, v in r.items()}))
    for code in ev.get('gnss', []):
        gp = f'{BASE}/data/gnss/{code}.tenv3'
        if not (os.path.exists(gp) or os.path.exists(gp + '.gz')):
            gp = f'{BASE}/data/gnss/kam/{code}.tenv3'
        g = read_tenv3(gp)
        cwin = ev.get('gnss_cwin', (0.05, 0.45))
        prey = ev.get('gnss_pre', 12.0)
        for comp, lbl in (('up','U'), ('e','E'), ('n','N')):
            if ev.get('rawdiff'):
                r = rawdiff_analysis(g['t'].values, g[comp].values*1000, ev['t'],
                                     half=ev.get('rawdiff_half', 0.10))
            else:
                r = step_analysis(g['t'].values, g[comp].values*1000, ev['t'],
                                  pre_years=prey, cos_win=(cwin[0], cwin[1]),
                                  post_win=(0.2, 3.0) if lbl=='U' else (0.2, 0.01),
                                  min_n=10)
            rows.append(dict(event=ev['name'], M=ev['M'], kind=f'GNSS-{lbl}',
                             st=code, id=code,
                             dist_km=round(hav_km(epi, GNSS_COORDS[code]), 0),
                             **{k: (round(v, 1) if isinstance(v, float) and not math.isnan(v) else v)
                                for k, v in r.items()}))

res = pd.DataFrame(rows)
res.to_csv(f'{BASE}/events_steps.csv', index=False)
pd.set_option('display.width', 200)
print(res[['event','M','kind','st','dist_km','step','step_sig','pre_anom','pre_anom_sig',
           'post_trend','resid_last','lag_yr','gap_yr','n_pre','flag']].to_string(index=False))

json.dump(res.to_dict('records'), open(f'{BASE}/events_steps.json', 'w'))
print('\nSaved: events_steps.csv, events_steps.json')
