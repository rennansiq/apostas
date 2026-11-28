"""Escanteios contra o fechamento Bet365 por cenários de chutes e conversão em escanteio, e por um modelo de previsão.

Sem Beta e sem Pinnacle. Só lê as fontes; grava nesta pasta. Nada olha o futuro: médias usam só jogos anteriores.

Três amostras:
  treino   2021-2024, Stats API  -> define limites dos cenários e seleciona regras
  teste    2025-out/2026, Stats API -> confere as regras selecionadas
  reserva  ago-out/2026, OddsPapi, ligas fora da base da Stats API -> nunca usadas para escolher nada
Modelo: gradient boosting prevê escanteios com jogos até 2022 (todas as ligas); 2023-24 ajusta a combinação com o mercado.
"""
import csv, glob, os, sqlite3, sys
import numpy as np, pandas as pd
from scipy.stats import nbinom
from sklearn.ensemble import HistGradientBoostingRegressor

csv.field_size_limit(10**8)
sys.stdout.reconfigure(encoding="utf8")
AQUI = os.path.dirname(os.path.abspath(__file__)); BASE = os.path.dirname(os.path.dirname(AQUI))
FAIXA = (1.30, 4.00)
pd.set_option("display.width", 220, "display.max_rows", 400)


def ler_fs():
    cache = os.path.join(AQUI, "fs_base.pkl")
    if os.path.exists(cache): return pd.read_pickle(cache)
    mapa = {"ID": "ID", "Liga": "Liga", "Data": "Data", "Hora": "Hora", "Status": "Status", "ID Casa": "tc", "ID Fora": "tf",
            "Gols Casa": "gc", "Gols Fora": "gf", "Escanteios Casa": "ec", "Escanteios Fora": "ef",
            "Total Chutes Casa": "sc", "Total Chutes Fora": "sf", "Chutes no Gol Casa": "gtc", "Chutes no Gol Fora": "gtf",
            "Chutes Fora Casa": "foc", "Chutes Fora Fora": "fof", "Posse Casa %": "pc", "Posse Fora %": "pf",
            "team_a_xg": "xc", "team_b_xg": "xf", "team_a_dangerous_attacks": "dac", "team_b_dangerous_attacks": "daf",
            "Faltas Casa": "fc", "Faltas Fora": "ff", "Impedimentos Casa": "ic", "Impedimentos Fora": "if_"}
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
                d = dict(zip(h, x)); rows[d["ID"]] = [d[k] for k in mapa]
    d = pd.DataFrame(list(rows.values()), columns=list(mapa.values()))
    d = d[d.Status == "complete"].copy()
    num = list(mapa.values())[5:]
    for c in num:
        d[c] = pd.to_numeric(d[c], errors="coerce")
        if c not in ("tc", "tf"): d[c] = d[c].where(d[c] >= 0)
    d = d[d.tc.notna() & d.tf.notna()]
    # zero em todas as colunas de chute = sem dado
    sem = (d.sc.fillna(0) + d.sf.fillna(0)) == 0
    for c in ("sc", "sf", "gtc", "gtf", "foc", "fof"): d.loc[sem, c] = np.nan
    for c in ("xc", "xf", "dac", "daf", "pc", "pf"): d.loc[d[c] == 0, c] = np.nan
    d["bc"] = d.sc - d.gtc - d.foc; d["bf"] = d.sf - d.gtf - d.fof  # bloqueados
    d.loc[d.bc < 0, "bc"] = np.nan; d.loc[d.bf < 0, "bf"] = np.nan
    d["dia"] = pd.to_datetime(d.Data); d["ID"] = d.ID.astype(str)
    d = d.sort_values(["dia", "Hora", "ID"]).reset_index(drop=True).drop(columns=["Status", "Data", "Hora"])
    d.to_pickle(cache)
    return d


