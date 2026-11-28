"""Backtest Over/Under escanteios contra fechamento Bet365. Treino < 2025, teste >= 2025."""
from pathlib import Path
import os, numpy as np, pandas as pd
d = pd.read_pickle(Path(__file__).with_name("feat.pkl"))
CORTE = '2025-01-01'
d = d[d.L.notna() & d.o_over.notna() & d.o_under.notna() & d.esc_tot.notna()].copy()
d['fair_over'] = (1 / d.o_over) / (1 / d.o_over + 1 / d.o_under)
tot, L = d.esc_tot, d.L
d['lucro_over'] = np.where(tot > L, d.o_over - 1, np.where(tot == L, 0, -1.0))
d['lucro_under'] = np.where(tot < L, d.o_under - 1, np.where(tot == L, 0, -1.0))
d['treino'] = d.Data < CORTE

# ---------------- previsões do total de escanteios
P = {}
for s in ('_5', '_10', '_m5', '_m10'):
    h = (d[f'h_esc_p{s}'] + d[f'a_esc_c{s}']) / 2; a = (d[f'a_esc_p{s}'] + d[f'h_esc_c{s}']) / 2
    P[f'esc{s}'] = h + a
    sh = (d[f'h_ch_p{s}'] + d[f'a_ch_c{s}']) / 2; sa = (d[f'a_ch_p{s}'] + d[f'h_ch_c{s}']) / 2
    P[f'chutes_x_conv_liga{s}'] = (sh + sa) * d.lg_conv
    ch = (d[f'h_conv_p{s}'] + d[f'a_conv_c{s}']) / 2; ca = (d[f'a_conv_p{s}'] + d[f'h_conv_c{s}']) / 2
    P[f'chutes_x_conv_times{s}'] = sh * ch + sa * ca
    ssh = (d[f'h_sot_p{s}'] + d[f'a_sot_c{s}']) / 2; ssa = (d[f'a_sot_p{s}'] + d[f'h_sot_c{s}']) / 2
    P[f'sot_x_conv_liga{s}'] = (ssh + ssa) * d.lg_esc / d.lg_sot
    P[f'mix_esc_chutes{s}'] = (P[f'esc{s}'] + P[f'chutes_x_conv_liga{s}']) / 2
P = pd.DataFrame(P)
ok = P.notna().all(axis=1) & d.lg_conv.notna()
d, P = d[ok], P[ok]
print('jogos com odd + todas as features:', len(d), '| treino', d.treino.sum(), '| teste', (~d.treino).sum())
print('período treino', d[d.treino].Data.min(), d[d.treino].Data.max(), '| teste', d[~d.treino].Data.min(), d[~d.treino].Data.max())


def resumo(lucro):
    lucro = np.asarray(lucro, float); n = len(lucro)
    if n < 2: return n, np.nan, np.nan, np.nan
    m = lucro.mean(); se = lucro.std(ddof=1) / np.sqrt(n)
    return n, 100 * m, 100 * (m - 1.96 * se), 100 * (m + 1.96 * se)


def fmt(r): return f"n={r[0]:5d}  ROI={r[1]:+6.1f}%  IC95=[{r[2]:+6.1f}%, {r[3]:+6.1f}%]"


print('\n== Apostar cego (fechamento Bet365)')
for nome, m in (('treino', d.treino), ('teste', ~d.treino), ('tudo', d.treino | ~d.treino)):
    print(f'  {nome:6s} Over : {fmt(resumo(d.lucro_over[m]))}')
    print(f'  {nome:6s} Under: {fmt(resumo(d.lucro_under[m]))}')

# ---------------- poder preditivo: o sinal (prev − linha) explica o resultado além da linha?
print('\n== Correlação de (prev − linha) com (total − linha), treino | teste')
y = d.esc_tot - d.L
for k in P:
    s = P[k] - d.L
    print(f'  {k:28s} {np.corrcoef(s[d.treino], y[d.treino])[0,1]:+.3f} | {np.corrcoef(s[~d.treino], y[~d.treino])[0,1]:+.3f}   viés médio(prev−linha)={s.mean():+.2f}')
print(f'  {"(mercado) fair_over":28s} {np.corrcoef(d.fair_over[d.treino], (y > 0)[d.treino])[0,1]:+.3f} | {np.corrcoef(d.fair_over[~d.treino], (y > 0)[~d.treino])[0,1]:+.3f}  (corr com over)')


# ---------------- logística: P(over) ~ logit(mercado) + sinal centrado
def logit_fit(X, y, it=50):
    b = np.zeros(X.shape[1])
    for _ in range(it):
        p = 1 / (1 + np.exp(-X @ b)); W = p * (1 - p)
        H = X.T @ (X * W[:, None]) + 1e-6 * np.eye(X.shape[1])
        nb = b + np.linalg.solve(H, X.T @ (y - p))
        if np.max(abs(nb - b)) < 1e-8: b = nb; break
        b = nb
    p = 1 / (1 + np.exp(-X @ b)); W = p * (1 - p)
    se = np.sqrt(np.diag(np.linalg.inv(X.T @ (X * W[:, None]))))
    return b, se


