from pathlib import Path
import math
src = open(Path(__file__).with_name("backtest_chutes_esc.py")).read().split("# ---------------- regras")[0]
_p = print; print = lambda *a, **k: None; exec(src); print = _p

k = 'chutes_x_conv_liga_10'
pred = P[k]; s = pred - d.L
regra = s <= -1.0
tr = d.treino.values

# (A) modelo "puro": binomial negativa com média = previsão por chutes (calibrada no treino), sem olhar o mercado
y = d.esc_tot.values; mu0 = pred.values
c = (y[tr].mean() / mu0[tr].mean())             # ajuste de escala no treino
mu = mu0 * c
alpha = max((((y[tr] - mu[tr]) ** 2 - mu[tr]).sum()) / (mu[tr] ** 2).sum(), 1e-4)
r = 1 / alpha
def nb_cdf(kk, m):
    pz = r / (r + m); out = np.zeros_like(m); term = pz ** r
    for j in range(0, int(kk) + 1):
        if j == 0: term = pz ** r
        else: term = term * (j - 1 + r) / j * (1 - pz)
        out = out + term
    return out
Lv = d.L.values
pU = np.full(len(d), np.nan); pPush = np.zeros(len(d))
for L in np.unique(Lv):
    m = Lv == L; fl = math.floor(L)
    if np.isclose(L, fl):
        pU[m] = nb_cdf(fl - 1, mu[m]); pPush[m] = nb_cdf(fl, mu[m]) - pU[m]
    else:
        pU[m] = nb_cdf(fl, mu[m])
evA = pU * d.o_under.values + pPush - 1

# (B) modelo calibrado: logística mercado + sinal de chutes, treinada no treino
nopush = d.esc_tot != d.L
mm = d.treino & nopush
X = np.c_[np.ones(len(d)), lm.values, s.values]
b, se = logit_fit(X[mm.values], (d.esc_tot > d.L).astype(float).values[mm.values])
pB = 1 - 1 / (1 + np.exp(-X @ b))
evB = pB * d.o_under.values - 1

print(f'Regra: Under quando previsão por chutes ({k}) <= linha − 1. Escala c={c:.3f}, alpha={alpha:.3f}')
lu = d.lucro_under.values
for nome, ev in (('A) modelo puro (NB dos chutes)', evA), ('B) modelo calibrado (mercado + chutes)', evB)):
    print('\n' + nome)
    for lim in (None, 0.0, 0.05, 0.10, 0.15):
        f = regra.values & (ev >= lim) if lim is not None else regra.values
        for nm, part in (('treino', tr), ('teste', ~tr)):
            g = f & part
            n, roi, lo, hi = resumo(lu[g])
            od = d.o_under.values[g].mean() if g.sum() else np.nan
            evm = 100 * ev[g].mean() if g.sum() else np.nan
            print(f'  EV>={"--" if lim is None else f"{lim:.2f}"} {nm:6s} n={n:5d} ROI={roi:+6.1f}% IC95=[{lo:+6.1f}%, {hi:+6.1f}%]  odd média={od:.2f}  EV prometido={evm:+.1f}%')
# calibração do modelo A no grupo EV>=10%
g = regra.values & (evA >= 0.10)
print('\nModelo A, EV>=10%: P(under) prevista média', round(pU[g].mean(), 3), '| real', round((d.esc_tot.values[g] < Lv[g]).mean(), 3), '| mercado (sem margem)', round(1 - d.fair_over.values[g].mean(), 3))