def medias(fs):
    cache = os.path.join(AQUI, "fs_medias.pkl")
    if os.path.exists(cache): return pd.read_pickle(cache)
    N = len(fs)
    base = {"e": ("ec", "ef"), "s": ("sc", "sf"), "g": ("gtc", "gtf"), "b": ("bc", "bf"), "o": ("foc", "fof"), "x": ("xc", "xf"), "d": ("dac", "daf"), "p": ("pc", "pf"), "f": ("fc", "ff")}
    cols = []
    ca = pd.DataFrame({"g_": np.arange(N), "t": fs.tc.values, "v": 1}); fo = pd.DataFrame({"g_": np.arange(N), "t": fs.tf.values, "v": 0})
    for k, (a, b) in base.items():
        ca[k + "F"], ca[k + "A"] = fs[a].values, fs[b].values
        fo[k + "F"], fo[k + "A"] = fs[b].values, fs[a].values
        cols += [k + "F", k + "A"]
    # conversão: só jogos com escanteios e chutes
    lg = pd.concat([ca, fo]).sort_values(["g_", "v"], ascending=[True, False]).reset_index(drop=True)
    for c, e, s in (("cF", "eF", "sF"), ("cA", "eA", "sA")):
        ok = lg[e].notna() & lg[s].notna()
        lg[c + "_e"] = lg[e].where(ok); lg[c + "_s"] = lg[s].where(ok); cols += [c + "_e", c + "_s"]
    def rol(grupo, k, mp, suf):
        sh = lg.groupby(grupo, sort=False)[cols].shift(1)
        r = sh.groupby(grupo, sort=False).rolling(k, min_periods=mp).mean().reset_index(level=0, drop=True).sort_index()
        return r.add_suffix(suf)
    tv = lg.t.astype(str) + "_" + lg.v.astype(str)
    R = pd.concat([lg[["g_", "v"]], rol(lg.t, 10, 5, "_10"), rol(lg.t, 5, 3, "_5"), rol(lg.t, 20, 8, "_20"), rol(tv, 10, 4, "_m")], axis=1)
    h, a = R[R.v == 1].set_index("g_").drop(columns="v").add_prefix("H_"), R[R.v == 0].set_index("g_").drop(columns="v").add_prefix("A_")
    M = pd.concat([h, a], axis=1).reindex(np.arange(N))
    M["ID"] = fs.ID.values
    # liga nos 365 dias anteriores
    t = pd.DataFrame({"dia": fs.dia.values, "liga": fs.Liga.values, "tot": (fs.ec + fs.ef).values, "sh": (fs.sc + fs.sf).values})
    d = t.groupby(["liga", "dia"]).agg(ts=("tot", "sum"), tn=("tot", "count"), ss=("sh", "sum"), sn=("sh", "count")).reset_index()
    o = []
    for lig, g in d.groupby("liga"):
        r = g.set_index("dia")[["ts", "tn", "ss", "sn"]].rolling("365D", closed="left").sum()
        r["liga"] = lig; o.append(r.reset_index())
    d = pd.concat(o); d["liga_esc"] = d.ts / d.tn.where(d.tn >= 30); d["liga_chu"] = d.ss / d.sn.where(d.sn >= 30)
    t = t.merge(d[["liga", "dia", "liga_esc", "liga_chu"]], on=["liga", "dia"], how="left")
    M["liga_esc"], M["liga_chu"] = t.liga_esc.values, t.liga_chu.values
    M.to_pickle(cache)
    return M


