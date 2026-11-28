"""Testa a distribuição Beta (vídeo "Esportes no Excel") para over/under de escanteios, sem olhar o futuro.

p = (kappa*mu + x) / (kappa + n)
  mu    = taxa de over da linha na liga nos 365 dias anteriores (prior)
  x, n  = overs e jogos dos dois times nos últimos k jogos
  kappa = força do prior, em "jogos"

Dados: CSVs FootyStats (histórico), base_cartoes (Bet365 fechamento, uma linha por jogo, 2021-26) e
ligacao_oddspapi/fechamentos.csv.gz (Bet365 e Pinnacle, 2026). Só lê as fontes; grava nesta pasta.

Desenho:
  A) Bet365 Stats API: escolhe k, kappa e modo e ajusta o modelo até 2024; testa 2025-26 sem reajustar.
  B) OddsPapi 2026: ajusta jan-jun com a Pinnacle como mercado; testa jul-out. Total do jogo e por time.
"""
import csv, glob, os, sqlite3, sys
import numpy as np, pandas as pd

csv.field_size_limit(10**8)
sys.stdout.reconfigure(encoding="utf8")
AQUI = os.path.dirname(os.path.abspath(__file__)); BASE = os.path.dirname(os.path.dirname(AQUI))
JANELAS = (5, 10, 20)
KAPPAS = (2, 5, 10, 20, 40, 80, 160, 320)
MODOS = ("todos", "mando")
FAIXA = (1.30, 4.00)


def ler_fs():
    cache = os.path.join(AQUI, "fs_escanteios.pkl")
    if os.path.exists(cache): return pd.read_pickle(cache)
    keep = ["ID", "Liga", "Data", "Hora", "Status", "ID Casa", "ID Fora", "Escanteios Casa", "Escanteios Fora"]
    rows = {}
    for f in glob.glob(os.path.join(BASE, "metodo_cartoes", "datafootball", "*.csv")):
        with open(f, encoding="utf-8-sig", newline="") as fh:
            r = csv.reader(fh); h = next(r); n = len(h); ig, io_ = h.index("Gols Casa"), h.index("Gols Fora")
            for x in r:
                if len(x) != n:
                    try: a, b = max(int(x[ig]), 1), max(int(x[io_]), 1)
                    except ValueError: continue
                    w = {"Momentos Gols Casa": a, "Momentos Gols Fora": b, "homeGoals_timings": a, "awayGoals_timings": b}
                    o, p = [], 0
                    for c in h:
                        k = w.get(c, 1); o.append(",".join(x[p:p + k])); p += k
                    if p != len(x): continue
                    x = o
                d = dict(zip(h, x)); rows[d["ID"]] = [d[k] for k in keep]
    d = pd.DataFrame(list(rows.values()), columns=keep)
    d = d[d.Status == "complete"].copy()
    for c in ("ID Casa", "ID Fora", "Escanteios Casa", "Escanteios Fora"): d[c] = pd.to_numeric(d[c], errors="coerce")
    d = d[(d["Escanteios Casa"] >= 0) & (d["Escanteios Fora"] >= 0) & d["ID Casa"].notna() & d["ID Fora"].notna()]
    d = d.rename(columns={"ID Casa": "tc", "ID Fora": "tf", "Escanteios Casa": "ec", "Escanteios Fora": "ef"})
    d["dia"] = pd.to_datetime(d.Data); d["ID"] = d.ID.astype(str)
    d = d.sort_values(["dia", "Hora", "ID"]).reset_index(drop=True)[["ID", "Liga", "dia", "tc", "tf", "ec", "ef"]]
    d.to_pickle(cache)
    return d


def janela(sinal, grupo, k):
    """Soma e contagem dos k anteriores do grupo, sem o jogo atual. A tabela já está em ordem de data."""
    cs = sinal.groupby(grupo).cumsum()
    n = sinal.groupby(grupo).cumcount()
    a = cs.groupby(grupo).shift(1).fillna(0)
    b = cs.groupby(grupo).shift(k + 1).fillna(0)
    return (a - b).values, np.minimum(n.values, k)