nopush = d.esc_tot != d.L
lm = np.log(d.fair_over / (1 - d.fair_over))
print('\n== Logística no treino (sem push): over ~ logit(mercado) + (prev − linha)')
coef = {}
for k in P:
    s = (P[k] - d.L)
    m = d.treino & nopush
    X = np.c_[np.ones(m.sum()), lm[m], s[m]]
    b, se = logit_fit(X, (d.esc_tot[m] > d.L[m]).astype(float).values)
    coef[k] = b
    print(f'  {k:28s} b_mercado={b[1]:+.2f}  b_sinal={b[2]:+.3f} (z={b[2]/se[2]:+.1f})')


# ---------------- regras: sinal >= t → Over ; sinal <= −t → Under. Escolha no treino, avaliação no teste
def regra(s, t, m):
    ov = m & (s >= t); un = m & (s <= -t)
    return np.r_[d.lucro_over[ov].values, d.lucro_under[un].values], ov.sum(), un.sum()


linhas = []
for k in P:
    s = P[k] - d.L
    for t in (0.5, 1.0, 1.5, 2.0, 2.5):
        for lado in ('ambos', 'over', 'under'):
            for nome, m in (('treino', d.treino), ('teste', ~d.treino)):
                ov = m & (s >= t); un = m & (s <= -t)
                l = np.r_[d.lucro_over[ov].values if lado != 'under' else [], d.lucro_under[un].values if lado != 'over' else []]
                n, roi, lo, hi = resumo(l)
                linhas.append(dict(prev=k, t=t, lado=lado, amostra=nome, n=n, roi=roi, lo=lo, hi=hi))
R = pd.DataFrame(linhas)
W = R.pivot_table(index=['prev', 't', 'lado'], columns='amostra', values=['n', 'roi', 'lo', 'hi'])
W.columns = [f'{a}_{b}' for a, b in W.columns]
W = W.reset_index()
W.to_csv(Path(__file__).with_name("regras.csv"), index=False)
print(f'\n== Regras testadas: {len(W)} combinações. Top 10 no TREINO (n_treino>=300) e como foram no TESTE')
top = W[W.n_treino >= 300].sort_values('roi_treino', ascending=False).head(10)
print(top[['prev', 't', 'lado', 'n_treino', 'roi_treino', 'n_teste', 'roi_teste', 'lo_teste', 'hi_teste']].round(1).to_string(index=False))
print('\nDistribuição do ROI no teste entre todas as regras com n_teste>=100:')
print(W[W.n_teste >= 100].roi_teste.describe().round(1).to_string())
print('Correlação ROI treino x ROI teste entre regras:', round(W[(W.n_teste >= 100) & (W.n_treino >= 300)][['roi_treino', 'roi_teste']].corr().iloc[0, 1], 2))

# ---------------- modelo de valor: logística treinada em < 2025, aposta no teste se EV > limite
print('\n== Modelo de valor (logística mercado + sinais de esc e chutes, treinada só no treino)')
ks = ['esc_10', 'esc_m10', 'chutes_x_conv_liga_10', 'chutes_x_conv_times_10', 'sot_x_conv_liga_10']
S = np.c_[[(P[k] - d.L).values for k in ks]].T
X = np.c_[np.ones(len(d)), lm.values, S]
m = (d.treino & nopush).values
b, se = logit_fit(X[m], (d.esc_tot > d.L).astype(float).values[m])
print('  coef:', dict(zip(['const', 'mercado'] + ks, np.round(b, 3))), ' z:', np.round(b / se, 1))
p = 1 / (1 + np.exp(-X @ b))
# push: probabilidade aproximada pela frequência no treino por linha inteira (só afeta linhas inteiras, raras)
ev_over = p * d.o_over.values - 1; ev_under = (1 - p) * d.o_under.values - 1
for lim in (0.0, 0.02, 0.04, 0.06, 0.08):
    for nome, mm in (('treino', d.treino.values), ('teste', ~d.treino.values)):
        ov = mm & (ev_over > lim) & (ev_over >= ev_under); un = mm & (ev_under > lim) & (ev_under > ev_over)
        l = np.r_[d.lucro_over.values[ov], d.lucro_under.values[un]]
        print(f'  EV>{lim:.2f} {nome:6s} over={ov.sum():5d} under={un.sum():5d}  {fmt(resumo(l))}')

# por ano no teste e treino, para a regra mais simples (esc_10 e chutes_x_conv_liga_10, t=1.5, ambos)
print('\n== Por ano (t=1.5, ambos os lados)')
d['ano'] = d.Data.str[:4]
for k in ('esc_10', 'chutes_x_conv_liga_10', 'mix_esc_chutes_10'):
    s = P[k] - d.L
    for ano, g in d.groupby('ano'):
        mm = d.ano == ano
        l, no, nu = regra(s, 1.5, mm)
        print(f'  {k:24s} {ano} over={no:4d} under={nu:4d} {fmt(resumo(l))}')