def derivar(T):
    """Cenários, a partir das médias anteriores de cada time."""
    for s in ("10", "5", "20", "m"):
        conv_h = ((T[f"H_cF_e_{s}"] / T[f"H_cF_s_{s}"]) + (T[f"A_cA_e_{s}"] / T[f"A_cA_s_{s}"])) / 2
        conv_a = ((T[f"A_cF_e_{s}"] / T[f"A_cF_s_{s}"]) + (T[f"H_cA_e_{s}"] / T[f"H_cA_s_{s}"])) / 2
        sh_h = (T[f"H_sF_{s}"] + T[f"A_sA_{s}"]) / 2; sh_a = (T[f"A_sF_{s}"] + T[f"H_sA_{s}"]) / 2
        T[f"chu_{s}"], T[f"chu_h_{s}"], T[f"chu_a_{s}"] = sh_h + sh_a, sh_h, sh_a
        T[f"conv_{s}"] = (conv_h * sh_h + conv_a * sh_a) / (sh_h + sh_a)
        T[f"prev_chu_{s}"] = conv_h * sh_h + conv_a * sh_a
        T[f"prev_esc_{s}"] = (T[f"H_eF_{s}"] + T[f"A_eA_{s}"] + T[f"A_eF_{s}"] + T[f"H_eA_{s}"]) / 2
        T[f"blq_{s}"] = (T[f"H_bF_{s}"] + T[f"A_bA_{s}"] + T[f"A_bF_{s}"] + T[f"H_bA_{s}"]) / 2
        T[f"gol_{s}"] = (T[f"H_gF_{s}"] + T[f"A_gA_{s}"] + T[f"A_gF_{s}"] + T[f"H_gA_{s}"]) / 2
        T[f"dang_{s}"] = (T[f"H_dF_{s}"] + T[f"A_dA_{s}"] + T[f"A_dF_{s}"] + T[f"H_dA_{s}"]) / 2
    T["blq_pct"] = T.blq_10 / T.chu_10
    T["gol_pct"] = T.gol_10 / T.chu_10
    T["chu_min"] = T[["chu_h_10", "chu_a_10"]].min(axis=1); T["chu_max"] = T[["chu_h_10", "chu_a_10"]].max(axis=1)
    T["forma"] = T.prev_esc_5 - T.prev_esc_20
    T["liga_gap"] = T.liga_esc - T.linha
    T["esc_gap"] = T.prev_esc_10 - T.linha
    T["chu_gap"] = T.prev_chu_10 - T.linha
    T["chu_gap_m"] = T.prev_chu_m - T.linha
    T["chu_liga"] = T.chu_10 - T.liga_chu
    return T


def regras(tr):
    """Lista (nome, máscara). Limites sempre calculados no treino."""
    def terc(c):
        return tr[c].quantile([1 / 3, 2 / 3]).values
    def faixa3(g, c, lim):
        v = g[c]
        return {"baixo": v <= lim[0], "medio": (v > lim[0]) & (v <= lim[1]), "alto": v > lim[1]}
    defs = []
    for c in ("esc_gap", "chu_gap", "chu_gap_m"):
        for a, b in ((-99, -2), (-2, -1), (-1, -.5), (-.5, 0), (0, .5), (.5, 1), (1, 2), (2, 99)):
            defs.append((f"{c} em ({a},{b}]", lambda g, c=c, a=a, b=b: (g[c] > a) & (g[c] <= b)))
    for a, b in ((-99, -1), (-1, -.5), (-.5, 0), (0, .5), (.5, 1), (1, 99)):
        defs.append((f"liga_gap em ({a},{b}]", lambda g, a=a, b=b: (g.liga_gap > a) & (g.liga_gap <= b)))
    for x, y in (("chu_10", "conv_10"), ("chu_liga", "conv_10"), ("blq_10", "conv_10"), ("blq_pct", "chu_10"), ("gol_pct", "chu_10"),
                 ("chu_min", "chu_max"), ("forma", "esc_gap"), ("dang_10", "chu_10"), ("fav", "chu_10"), ("fav", "conv_10"), ("xg_10", "chu_10")):
        lx, ly = terc(x), terc(y)
        for nx in ("baixo", "medio", "alto"):
            for ny in ("baixo", "medio", "alto"):
                defs.append((f"{x} {nx} e {y} {ny}", lambda g, x=x, y=y, lx=lx, ly=ly, nx=nx, ny=ny: faixa3(g, x, lx)[nx] & faixa3(g, y, ly)[ny]))
    for l in (8.5, 9.5, 10.5):
        lc = terc("chu_10")
        for nx in ("baixo", "medio", "alto"):
            defs.append((f"linha {l} e chu_10 {nx}", lambda g, l=l, lc=lc, nx=nx: (g.linha == l) & faixa3(g, "chu_10", lc)[nx]))
    return defs


def res(g, lado):
    odd = g.over if lado == "Over" else g.under
    y = g.y if lado == "Over" else 1 - g.y
    m = odd.between(*FAIXA)
    l = np.where(y[m] == 1, odd[m] - 1, -1.0)
    n = len(l)
    return n, (l.mean() * 100 if n else np.nan), (l.std() / np.sqrt(n) * 100 if n > 1 else np.nan)


logit = lambda p: np.log(np.clip(p, .01, .99) / (1 - np.clip(p, .01, .99)))
sig = lambda x: 1 / (1 + np.exp(-x))


def irls(X, y):
    b = np.zeros(X.shape[1])
    for _ in range(30):
        p = sig(X @ b); W = np.clip(p * (1 - p), 1e-6, None)
        H = X.T @ (X * W[:, None]); b = b + np.linalg.solve(H, X.T @ (y - p))
    return b, np.sqrt(np.diag(np.linalg.inv(H)))