def prior_liga(dia, liga, y):
    t = pd.DataFrame({"dia": dia.values, "liga": liga.values, "y": y.values}, index=dia.index)
    t = t.sort_values("dia", kind="stable")
    d = t.groupby(["liga", "dia"]).y.agg(["sum", "count"]).reset_index()
    out = []
    for _, g in d.groupby("liga"):
        s = g.set_index("dia")
        r = s[["sum", "count"]].rolling("365D", closed="left").sum()
        r["liga"] = g.liga.iloc[0]; out.append(r.reset_index())
    r = pd.concat(out)
    r["mu"] = np.where(r["count"] >= 30, r["sum"] / r["count"].clip(lower=1), np.nan)
    return t[["dia", "liga"]].merge(r[["dia", "liga", "mu"]], on=["dia", "liga"], how="left").set_index(t.index).mu.reindex(dia.index)


def contagens_total(fs, alvo):
    """Para cada (ID, linha) em alvo: mu e contagens x, n de cada janela e modo."""
    res = []
    N = len(fs)
    for L, sub in alvo.groupby("linha"):
        y = ((fs.ec + fs.ef) > L).astype(float)
        mu = prior_liga(fs.dia, fs.Liga, y)
        lg = pd.concat([pd.DataFrame({"g": np.arange(N), "ord": np.arange(N), "t": fs.tc.values, "v": 1, "y": y.values}),
                        pd.DataFrame({"g": np.arange(N), "ord": np.arange(N), "t": fs.tf.values, "v": 0, "y": y.values})]).sort_values(["ord", "v"], ascending=[True, False]).reset_index(drop=True)
        out = pd.DataFrame({"ID": fs.ID.values, "linha": L, "mu": mu.values, "y": y.values})
        for k in JANELAS:
            xt, nt = janela(lg.y, lg.t, k)
            xv, nv = janela(lg.y, lg.t.astype(str) + "_" + lg.v.astype(str), k)
            lg2 = lg[["g", "v"]].copy(); lg2["xt"], lg2["nt"], lg2["xv"], lg2["nv"] = xt, nt, xv, nv
            s = lg2.groupby("g")[["xt", "nt", "xv", "nv"]].sum().reindex(np.arange(N))
            out[f"x_todos_{k}"], out[f"n_todos_{k}"], out[f"x_mando_{k}"], out[f"n_mando_{k}"] = s.xt.values, s.nt.values, s.xv.values, s.nv.values
        res.append(out[out.ID.isin(set(sub.ID))].merge(sub[["ID", "linha"]], on=["ID", "linha"]))
        print("  linha", L, len(res[-1]), flush=True)
    return pd.concat(res, ignore_index=True)


def irls(X, y, it=30):
    b = np.zeros(X.shape[1])
    for _ in range(it):
        p = 1 / (1 + np.exp(-X @ b)); W = np.clip(p * (1 - p), 1e-6, None)
        H = X.T @ (X * W[:, None]); b = b + np.linalg.solve(H, X.T @ (y - p))
    se = np.sqrt(np.diag(np.linalg.inv(H)))
    return b, se


logit = lambda p: np.log(np.clip(p, .01, .99) / (1 - np.clip(p, .01, .99)))
sig = lambda x: 1 / (1 + np.exp(-x))
ll = lambda p, y: float(-(y * np.log(np.clip(p, .01, .99)) + (1 - y) * np.log(1 - np.clip(p, .01, .99))).mean())


def beta_p(T, modo, k, kap):
    return ((kap * T.mu + T[f"x_{modo}_{k}"]) / (kap + T[f"n_{modo}_{k}"])).values


def apostas(T, p, t, ov="over", un="under"):
    """Duas pontas: entra onde p x odd - 1 >= t. Lucro por unidade."""
    b = []
    for lado, odd, prob, ganho in (("Over", T[ov].values, p, T.y.values == 1), ("Under", T[un].values, 1 - p, T.y.values == 0)):
        ev = prob * odd - 1
        m = (ev >= t) & (odd >= FAIXA[0]) & (odd <= FAIXA[1])
        b.append(pd.DataFrame({"ID": T.ID.values[m], "dia": T.dia.values[m], "liga": T.Liga.values[m], "linha": T.linha.values[m], "lado": lado, "odd": odd[m], "ev": ev[m],
                               "lucro": np.where(ganho[m], odd[m] - 1, -1.0)}))
    return pd.concat(b, ignore_index=True)


def fmt(b):
    if not len(b): return "0 entradas"
    jogo = b.groupby("ID").lucro.mean()
    return f"{len(b):>5} entradas, EV medio {b.ev.mean()*100:5.1f}%, ROI {b.lucro.mean()*100:6.2f}% +- {jogo.std()/np.sqrt(len(jogo))*100:4.2f}"


