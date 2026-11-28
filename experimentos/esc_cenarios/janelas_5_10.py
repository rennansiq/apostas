"""Escanteios contra o fechamento Bet365 usando só as médias dos últimos 5 e 10 jogos de cada time.

Mesmas amostras de cenarios_escanteios.py: treino 2021-24, teste 2025-26, reserva 106 ligas novas (ago-out/2026).
Previsão de escanteios do jogo em cada janela:
  esc = (a favor da casa + contra do visitante + a favor do visitante + contra da casa) / 2
  chu = chutes esperados de cada lado x conversão em escanteio de cada lado
Só lê as fontes; grava nesta pasta.
"""
import os, sqlite3, sys
import numpy as np, pandas as pd
from scipy.stats import nbinom
from sklearn.ensemble import HistGradientBoostingRegressor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cenarios_escanteios import ler_fs, medias, derivar, res, irls, logit, sig, apostar, fmt, BASE, AQUI

sys.stdout.reconfigure(encoding="utf8")
pd.set_option("display.width", 220, "display.max_rows", 400, "display.max_colwidth", 60)


def amostras(fs, M):
    c = sqlite3.connect(f"file:{os.path.join(BASE,'metodo_cartoes','base_cartoes.sqlite')}?mode=ro&immutable=1", uri=True)
    o = pd.read_sql("select ID,Liga liga_b,b365_esc_linha linha,b365_esc_over_fech over,b365_esc_under_fech under from jogos where fonte='footystats' and b365_esc_over_fech is not null", c)
    o["ID"] = o.ID.astype(str); o = o[(o.linha % 1 == .5) & (o.over > 1.01) & (o.under > 1.01)]; o["marg"] = 1 / o.over + 1 / o.under - 1; o = o[o.marg.between(0, .25)]
    ligas = set(o.liga_b)
    A = o.merge(fs[["ID", "Liga", "dia", "ec", "ef"]], on="ID").merge(M, on="ID"); A["fonte"] = "stats"
    F = pd.read_csv(os.path.join(BASE, "ligacao_oddspapi", "fechamentos.csv.gz"), low_memory=False)
    F["stat_id"] = F.stat_id.astype(str); F = F[F.invertido == 0]
    E = F[(F.mercado == "esc") & (F.b365_principal == 1) & (F.b365_travada == 0) & (F.b365_min_antes <= 60) & (F.linha % 1 == .5)]
    W = E[E.sel == "Over"][["stat_id", "linha", "b365_fech"]].merge(E[E.sel == "Under"][["stat_id", "linha", "b365_fech"]], on=["stat_id", "linha"], suffixes=("_o", "_u")).rename(columns={"stat_id": "ID", "b365_fech_o": "over", "b365_fech_u": "under"})
    R = W.merge(fs[["ID", "Liga", "dia", "ec", "ef"]], on="ID").merge(M, on="ID"); R = R[R.dia >= "2026-08-01"]; R["fonte"] = "reserva"
    T = derivar(pd.concat([A, R], ignore_index=True))
    T = T[(T.ec + T.ef).notna()].copy()
    T["total"] = T.ec + T.ef; T["y"] = (T.total > T.linha).astype(float); T["pm"] = (1 / T.over) / (1 / T.over + 1 / T.under)
    for s in ("5", "10"):
        T[f"esc_{s}"] = T[f"prev_esc_{s}"] - T.linha
        T[f"pchu_{s}"] = T[f"prev_chu_{s}"] - T.linha
        T[f"sofa_{s}"] = T[f"H_eF_{s}"] + T[f"A_eF_{s}"] - T.linha       # só escanteios a favor dos dois
        T[f"chus_{s}"] = T[f"chu_{s}"]
    st = T[T.fonte == "stats"]
    return T, st[st.dia < "2025-01-01"], st[st.dia >= "2025-01-01"], T[(T.fonte == "reserva") & ~T.Liga.isin(ligas)]


def regras(tr):
    d = []
    for m, nome in (("esc", "esc"), ("pchu", "chutes x conv"), ("sofa", "esc a favor")):
        for s in ("5", "10"):
            c = f"{m}_{s}"
            for a, b in ((-99, -2), (-2, -1), (-1, -.5), (-.5, 0), (0, .5), (.5, 1), (1, 2), (2, 99)):
                d.append((f"{nome} {s}j menos linha em ({a},{b}]", lambda g, c=c, a=a, b=b: (g[c] > a) & (g[c] <= b)))
        for t in (.5, 1, 1.5, 2):
            d.append((f"{nome}: 5j e 10j acima da linha em {t}+", lambda g, m=m, t=t: (g[f"{m}_5"] >= t) & (g[f"{m}_10"] >= t)))
            d.append((f"{nome}: 5j e 10j abaixo da linha em {t}+", lambda g, m=m, t=t: (g[f"{m}_5"] <= -t) & (g[f"{m}_10"] <= -t)))
    for t in (.5, 1, 1.5, 2):
        d.append((f"esc e chutes, 5j e 10j, todos acima em {t}+", lambda g, t=t: (g.esc_5 >= t) & (g.esc_10 >= t) & (g.pchu_5 >= t) & (g.pchu_10 >= t)))
        d.append((f"esc e chutes, 5j e 10j, todos abaixo em {t}+", lambda g, t=t: (g.esc_5 <= -t) & (g.esc_10 <= -t) & (g.pchu_5 <= -t) & (g.pchu_10 <= -t)))
    # forma recente contra a média de 10
    dif = tr.prev_esc_5 - tr.prev_esc_10
    q = dif.quantile([1 / 5, 4 / 5]).values
    for nome, f in (("5j bem abaixo de 10j", lambda g: (g.prev_esc_5 - g.prev_esc_10) <= q[0]), ("5j bem acima de 10j", lambda g: (g.prev_esc_5 - g.prev_esc_10) >= q[1])):
        d.append((f"esc {nome}", f))
        d.append((f"esc {nome}, previsão 10j abaixo da linha", lambda g, f=f: f(g) & (g.esc_10 < 0)))
        d.append((f"esc {nome}, previsão 10j acima da linha", lambda g, f=f: f(g) & (g.esc_10 > 0)))
    # chutes altos e baixos nas duas janelas
    a10, a5 = tr.chu_10.quantile([.25, .75]).values, tr.chu_5.quantile([.25, .75]).values
    d.append(("chutes altos em 5j e 10j", lambda g: (g.chu_10 >= a10[1]) & (g.chu_5 >= a5[1])))
    d.append(("chutes baixos em 5j e 10j", lambda g: (g.chu_10 <= a10[0]) & (g.chu_5 <= a5[0])))
    return d


