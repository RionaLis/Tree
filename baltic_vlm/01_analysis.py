#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
01_analysis.py — Вертикальные движения земной коры (GNSS, NGL/IGS20) и
относительный уровень моря (PSMSL RLR) у портов Балтики и Скандинавии.
Робастные оценки трендов (IRLS Huber) с сезонными гармониками и
автоматическим определением скачков ряда.
"""
import os, glob, json, math, gzip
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
    r = y - X @ beta
    s = 1.4826 * np.median(np.abs(r - np.median(r)))
    return beta, s, w

def design(t, steps=None):
    cols = [np.ones_like(t), t - 2010.0,
            np.sin(2*np.pi*t), np.cos(2*np.pi*t),
            np.sin(4*np.pi*t), np.cos(4*np.pi*t)]
    if steps:
        for st in steps:
            cols.append((t >= st).astype(float))
    return np.column_stack(cols)

def robust_trend(t, y, step_thresh=None):
    """Robust trend (mm/yr), сезонные гармоники, авто-определение ступеней."""
    t = np.asarray(t); y = np.asarray(y)
    ok = np.isfinite(y); t, y = t[ok], y[ok]
    steps = []
    for it in range(8):
        X = design(t, steps)
        beta, s, w = irls_huber(X, y)
        if step_thresh is None: break
        df = pd.DataFrame({'yr': np.floor(t).astype(int), 'res': y - X @ beta})
        m = df.groupby('yr')['res'].median()
        yrs = m.index.values; vals = m.values
        jumps = [(abs(vals[i] - vals[i-1]), float(yrs[i])) for i in range(1, len(yrs))
                 if float(yrs[i]) not in steps]
        if not jumps: break
        jmax, jyear = max(jumps)
        if jmax <= step_thresh or len(steps) >= 6: break
        steps.append(jyear)
    X = design(t, steps); r = y - X @ beta
    XtWX = X.T @ (X * w[:, None])
    M = X.T @ (X * (w * w * r * r)[:, None])
    try:
        iX = np.linalg.inv(XtWX)
        cov = iX @ M @ iX
    except Exception:
        cov = np.linalg.inv(XtWX) * s**2
    sig_b = float(np.sqrt(max(cov[1, 1], 0)))
    # поправка на коррелированный (красный) шум: эффективное число наблюдений
    if len(r) > 100:
        r1 = float(np.corrcoef(r[:-1], r[1:])[0, 1])
        r1 = min(max(r1, -0.99), 0.99)
        n_eff = len(r) * (1 - r1) / (1 + r1)
        sig_b *= float(np.sqrt(len(r) / max(n_eff, 1)))
    return dict(trend=float(beta[1]), sigma=sig_b, n=len(t), rms=float(np.std(r)),
                steps=steps)

def read_tenv3(path):
    rows = []
    st = None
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
                        rows.append((mjd2year(float(p[3])), float(p[12]), float(p[16]),
                                     float(p[8]), float(p[10])))
                    except ValueError:
                        pass
    return pd.DataFrame(rows, columns=['t','up','sig_u','e','n']).dropna()

def read_rlr(path):
    """PSMSL RLR monthly: год; MSL мм; пропущенные дни (99=интерпол.); flag."""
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
    return pd.DataFrame(rows, columns=['t','sl'])

def hav_km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, [a[0], a[1], b[0], b[1]])
    return 6371*2*math.asin(math.sqrt(math.sin((la2-la1)/2)**2 +
             math.cos(la1)*math.cos(la2)*math.sin((lo2-lo1)/2)**2))

# ---------------------------------------------------------------- config
GNSS_COORDS = {
 'ONSA':(57.3953,11.9253),'VIS0':(57.6541,18.3685),'LOV0':(59.3378,17.8308),
 'MAR6':(60.5952,17.2638),'VAAS':(62.9614,21.7707),'TUOR':(60.4162,22.4438),
 'METS':(60.2174,24.3946),'RIGA':(56.9486,24.0649),'REDZ':(54.4721,17.1181),
 'BUDP':(55.7392,12.4975),'TRO1':(69.6627,18.9397),'VAR1':(70.3750,31.1040),
 'PULK':(59.7723,30.3279),'TORA':(58.2651,26.4656),'KIRU':(67.8574,20.9669),
 'SODA':(67.4209,26.3946),'LYR1':(78.2292,15.3953),'NYAL':(78.9296,11.8651)}

PAIRS = [
    # (GNSS, TG id, имя порта, страна, координаты TG)
    ('ONSA', 2331, 'Онсала (Гётеборг)', 'SWE', (57.392, 11.919)),
    ('VIS0', 2105, 'Висбю',            'SWE', (57.639, 18.284)),
    ('LOV0',  78,  'Стокгольм',        'SWE', (59.324, 18.082)),
    ('MAR6', 2103, 'Форсмарк',         'SWE', (60.409, 18.211)),
    ('VAAS',  57,  'Вааса',            'FIN', (63.082, 21.571)),
    ('TUOR', 239,  'Турку',            'FIN', (60.428, 22.101)),
    ('METS',  14,  'Хельсинки',        'FIN', (60.154, 24.956)),
    ('BUDP',  82,  'Копенгаген',       'DNK', (55.705, 12.600)),
    ('TRO1', 680,  'Тромсё',           'NOR', (69.646, 18.955)),
    ('VAR1', 524,  'Вардё',            'NOR', (70.375, 31.104)),
]
GNSS_ONLY = ['RIGA', 'REDZ', 'PULK', 'KIRU', 'SODA', 'NYAL']
TG_ONLY = [   # мареографы без близкой GNSS: (id, имя, страна, координаты)
    (229, 'Кеми',        'FIN', (65.673, 24.515)),
    (79,  'Оулу',        'FIN', (65.040, 25.418)),
    (88,  'Ратан',       'SWE', (63.986, 20.895)),
    (1211,'Спикарна',    'SWE', (62.363, 17.531)),
    (330, 'Клагсхамн',   'SWE', (55.522, 12.894)),
    (1719,'Калининград', 'RUS', (54.700, 20.483)),
    (687, 'Мурманск II', 'RUS', (68.967, 33.050)),
    (37,  'Даугавгрива', 'LVA', (57.050, 24.033)),
    (644, 'Устка',       'POL', (54.583, 16.867)),
    (64,  'Гданьск',     'POL', (54.400, 18.683)),
    (237, 'Приморск',    'RUS', (60.350, 28.617)),
    (321, 'Таллин',      'EST', (59.450, 24.800)),
]

GNSS_FILES = {}   # code -> путь к файлу
def gnss_path(code):
    if code in GNSS_FILES: return GNSS_FILES[code]
    for p in (f'{BASE}/data/gnss/{code}.tenv3', f'{BASE}/data/gnss/{code}.tenv3.gz',
              f'/tmp/chk_{code}.tenv3', f'/tmp/chk2_{code}.tenv3'):
        if os.path.exists(p):
            GNSS_FILES[code] = p
            return p
    return None

# ---------------------------------------------------------------- run
rows_out, store = [], {}

for code, tg_id, name, cc, tg_loc in PAIRS:
    g = read_tenv3(gnss_path(code))
    tg = read_rlr(f'{BASE}/data/tg/{tg_id}.rlrdata')
    g_start, g_end = g['t'].min(), g['t'].max()
    dist = hav_km(GNSS_COORDS[code], tg_loc)
    tg_full = robust_trend(tg['t'], tg['sl'])
    tg93    = robust_trend(tg[tg.t >= 1993]['t'], tg[tg.t >= 1993]['sl'])
    ov      = tg[tg.t >= g_start]
    tg_ov   = robust_trend(ov['t'], ov['sl']) if len(ov) > 36 else None
    vlm     = robust_trend(g['t'], g['up'], step_thresh=5.0)   # up в метрах!
    vlm_mm, vlm_sig_mm = vlm['trend']*1000.0, vlm['sigma']*1000.0
    row = dict(gnss=code, tg_id=tg_id, name=name, country=cc, dist_km=round(dist,1),
               tg_n=len(tg), tg_start=tg['t'].min(), tg_end=tg['t'].max(),
               tg_trend_full=tg_full['trend'], tg_sigma_full=tg_full['sigma'],
               tg_trend_1993=tg93['trend'], tg_sigma_1993=tg93['sigma'],
               gn_start=g_start, gn_end=g_end, gn_days=vlm['n'],
               vlm=vlm_mm, vlm_sigma=vlm_sig_mm, vlm_rms=vlm['rms']*1000,
               gn_steps=';'.join(f'{s:.0f}' for s in vlm['steps']),
               tg_steps=';'.join(f'{s:.0f}' for s in tg_full['steps']))
    if tg_ov is not None:
        row.update(tg_trend_ov=tg_ov['trend'], tg_sigma_ov=tg_ov['sigma'],
                   abs_sl=tg_ov['trend'] + vlm_mm,
                   abs_sl_sigma=math.hypot(tg_ov['sigma'], vlm_sig_mm))
    else:
        row.update(tg_trend_ov=np.nan, tg_sigma_ov=np.nan,
                   abs_sl=np.nan, abs_sl_sigma=np.nan)
    rows_out.append(row)
    store[code] = dict(tg=tg, gn=g, name=name, cc=cc, tg_loc=tg_loc,
                       vlm_t=vlm['trend'], tg_trend_full=tg_full['trend'])

# GNSS-only: тренд вертикали для карты
for code in GNSS_ONLY:
    g = read_tenv3(gnss_path(code))
    if len(g) < 100: continue
    vlm = robust_trend(g['t'], g['up'], step_thresh=5.0)
    store[code] = dict(gn=g, name=code, cc='—', tg=None,
                       vlm_t=vlm['trend']*1000.0, tg_trend_full=None,
                       gn_start=g['t'].min(), gn_end=g['t'].max())
    rows_out.append(dict(gnss=code, tg_id=np.nan, name=code, country='(GNSS)',
                         dist_km=np.nan, tg_n=np.nan, tg_start=np.nan, tg_end=np.nan,
                         tg_trend_full=np.nan, tg_sigma_full=np.nan,
                         tg_trend_1993=np.nan, tg_sigma_1993=np.nan,
                         gn_start=g['t'].min(), gn_end=g['t'].max(), gn_days=vlm['n'],
                         vlm=vlm['trend']*1000.0, vlm_sigma=vlm['sigma']*1000.0,
                         vlm_rms=vlm['rms']*1000,
                         gn_steps=';'.join(f'{s:.0f}' for s in vlm['steps']),
                         tg_steps='', tg_trend_ov=np.nan, tg_sigma_ov=np.nan,
                         abs_sl=np.nan, abs_sl_sigma=np.nan))

# TG-only: тренд уровня моря
for tg_id, name, cc, tg_loc in TG_ONLY:
    tg = read_rlr(f'{BASE}/data/tg/{tg_id}.rlrdata')
    if len(tg) < 60: continue
    tr = robust_trend(tg['t'], tg['sl'])
    sub93 = tg[tg.t >= 1993]
    if len(sub93) >= 60:
        tr93 = robust_trend(sub93['t'], sub93['sl'])
        t93, s93 = tr93['trend'], tr93['sigma']
    else:
        t93, s93 = np.nan, np.nan
    rows_out.append(dict(gnss='—', tg_id=tg_id, name=name, country=cc+' (TG)',
                         dist_km=np.nan, tg_n=len(tg), tg_start=tg['t'].min(),
                         tg_end=tg['t'].max(),
                         tg_trend_full=tr['trend'], tg_sigma_full=tr['sigma'],
                         tg_trend_1993=t93, tg_sigma_1993=s93,
                         gn_start=np.nan, gn_end=np.nan, gn_days=np.nan,
                         vlm=np.nan, vlm_sigma=np.nan, vlm_rms=np.nan,
                         gn_steps='', tg_steps=';'.join(f'{s:.0f}' for s in tr['steps']),
                         tg_trend_ov=np.nan, tg_sigma_ov=np.nan, abs_sl=np.nan,
                         abs_sl_sigma=np.nan))
    store[f'TG{tg_id}'] = dict(tg=tg, gn=None, name=name, cc=cc, tg_loc=tg_loc,
                               vlm_t=None, tg_trend_full=tr['trend'])

# Автодобавление: любые другие файлы tenv3 в data/gnss/ (не из списка пар и контекста).
# Тренды считаются автоматически, попадают в results_pairs.csv с pair='extra'
# (в пары «мареограф–ГНСС» они не включаются — для этого нужен мареограф рядом).
_known = set(GNSS_COORDS) | {'PETT', 'SKUR'}
n_extra = 0
for path in sorted(glob.glob(f'{BASE}/data/gnss/*.tenv3') +
                   glob.glob(f'{BASE}/data/gnss/*.tenv3.gz')):
    code = os.path.basename(path).replace('.tenv3.gz', '').replace('.tenv3', '')
    if code in _known: continue
    try:
        g = read_tenv3(path)
    except Exception as e:
        print(f'  пропущен {code}: ошибка чтения ({e})'); continue
    if len(g) < 100: continue
    vlm = robust_trend(g['t'], g['up'], step_thresh=5.0)
    rows_out.append(dict(gnss=code, tg_id=np.nan, name=code + ' (авто)', country='(авто)',
                         dist_km=np.nan, tg_n=np.nan, tg_start=np.nan, tg_end=np.nan,
                         tg_trend_full=np.nan, tg_sigma_full=np.nan,
                         tg_trend_1993=np.nan, tg_sigma_1993=np.nan,
                         gn_start=g['t'].min(), gn_end=g['t'].max(), gn_days=vlm['n'],
                         vlm=vlm['trend']*1000.0, vlm_sigma=vlm['sigma']*1000.0,
                         vlm_rms=vlm['rms']*1000,
                         gn_steps=';'.join(f'{s:.0f}' for s in vlm['steps']),
                         tg_steps='', tg_trend_ov=np.nan, tg_sigma_ov=np.nan,
                         abs_sl=np.nan, abs_sl_sigma=np.nan))
    n_extra += 1
    print(f'  доп. станция {code}: движение по высоте {vlm["trend"]*1000:+.2f} ± '
          f'{vlm["sigma"]*1000:.2f} мм/год ({len(g)} сут)')
if n_extra:
    print(f'Автоматически добавлено дополнительных станций: {n_extra} (pair="extra")')

res = pd.DataFrame(rows_out)
res['pair'] = ['main' if (r['country'] not in ('(GNSS)',) and not r['country'].endswith('(TG)')
                  and r['gnss'] in [p[0] for p in PAIRS]) else 'ctx'
               for _, r in res.iterrows()]
res.loc[res['country'] == '(авто)', 'pair'] = 'extra'
res.to_csv(f'{BASE}/results_pairs.csv', index=False)

main_set = res[res['pair'] == 'main'].dropna(subset=['tg_trend_ov'])
r_corr = np.corrcoef(main_set['vlm'], main_set['tg_trend_ov'])[0, 1]
k_slope, b0 = np.polyfit(main_set['vlm'], main_set['tg_trend_ov'], 1)

print(res[['name','country','gnss','dist_km','tg_start','tg_end','gn_start','gn_end',
           'gn_days','tg_trend_full','tg_trend_ov','vlm','vlm_sigma','gn_steps','abs_sl']]
      .round(2).to_string(index=False))
print(f"\nКорреляция VLM vs RSL (пары, n={len(main_set)}): r={r_corr:.3f}, наклон={k_slope:.2f}")
print(f"Средний 'абсолютный' подъём уровня (пары): {main_set['abs_sl'].mean():.2f} ± {main_set['abs_sl'].std():.2f} мм/гр")

# сериализация рядов для графиков
ser = {}
for k, v in store.items():
    ser[k] = dict(
        tg=v['tg'].to_dict('list') if v.get('tg') is not None else None,
        gn=v['gn'].to_dict('list') if v.get('gn') is not None else None,
        name=v['name'], cc=v['cc'],
        tg_loc=list(v.get('tg_loc')) if v.get('tg_loc') else None,
        vlm_t=v.get('vlm_t'), tg_trend_full=v.get('tg_trend_full'),
        gn_start=v.get('gn_start'), gn_end=v.get('gn_end'))
with gzip.open(f'{BASE}/series_store.json.gz', 'wt') as fh:
    json.dump(ser, fh)
json.dump(dict(r_corr=float(r_corr), slope=float(k_slope), b0=float(b0),
               abs_mean=float(main_set['abs_sl'].mean()),
               abs_std=float(main_set['abs_sl'].std()),
               n_pairs=int(len(main_set))), open(f'{BASE}/stats.json', 'w'))
print("\nSaved: results_pairs.csv, series_store.json, stats.json")