def parte_a(fs):
    print("\n========== A) Bet365 fechamento (Stats API), uma linha por jogo")
    c = sqlite3.connect(f"file:{os.path.join(BASE,'metodo_cartoes','base_cartoes.sqlite')}?mode=ro&immutable=1", uri=True)
    o = pd.read_sql("select ID,b365_esc_linha linha,b365_esc_over_fech over,b365_esc_under_fech under from jogos where fonte='footystats' and b365_esc_over_fech is not null", c)
    o["ID"] = o.ID.astype(str); o = o[(o.linha % 1 == .5) & (o.over > 1.01) & (o.under > 1.01)]
    o["marg"] = 1 / o.over + 1 / o.under - 1; o = o[o.marg.between(0, .25)]
    T = contagens_total(fs, o[["ID", "linha"]]).merge(o, on=["ID", "linha"]).merge(fs[["ID", "dia", "Liga"]], on="ID")
    T = T[T.mu.notna() & (T.n_todos_20 >= 10) & (T.n_mando_20 >= 6)].sort_values("dia").reset_index(drop=True)
    T["pm"] = (1 / T.over) / (1 / T.over + 1 / T.under)
    dev, tes = T[T.dia < "2025-01-01"], T[T.dia >= "2025-01-01"]
    print("jogos", len(T), "treino", len(dev), "teste", len(tes), "margem med", round(T.marg.median(), 4))
    for nome, g in (("treino", dev), ("teste", tes)):
        print(nome, "logloss: mercado", round(ll(g.pm, g.y), 5), "| prior da liga", round(ll(g.mu, g.y), 5), "| constante", round(ll(np.full(len(g), g.y.mean()), g.y), 5), "| over real", round(g.y.mean(), 3), "| mercado p_over", round(g.pm.mean(), 3))
    print("\nConfigurações (log-loss; z = informação da Beta além do mercado na regressão)")
    tab = []
    for modo in MODOS:
        for k in JANELAS:
            for kap in KAPPAS:
                pdv, pts = beta_p(dev, modo, k, kap), beta_p(tes, modo, k, kap)
                X = np.c_[np.ones(len(dev)), logit(dev.pm.values), logit(pdv) - logit(dev.mu.values)]
                b, se = irls(X, dev.y.values)
                Xt = np.c_[np.ones(len(tes)), logit(tes.pm.values), logit(pts) - logit(tes.mu.values)]
                bt, set_ = irls(Xt, tes.y.values)
                tab.append((modo, k, kap, ll(pdv, dev.y.values), ll(pts, tes.y.values), b[2], b[2] / se[2], bt[2], bt[2] / set_[2], b))
    R = pd.DataFrame(tab, columns=["modo", "k", "kappa", "ll_treino", "ll_teste", "c_treino", "z_treino", "c_teste", "z_teste", "b"])
    print(R.drop(columns="b").sort_values("ll_treino").head(12).round(4).to_string(index=False))
    print("corr log-loss treino x teste", round(R.ll_treino.corr(R.ll_teste), 3), "| corr z treino x teste", round(R.z_treino.corr(R.z_teste), 3))
    m = R.sort_values("z_treino", ascending=False).iloc[0]
    print("\nmelhor z no treino:", m.modo, m.k, m.kappa, "| z treino", round(m.z_treino, 2), "| z teste", round(m.z_teste, 2))
    pure = R.sort_values("ll_treino").iloc[0]
    print("melhor log-loss no treino:", pure.modo, pure.k, pure.kappa)

    pd_ = beta_p(dev, pure.modo, pure.k, pure.kappa); pt_ = beta_p(tes, pure.modo, pure.k, pure.kappa)
    print("\nBeta pura (como no vídeo), config de menor log-loss no treino")
    for t in (0, .03, .05, .10):
        print(f" EV>={t:.0%} treino:", fmt(apostas(dev, pd_, t)), "\n         teste :", fmt(apostas(tes, pt_, t)))
    print(" Variante com prior fraco, k=10, kappa=10, todos (pensamento do vídeo)")
    pd2 = beta_p(dev, "todos", 10, 10); pt2 = beta_p(tes, "todos", 10, 10)
    for t in (.05, .10, .20):
        print(f" EV>={t:.0%} treino:", fmt(apostas(dev, pd2, t)), "\n         teste :", fmt(apostas(tes, pt2, t)))
    print(" Calibração da variante (teste): prometido x real, por faixa de p")
    cg = tes.assign(p=pt2); cg["f"] = pd.cut(cg.p, [0, .35, .45, .55, .65, 1])
    print(cg.groupby("f", observed=True).agg(n=("y", "size"), p=("p", "mean"), real=("y", "mean"), mercado=("pm", "mean")).round(3).to_string())

    print("\nBeta + mercado (config de melhor z no treino; coeficientes fixos do treino)")
    def blend(g):
        pb = beta_p(g, m.modo, m.k, m.kappa)
        X = np.c_[np.ones(len(g)), logit(g.pm.values), logit(pb) - logit(g.mu.values)]
        return sig(X @ m.b)
    print(" coeficientes", np.round(m.b, 3))
    for t in (0, .01, .02, .03, .05):
        print(f" EV>={t:.0%} treino:", fmt(apostas(dev, blend(dev), t)), "\n         teste :", fmt(apostas(tes, blend(tes), t)))
    bts = apostas(tes, blend(tes), 0.02)
    if len(bts):
        print(" teste EV>=2% por lado:", {k: fmt(g) for k, g in bts.groupby("lado")})
        print(" teste EV>=2% por ano:", {str(k): fmt(g) for k, g in bts.groupby(pd.to_datetime(bts.dia).dt.year)})
    return m, pure


