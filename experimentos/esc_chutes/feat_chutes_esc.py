"""Features pré-jogo de chutes e escanteios (só jogos anteriores). Grava ~/apostas_db/esc_chutes/feat.pkl"""
from pathlib import Path
import os, sqlite3, numpy as np, pandas as pd
DB = (Path(__file__).resolve().parents[2] / "metodo_cartoes" / "base_cartoes.sqlite").as_uri() + "?mode=ro"
OUT = Path(__file__).with_name("feat.pkl")
c = sqlite3.connect(DB, uri=True)
d = pd.read_sql("""select ID,Liga,Data,Hora,team_casa,team_fora,ok,esc_casa,esc_fora,chutes_casa,chutes_fora,sot_casa,sot_fora,
                   b365_esc_linha L,b365_esc_over_fech o_over,b365_esc_under_fech o_under,b365_1,b365_x,b365_2 from jogos""", c)
d['Data'] = d.Data.astype(str).str[:10]
d = d.sort_values(['Data', 'Hora', 'ID']).reset_index(drop=True)
# jogo sem estatística não entra nas médias
for k in ('esc', 'chutes', 'sot'):
    bad = d[f'{k}_casa'].isna() | d[f'{k}_fora'].isna() | ((d[f'{k}_casa'] + d[f'{k}_fora']) == 0)
    d.loc[bad, [f'{k}_casa', f'{k}_fora']] = np.nan
d['esc_tot'] = d.esc_casa + d.esc_fora

a = pd.DataFrame({'i': d.index, 'Data': d.Data, 'team': d.team_casa, 'casa': 1,
                  'esc_p': d.esc_casa, 'esc_c': d.esc_fora, 'ch_p': d.chutes_casa, 'ch_c': d.chutes_fora, 'sot_p': d.sot_casa, 'sot_c': d.sot_fora})
b = pd.DataFrame({'i': d.index, 'Data': d.Data, 'team': d.team_fora, 'casa': 0,
                  'esc_p': d.esc_fora, 'esc_c': d.esc_casa, 'ch_p': d.chutes_fora, 'ch_c': d.chutes_casa, 'sot_p': d.sot_fora, 'sot_c': d.sot_casa})
T = pd.concat([a, b]).sort_values(['Data', 'i']).reset_index(drop=True)
cols = ['esc_p', 'esc_c', 'ch_p', 'ch_c', 'sot_p', 'sot_c']


def roll(df, keys, n, suf):
    g = df.groupby(keys)
    out = {}
    for col in cols:
        out[f'{col}{suf}'] = g[col].transform(lambda s: s.shift().rolling(n, min_periods=max(3, n // 2)).mean())
    # conversão chute -> escanteio do time (a favor e cedida), razão de somas
    sp = g.esc_p.transform(lambda s: s.shift().rolling(n, min_periods=max(3, n // 2)).sum())
    sc = g.ch_p.transform(lambda s: s.shift().rolling(n, min_periods=max(3, n // 2)).sum())
    out[f'conv_p{suf}'] = sp / sc
    sp = g.esc_c.transform(lambda s: s.shift().rolling(n, min_periods=max(3, n // 2)).sum())
    sc = g.ch_c.transform(lambda s: s.shift().rolling(n, min_periods=max(3, n // 2)).sum())
    out[f'conv_c{suf}'] = sp / sc
    return pd.DataFrame(out)


F = [roll(T, 'team', 5, '_5'), roll(T, 'team', 10, '_10'), roll(T, ['team', 'casa'], 5, '_m5'), roll(T, ['team', 'casa'], 10, '_m10')]
T = pd.concat([T] + F, axis=1)
fc = [c for c in T.columns if c.endswith(('_5', '_10', '_m5', '_m10'))]
H = T[T.casa == 1].set_index('i')[fc].add_prefix('h_')
A = T[T.casa == 0].set_index('i')[fc].add_prefix('a_')
d = d.join(H).join(A)

# médias da liga (últimos 300 jogos anteriores)
for col, v in (('lg_esc', d.esc_tot), ('lg_ch', d.chutes_casa + d.chutes_fora), ('lg_sot', d.sot_casa + d.sot_fora)):
    d[col] = d.assign(_v=v).groupby('Liga')._v.transform(lambda x: x.shift().rolling(300, min_periods=50).mean())
    d[col] = d.groupby('Liga')[col].ffill()
d['lg_conv'] = d.lg_esc / d.lg_ch
d.to_pickle(OUT)
print(d.shape, 'com odd e features', d.dropna(subset=['L', 'h_esc_p_10', 'a_esc_p_10', 'esc_tot']).shape[0])