def apostar(g, p, t):
    b = []
    for lado, odd, prob, ganho in (("Over", g.over.values, p, g.y.values == 1), ("Under", g.under.values, 1 - p, g.y.values == 0)):
        ev = prob * odd - 1
        m = (ev >= t) & (odd >= FAIXA[0]) & (odd <= FAIXA[1])
        b.append(pd.DataFrame({"lado": lado, "ev": ev[m], "lucro": np.where(ganho[m], odd[m] - 1, -1.0)}))
    return pd.concat(b, ignore_index=True)


def fmt(b):
    if not len(b): return "0 entradas"
    return f"{len(b):>5} entradas, EV {b.ev.mean()*100:5.1f}%, ROI {b.lucro.mean()*100:6.2f}% +- {b.lucro.std()/np.sqrt(len(b))*100:4.2f}"


def main():
    fs = ler_fs(); M = medias(fs)
    print("Jogos FootyStats", len(fs), fs.dia.min().date(), fs.dia.max().date())
    print("Bloqueados válidos %", round(fs.bc.notna().mean() * 100, 1), "| médias por jogo: escanteios", round((fs.ec + fs.ef).mean(), 2), "chutes", round((fs.sc + fs.sf).mean(), 2), "no gol", round((fs.gtc + fs.gtf).mean(), 2), "fora", round((fs.foc + fs.fof).mean(), 2), "bloqueados", round((fs.bc + fs.bf).mean(), 2))
    x = fs[(fs.ec + fs.ef).notna() & fs.sc.notna() & fs.bc.notna() & fs.bf.notna()]
    print("Correlação no próprio jogo com escanteios do time:", {k: round(np.corrcoef(x.ec, x[c])[0, 1], 3) for k, c in {"chutes": "sc", "no gol": "gtc", "fora": "foc", "bloqueados": "bc"}.items()})

    c = sqlite3.connect(f"file:{os.path.join(BASE,'metodo_cartoes','base_cartoes.sqlite')}?mode=ro&immutable=1", uri=True)
    o = pd.read_sql("select ID,Liga liga_b,b365_esc_linha linha,b365_esc_over_fech over,b365_esc_under_fech under,b365_1,b365_x,b365_2 from jogos where fonte='footystats' and b365_esc_over_fech is not null", c)
    o["ID"] = o.ID.astype(str); o = o[(o.linha % 1 == .5) & (o.over > 1.01) & (o.under > 1.01)]; o["marg"] = 1 / o.over + 1 / o.under - 1; o = o[o.marg.between(0, .25)]
    ligas_base = set(o.liga_b)
    A = o.merge(fs[["ID", "Liga", "dia", "ec", "ef"]], on="ID").merge(M, on="ID")
    A = A[(A.ec + A.ef).notna()].copy()
    A["fonte"] = "stats"

    # reserva
    F = pd.read_csv(os.path.join(BASE, "ligacao_oddspapi", "fechamentos.csv.gz"), low_memory=False)
    F["stat_id"] = F.stat_id.astype(str); F = F[F.invertido == 0]
    E = F[(F.mercado == "esc") & (F.b365_principal == 1) & (F.b365_travada == 0) & (F.b365_min_antes <= 60) & (F.linha % 1 == .5)]
    W = E[E.sel == "Over"][["stat_id", "linha", "b365_fech"]].merge(E[E.sel == "Under"][["stat_id", "linha", "b365_fech"]], on=["stat_id", "linha"], suffixes=("_o", "_u")).rename(columns={"stat_id": "ID", "b365_fech_o": "over", "b365_fech_u": "under"})
    X12 = F[(F.mercado == "1x2")].pivot_table(index="stat_id", columns="sel", values="b365_fech", aggfunc="last").rename(columns={"1": "b365_1", "X": "b365_x", "2": "b365_2"}).reset_index().rename(columns={"stat_id": "ID"})
    R = W.merge(X12, on="ID", how="left").merge(fs[["ID", "Liga", "dia", "ec", "ef"]], on="ID").merge(M, on="ID")
    R = R[(R.ec + R.ef).notna() & (R.dia >= "2026-08-01")].copy()
    R["fonte"] = "reserva"

    T = derivar(pd.concat([A, R], ignore_index=True))
    T["y"] = ((T.ec + T.ef) > T.linha).astype(float); T["total"] = T.ec + T.ef
    T["pm"] = (1 / T.over) / (1 / T.over + 1 / T.under)
    i1, i2 = 1 / T.b365_1, 1 / T.b365_2
    T["fav"] = (i1 - i2).abs() / (i1 + i2 + 1 / T.b365_x)
    T["xg_10"] = (T.H_xF_10 + T.A_xA_10 + T.A_xF_10 + T.H_xA_10) / 2
    st = T[T.fonte == "stats"]
    tr, te = st[st.dia < "2025-01-01"], st[st.dia >= "2025-01-01"]
    fora = T[(T.fonte == "reserva") & ~T.Liga.isin(ligas_base)]; dentro = T[(T.fonte == "reserva") & T.Liga.isin(ligas_base)]
    print("\nAmostras: treino", len(tr), "| teste", len(te), "| reserva ligas novas", len(fora), "em", fora.Liga.nunique(), "ligas | reserva ligas da base", len(dentro))
    for n, g in (("treino", tr), ("teste", te), ("reserva", fora)):
        print(f" cego {n}: Over {res(g,'Over')[1]:.2f}%  Under {res(g,'Under')[1]:.2f}%  margem {g.assign(m=1/g.over+1/g.under-1).m.median():.3f}")
    print("\nCorrelação com o total de escanteios (teste):", {k: round(te[[k, 'total']].dropna().corr().iloc[0, 1], 3) for k in ("linha", "pm", "prev_esc_10", "prev_chu_10", "prev_chu_m", "chu_10", "blq_10", "gol_10", "conv_10", "xg_10", "dang_10", "liga_esc", "fav")})
    print("Efeito puro: regressão de over no mercado + cada cenário (z no treino | z no teste)")
    for c_ in ("chu_gap", "chu_gap_m", "esc_gap", "chu_10", "blq_10", "gol_10", "conv_10", "blq_pct", "gol_pct", "fav", "xg_10", "dang_10", "forma", "liga_gap", "chu_min"):
        zs = []
        for g in (tr, te, fora):
            d = g[[c_, "pm", "y"]].dropna()
            zc = (d[c_] - d[c_].mean()) / d[c_].std()
            b, se = irls(np.c_[np.ones(len(d)), logit(d.pm.values), zc.values], d.y.values); zs.append(f"{b[2]/se[2]:6.2f}")
        print(f"  {c_:10s} treino {zs[0]} | teste {zs[1]} | reserva {zs[2]}")

    # ---------- regras
    defs = regras(tr)
    linhas = []
    for nome, f in defs:
        for lado in ("Over", "Under"):
            mt = f(tr).fillna(False).values; me = f(te).fillna(False).values; mr = f(fora).fillna(False).values
            nt, rt, et = res(tr[mt], lado); ne, re_, ee = res(te[me], lado); nr, rr, er = res(fora[mr], lado)
            linhas.append((nome, lado, nt, rt, et, ne, re_, ee, nr, rr, er))
    Q = pd.DataFrame(linhas, columns=["regra", "lado", "n_tr", "roi_tr", "ep_tr", "n_te", "roi_te", "ep_te", "n_re", "roi_re", "ep_re"])
    Q.to_csv(os.path.join(AQUI, "regras.csv"), index=False, encoding="utf-8-sig")
    v = Q[(Q.n_tr >= 100) & (Q.n_te >= 50)]
    print(f"\nRegras testadas: {len(Q)} | válidas: {len(v)} | corr ROI treino x teste: {v.roi_tr.corr(v.roi_te):.3f} | média ROI treino {v.roi_tr.mean():.2f}, teste {v.roi_te.mean():.2f}")
    sel = v[(v.roi_tr >= 2) & (v.roi_tr / v.ep_tr >= 1)].sort_values("roi_tr", ascending=False)
    print(f"Selecionadas no treino (ROI>=+2%, >=1 erro-padrão): {len(sel)} | ROI médio no teste: {sel.roi_te.mean():.2f} | no teste positivas: {(sel.roi_te>0).sum()}")
    print(sel.round(2).to_string(index=False))
    ap = sel[(sel.roi_te > 0) & (sel.roi_te / sel.ep_te >= 1) & (sel.n_re >= 30)]
    print(f"\nAprovadas em treino e teste (>=1 erro-padrão nos dois): {len(ap)} | ROI médio na reserva (ligas novas): {ap.roi_re.mean() if len(ap) else float('nan'):.2f}")
    print(ap.round(2).to_string(index=False))
    tot = tr.assign(p=1)
    # ---------- modelo
    feats = [c for c in M.columns if c not in ("ID",) and "_e_" not in c and "_s_" not in c] + ["chu_10", "conv_10", "prev_chu_10", "prev_esc_10", "prev_chu_m", "prev_esc_m", "blq_10", "gol_10", "forma"]
    D = derivar(fs[["ID", "Liga", "dia", "ec", "ef"]].merge(M, on="ID").assign(linha=9.5))
    D["total"] = D.ec + D.ef
    D = D[D.total.notna()]
    fit = D[D.dia < "2023-01-01"]
    print("\nModelo: treinado em", len(fit), "jogos até 2022, com", len(feats), "variáveis")
    gb = HistGradientBoostingRegressor(loss="poisson", max_iter=300, learning_rate=.05, min_samples_leaf=200, l2_regularization=1.0, random_state=1)
    gb.fit(fit[feats], fit.total)
    T["lam"] = gb.predict(T[feats])
    em = st[(st.dia >= "2023-01-01") & (st.dia < "2025-01-01")].index
    m = T.loc[em]; d = m.total - m.lam
    alfa = max(((d ** 2 - m.lam) / m.lam ** 2).mean(), 1e-3); print("Dispersão", round(alfa, 4))
    r_ = 1 / alfa
    T["p_gb"] = 1 - nbinom.cdf(np.floor(T.linha), r_, r_ / (r_ + T.lam))
    st2 = T.loc[st.index]
    sk, te2 = st2.loc[em], st2[st2.dia >= "2025-01-01"]; fo2 = T.loc[fora.index]
    print("Correlação com total (teste): modelo", round(te2[["lam", "total"]].corr().iloc[0, 1], 3), "| linha", round(te2[["linha", "total"]].corr().iloc[0, 1], 3), "| média prevista", round(te2.lam.mean(), 2), "real", round(te2.total.mean(), 2))
    b, se = irls(np.c_[np.ones(len(sk)), logit(sk.pm.values), logit(sk.p_gb.values)], sk.y.values)
    bt, set_ = irls(np.c_[np.ones(len(te2)), logit(te2.pm.values), logit(te2.p_gb.values)], te2.y.values)
    br, ser = irls(np.c_[np.ones(len(fo2)), logit(fo2.pm.values), logit(fo2.p_gb.values)], fo2.y.values)
    print("Informação do modelo além do mercado (coef, z): 2023-24", round(b[2], 3), round(b[2] / se[2], 2), "| teste", round(bt[2], 3), round(bt[2] / set_[2], 2), "| reserva", round(br[2], 3), round(br[2] / ser[2], 2))
    pb = lambda g: sig(np.c_[np.ones(len(g)), logit(g.pm.values), logit(g.p_gb.values)] @ b)
    print("\nModelo puro (sem usar a odd na previsão)")
    for t in (.03, .05, .10):
        print(f" EV>={t:.0%} 2023-24:", fmt(apostar(sk, sk.p_gb.values, t)), "\n         teste :", fmt(apostar(te2, te2.p_gb.values, t)), "\n         reserva:", fmt(apostar(fo2, fo2.p_gb.values, t)))
    print("Modelo combinado com o mercado")
    for t in (0, .01, .02, .03):
        print(f" EV>={t:.0%} 2023-24:", fmt(apostar(sk, pb(sk), t)), "\n         teste :", fmt(apostar(te2, pb(te2), t)), "\n         reserva:", fmt(apostar(fo2, pb(fo2), t)))
    # calibração modelo no teste
    g = te2.assign(p=te2.p_gb); g["f"] = pd.cut(g.p, [0, .4, .45, .5, .55, .6, 1])
    print(g.groupby("f", observed=True).agg(n=("y", "size"), prev=("p", "mean"), real=("y", "mean"), mercado=("pm", "mean")).round(3).to_string())
    print("\nFIM")


if __name__ == "__main__":
    main()