def parte_b(fs, m):
    print("\n========== B) OddsPapi 2026, jogo inteiro: ajuste jan-jun com Pinnacle, teste jul-out")
    F = pd.read_csv(os.path.join(BASE, "ligacao_oddspapi", "fechamentos.csv.gz"), low_memory=False)
    F["stat_id"] = F.stat_id.astype(str)
    F = F[(F.invertido == 0) & (F.linha % 1 == .5)]
    E = F[F.mercado == "esc"]
    ov = E[E.sel == "Over"].set_index(["stat_id", "linha"]); un = E[E.sel == "Under"].set_index(["stat_id", "linha"])
    W = ov.join(un[["b365_fech", "pin_fech", "b365_travada", "pin_travada", "b365_principal"]], rsuffix="_u").reset_index()
    W = W.rename(columns={"stat_id": "ID", "b365_fech": "over", "b365_fech_u": "under", "pin_fech": "pover", "pin_fech_u": "punder"})
    alvo = W[["ID", "linha"]].drop_duplicates()
    alvo = alvo[alvo.ID.isin(set(fs.ID))]
    C = contagens_total(fs, alvo)
    T = C.merge(W, on=["ID", "linha"]).merge(fs[["ID", "dia", "Liga"]], on="ID")
    T = T[T.mu.notna() & (T.n_todos_20 >= 10)].sort_values("dia").reset_index(drop=True)
    # principal da Pinnacle: sem travas e margem razoável
    P = T[T.pin_principal.eq(1) & T.pin_justa.notna() & (T.pin_min_antes <= 240)].copy()
    P["pm"] = P.pin_justa
    dev, tes = P[P.dia < "2026-07-01"], P[P.dia >= "2026-07-01"]
    print("Pinnacle principal: jogos", len(P), "treino", len(dev), "teste", len(tes))
    print(" logloss Pinnacle treino", round(ll(dev.pm, dev.y), 5), "teste", round(ll(tes.pm, tes.y), 5), "| prior liga teste", round(ll(tes.mu, tes.y), 5))
    linhas = []
    for modo in MODOS:
        for k in JANELAS:
            for kap in (10, 40, 160, 320):
                pb, pt = beta_p(dev, modo, k, kap), beta_p(tes, modo, k, kap)
                b, se = irls(np.c_[np.ones(len(dev)), logit(dev.pm.values), logit(pb) - logit(dev.mu.values)], dev.y.values)
                bt, set_ = irls(np.c_[np.ones(len(tes)), logit(tes.pm.values), logit(pt) - logit(tes.mu.values)], tes.y.values)
                linhas.append((modo, k, kap, b[2], b[2] / se[2], bt[2], bt[2] / set_[2], b))
    R = pd.DataFrame(linhas, columns=["modo", "k", "kappa", "c_treino", "z_treino", "c_teste", "z_teste", "b"])
    print(R.drop(columns="b").sort_values("z_treino", ascending=False).head(6).round(3).to_string(index=False))
    q = R.sort_values("z_treino", ascending=False).iloc[0]

    def blend(g):
        pb = beta_p(g, q.modo, q.k, q.kappa)
        return sig(np.c_[np.ones(len(g)), logit(g.pin_justa.values), logit(pb) - logit(g.mu.values)] @ q.b)
    # apostas na Bet365, na linha principal dela, com preços frescos das duas casas
    B = T[T.b365_principal.eq(1) & T.pin_justa.notna() & (T.b365_travada == 0) & (T.pin_travada == 0) & (T.b365_min_antes <= 60) & (T.pin_min_antes <= 60)].copy()
    d2, t2 = B[B.dia < "2026-07-01"], B[B.dia >= "2026-07-01"]
    print("\nBet365 principal, preços a até 60 min: treino", len(d2), "teste", len(t2))
    print(" só Pinnacle justa (sem Beta):")
    for t in (0, .02, .04):
        print(f"  EV>={t:.0%} treino:", fmt(apostas(d2, d2.pin_justa.values, t)), "\n          teste :", fmt(apostas(t2, t2.pin_justa.values, t)))
    print(" Pinnacle + Beta:")
    for t in (0, .02, .04):
        print(f"  EV>={t:.0%} treino:", fmt(apostas(d2, blend(d2), t)), "\n          teste :", fmt(apostas(t2, blend(t2), t)))
    bb = apostas(t2, t2.pin_justa.values, .02)
    if len(bb):
        print(" só Pinnacle, EV>=2%, teste, por lado:", {k: fmt(g) for k, g in bb.groupby("lado")})
        top = bb[bb.liga.isin(["England Premier League", "Spain La Liga", "Italy Serie A", "Germany Bundesliga", "France Ligue 1"])]
        print(" top 5 ligas:", fmt(top), "| demais:", fmt(bb[~bb.index.isin(top.index)]))
    print("\n Beta pura apostando na Pinnacle (teste, EV>=3%):", fmt(apostas(tes.rename(columns={"over": "_o", "under": "_u"}), beta_p(tes, "todos", 10, 40), .03, "pover", "punder")))
    return F