def main():
    fs = ler_fs(); M = medias(fs)
    T, tr, te, re_ = amostras(fs, M)
    print("Amostras: treino", len(tr), "| teste", len(te), "| ligas novas", len(re_))
    print("\nCorrelação com o total de escanteios (teste | ligas novas)")
    for c in ("linha", "prev_esc_5", "prev_esc_10", "prev_chu_5", "prev_chu_10", "chu_5", "chu_10"):
        print(f"  {c:12s} {te[[c,'total']].dropna().corr().iloc[0,1]:.3f} | {re_[[c,'total']].dropna().corr().iloc[0,1]:.3f}")
    print("\nInformação além da odd (z): treino | teste | ligas novas")
    for c in ("esc_5", "esc_10", "pchu_5", "pchu_10", "sofa_5", "sofa_10"):
        z = []
        for g in (tr, te, re_):
            d = g[[c, "pm", "y"]].dropna(); v = (d[c] - d[c].mean()) / d[c].std()
            b, se = irls(np.c_[np.ones(len(d)), logit(d.pm.values), v.values], d.y.values); z.append(f"{b[2]/se[2]:5.2f}")
        print(f"  {c:8s} {z[0]} | {z[1]} | {z[2]}")

    L = []
    for nome, f in regras(tr):
        for lado in ("Over", "Under"):
            a, b, c = res(tr[f(tr).fillna(False).values], lado), res(te[f(te).fillna(False).values], lado), res(re_[f(re_).fillna(False).values], lado)
            L.append((nome, lado, *a, *b, *c))
    Q = pd.DataFrame(L, columns=["regra", "lado", "n_tr", "roi_tr", "ep_tr", "n_te", "roi_te", "ep_te", "n_re", "roi_re", "ep_re"])
    Q.to_csv(os.path.join(AQUI, "regras_5_10.csv"), index=False, encoding="utf-8-sig")
    v = Q[(Q.n_tr >= 100) & (Q.n_te >= 50)]
    print(f"\nRegras: {len(Q)} | válidas: {len(v)} | corr ROI treino x teste {v.roi_tr.corr(v.roi_te):.3f} | positivas no treino {(v.roi_tr>0).sum()}, teste {(v.roi_te>0).sum()}, nas duas {((v.roi_tr>0)&(v.roi_te>0)).sum()}")
    print("\nMaiores ROI no treino"); print(v.sort_values("roi_tr", ascending=False).head(12).round(1).to_string(index=False))
    print("\nPositivas em treino e teste"); print(v[(v.roi_tr > 0) & (v.roi_te > 0)].round(1).to_string(index=False))
    print("\nConcordância 5j e 10j"); print(Q[Q.regra.str.contains("5j e 10j")].round(1).to_string(index=False))

    feats = [c for c in M.columns if (c.endswith("_5") or c.endswith("_10")) and "_e_" not in c and "_s_" not in c] + ["liga_esc", "liga_chu"]
    print("\nModelo só com médias de 5 e 10 jogos:", len(feats), "variáveis")
    D = fs[["ID", "dia", "ec", "ef"]].merge(M, on="ID"); D = D[(D.ec + D.ef).notna() & (D.dia < "2023-01-01")]
    gb = HistGradientBoostingRegressor(loss="poisson", max_iter=300, learning_rate=.05, min_samples_leaf=200, l2_regularization=1.0, random_state=1).fit(D[feats], D.ec + D.ef)
    T["lam"] = gb.predict(T[feats])
    sk = T.loc[tr.index]; sk = sk[sk.dia >= "2023-01-01"]
    alfa = max(((( sk.total - sk.lam) ** 2 - sk.lam) / sk.lam ** 2).mean(), 1e-3); r = 1 / alfa
    T["p"] = 1 - nbinom.cdf(np.floor(T.linha), r, r / (r + T.lam))
    sk, t2, r2 = T.loc[sk.index], T.loc[te.index], T.loc[re_.index]
    print("Correlação com total: teste", round(t2[["lam", "total"]].corr().iloc[0, 1], 3), "| ligas novas", round(r2[["lam", "total"]].corr().iloc[0, 1], 3))
    for t in (.03, .05, .10):
        print(f" EV>={t:.0%} 2023-24:", fmt(apostar(sk, sk.p.values, t)), "\n         teste :", fmt(apostar(t2, t2.p.values, t)), "\n         ligas novas:", fmt(apostar(r2, r2.p.values, t)))
    bb = apostar(t2, t2.p.values, .03); print(" teste EV>=3% por lado:", {k: fmt(g) for k, g in bb.groupby("lado")})
    bb = apostar(r2, r2.p.values, .03); print(" ligas novas EV>=3% por lado:", {k: fmt(g) for k, g in bb.groupby("lado")})
    print("\nFIM")


if __name__ == "__main__":
    main()