def parte_c(fs, F):
    print("\n========== C) Escanteios por time, 2026: ajuste na 1a metade do periodo, teste na 2a")
    E = F[F.mercado.isin(["esc_t1", "esc_t2"])]
    ov = E[E.sel == "Over"].set_index(["stat_id", "mercado", "linha"]); un = E[E.sel == "Under"].set_index(["stat_id", "mercado", "linha"])
    W = ov.join(un[["b365_fech", "pin_fech"]], rsuffix="_u").reset_index().rename(columns={"stat_id": "ID", "b365_fech": "over", "b365_fech_u": "under"})
    W = W[W.ID.isin(set(fs.ID))]
    N = len(fs)
    # tabela por time: escanteios a favor e contra
    lg = pd.concat([pd.DataFrame({"g": np.arange(N), "t": fs.tc.values, "v": 1, "f": fs.ec.values, "c": fs.ef.values}),
                    pd.DataFrame({"g": np.arange(N), "t": fs.tf.values, "v": 0, "f": fs.ef.values, "c": fs.ec.values})]).sort_values(["g", "v"], ascending=[True, False]).reset_index(drop=True)
    res = []
    for L, sub in W.groupby("linha"):
        if not 1.5 <= L <= 9.5: continue
        tab = pd.DataFrame({"ID": fs.ID.values})
        mu_c = prior_liga(fs.dia, fs.Liga, (fs.ec > L).astype(float)).values
        mu_f = prior_liga(fs.dia, fs.Liga, (fs.ef > L).astype(float)).values
        for k in (10, 20):
            xf, nf = janela((lg.f > L).astype(float), lg.t, k)
            xc, nc = janela((lg.c > L).astype(float), lg.t, k)
            l2 = lg[["g", "v"]].copy(); l2["xf"], l2["nf"], l2["xc"], l2["nc"] = xf, nf, xc, nc
            ca, fo = l2[l2.v == 1].set_index("g"), l2[l2.v == 0].set_index("g")
            tab[f"xt1_{k}"] = ca.xf.reindex(range(N)).values + fo.xc.reindex(range(N)).values
            tab[f"nt1_{k}"] = ca.nf.reindex(range(N)).values + fo.nc.reindex(range(N)).values
            tab[f"xt2_{k}"] = fo.xf.reindex(range(N)).values + ca.xc.reindex(range(N)).values
            tab[f"nt2_{k}"] = fo.nf.reindex(range(N)).values + ca.nc.reindex(range(N)).values
        tab["mu1"], tab["mu2"], tab["y1"], tab["y2"] = mu_c, mu_f, (fs.ec.values > L).astype(float), (fs.ef.values > L).astype(float)
        t = sub.merge(tab, on="ID")
        s = t.mercado.eq("esc_t1").values
        t["mu"] = np.where(s, t.mu1, t.mu2); t["y"] = np.where(s, t.y1, t.y2)
        for k in (10, 20):
            t[f"x_{k}"] = np.where(s, t[f"xt1_{k}"], t[f"xt2_{k}"]); t[f"n_{k}"] = np.where(s, t[f"nt1_{k}"], t[f"nt2_{k}"])
        res.append(t[["ID", "mercado", "linha", "y", "mu", "x_10", "n_10", "x_20", "n_20", "over", "under", "pin_fech", "pin_fech_u", "pin_justa", "b365_principal", "pin_principal", "b365_travada", "pin_travada", "b365_min_antes", "pin_min_antes"]])
    T = pd.concat(res, ignore_index=True).merge(fs[["ID", "dia", "Liga"]], on="ID")
    T = T[T.mu.notna() & (T.n_20 >= 10)].sort_values("dia").reset_index(drop=True)
    P = T[T.pin_principal.eq(1) & T.pin_justa.notna()].copy(); P["pm"] = P.pin_justa
    corte = P.dia.quantile(.5)  # linhas de time só existem a partir do 2º semestre: divide a amostra ao meio
    print("periodo", P.dia.min().date(), P.dia.max().date(), "corte", corte.date())
    dev, tes = P[P.dia < corte], P[P.dia >= corte]
    print("Pinnacle principal (linhas de time): treino", len(dev), "teste", len(tes), "| logloss Pinnacle teste", round(ll(tes.pm, tes.y), 5))
    best = None
    for k in (10, 20):
        for kap in (10, 40, 160):
            pb = ((kap * dev.mu + dev[f"x_{k}"]) / (kap + dev[f"n_{k}"])).values; pt = ((kap * tes.mu + tes[f"x_{k}"]) / (kap + tes[f"n_{k}"])).values
            b, se = irls(np.c_[np.ones(len(dev)), logit(dev.pm.values), logit(pb) - logit(dev.mu.values)], dev.y.values)
            bt, st = irls(np.c_[np.ones(len(tes)), logit(tes.pm.values), logit(pt) - logit(tes.mu.values)], tes.y.values)
            print(f" k={k} kappa={kap}: z treino {b[2]/se[2]:.2f}, z teste {bt[2]/st[2]:.2f}")
            if best is None or b[2] / se[2] > best[0]: best = (b[2] / se[2], k, kap, b)
    _, k, kap, bb = best
    B = T[T.b365_principal.eq(1) & T.pin_justa.notna() & (T.b365_travada == 0) & (T.b365_min_antes <= 120) & (T.pin_min_antes <= 120)].copy()
    d2, t2 = B[B.dia < corte], B[B.dia >= corte]
    def blend(g):
        pb = ((kap * g.mu + g[f"x_{k}"]) / (kap + g[f"n_{k}"])).values
        return sig(np.c_[np.ones(len(g)), logit(g.pin_justa.values), logit(pb) - logit(g.mu.values)] @ bb)
    print(" Bet365 por time, preços a até 120 min: treino", len(d2), "teste", len(t2))
    for nome, fn in (("Pinnacle", lambda g: g.pin_justa.values), ("Pinnacle+Beta", blend)):
        for t in (0, .02, .04):
            print(f"  {nome} EV>={t:.0%} treino:", fmt(apostas(d2, fn(d2), t)), "\n      teste :", fmt(apostas(t2, fn(t2), t)))


if __name__ == "__main__":
    fs = ler_fs()
    if "c" in sys.argv:
        F = pd.read_csv(os.path.join(BASE, "ligacao_oddspapi", "fechamentos.csv.gz"), low_memory=False)
        F["stat_id"] = F.stat_id.astype(str); F = F[(F.invertido == 0) & (F.linha % 1 == .5)]
        parte_c(fs, F); sys.exit()
    print("FootyStats com escanteios:", len(fs), fs.dia.min().date(), fs.dia.max().date(), "ligas", fs.Liga.nunique())
    m, pure = parte_a(fs)
    F = parte_b(fs, m)
    parte_c(fs, F)
