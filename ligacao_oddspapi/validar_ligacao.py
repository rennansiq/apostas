"""Valida ligacao.csv pelas odds: compara o fechamento Bet365 da OddsPapi com a The Stats API e com o resultado.

Lê uma amostra de dias (PASSO_DIAS, padrão 8) dos CSV.gz; só leitura. Grava validacao_fechamentos.csv nesta pasta.
"""
import glob, json, os, sqlite3, sys
from multiprocessing import Pool
import numpy as np, pandas as pd

AQUI = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(AQUI)
D = os.path.join(BASE, "coletores", "oddspapi", "oddspapi_coleta", "futebol")
PASSO = int(os.environ.get("PASSO_DIAS", "8"))
MK = pd.DataFrame(json.load(open(os.path.join(BASE, "coletores", "oddspapi", "oddspapi_raw", "markets.json"), encoding="utf8")))
MK = MK[MK.sportId == 10]
ALVO = {}
OUT = {}
for r in MK.itertuples():
    if r.marketName in ("Full Time Result", "Bookings - Over Under Full Time", "Corners - Over Under Full Time"):
        ALVO[r.marketId] = (r.marketName, r.handicap)
        for o in r.outcomes: OUT[o["outcomeId"]] = o["outcomeName"]


def um(args):
    p, ini = args
    fim = []
    for ch in pd.read_csv(p, usecols=["fixtureId", "casa", "marketId", "outcomeId", "hora", "odd"], chunksize=3_000_000,
                          dtype={"fixtureId": "str", "casa": "str", "marketId": "int32", "outcomeId": "int32", "hora": "str", "odd": "float32"}):
        ch = ch[ch.marketId.isin(ALVO) & ch.fixtureId.isin(ini)]
        if len(ch):
            ch = ch[ch.hora.str[:19] < ch.fixtureId.map(ini)]
            fim.append(ch)
    if not fim: return None
    a = pd.concat(fim).sort_values("hora").groupby(["fixtureId", "casa", "marketId", "outcomeId"], sort=False).tail(1)
    return a


if __name__ == "__main__":
    L = pd.read_csv(os.path.join(AQUI, "ligacao.csv"), low_memory=False)
    ini = L.set_index("fixtureId").inicio_op.str[:19].to_dict()
    arqs = sorted(glob.glob(D + "/*_odds.csv.gz"))
    arqs = [a for a in arqs if "2026-01-1" <= os.path.basename(a)[:10] <= "2026-10-21"][::PASSO]
    print("dias", len(arqs))
    with Pool(4) as po: res = [r for r in po.map(um, [(a, ini) for a in arqs]) if r is not None]
    A = pd.concat(res).drop_duplicates(["fixtureId", "casa", "marketId", "outcomeId"], keep="last")
    A["mercado"] = A.marketId.map(lambda m: ALVO[m][0]); A["linha"] = A.marketId.map(lambda m: ALVO[m][1]); A["sel"] = A.outcomeId.map(OUT)
    A.to_csv(os.path.join(AQUI, "validacao_fechamentos.csv"), index=False)
    print("fixtures na amostra", A.fixtureId.nunique())

    # 1X2 Bet365 x resultado
    X = A[(A.mercado == "Full Time Result") & (A.casa == "bet365")].pivot_table(index="fixtureId", columns="sel", values="odd", aggfunc="last").dropna()
    X = X.join(L.set_index("fixtureId")[["gols_casa", "gols_fora", "stat_id", "fonte_stat", "confianca", "passo", "invertido", "liga_stat"]])
    X["p1"] = (1 / X["1"]) / (1 / X["1"] + 1 / X["X"] + 1 / X["2"])
    X["casa_ganhou"] = (X.gols_casa > X.gols_fora).astype(int)
    X.loc[X.invertido == 1, "casa_ganhou"] = (X.gols_fora < X.gols_casa).astype(int)
    def calib(g, nome):
        b = pd.cut(g.p1, [0, .2, .3, .4, .5, .6, .7, .8, 1])
        t = g.groupby(b, observed=True).agg(n=("p1", "size"), prev=("p1", "mean"), real=("casa_ganhou", "mean")).round(3)
        print(nome, "n", len(g), "Brier", round(((g.p1 - g.casa_ganhou) ** 2).mean(), 4), "\n", t.to_string())
    calib(X, "TODOS")
    for k, g in X.groupby("confianca"): calib(g, "conf " + k)
    calib(X[X.passo == 2], "passo 2")
    calib(X[X.passo == 3], "passo 3")
    print("invertidos na amostra:", int((X.invertido == 1).sum()))

    # Stats API x OddsPapi no mesmo jogo
    c = sqlite3.connect(f"file:{os.path.join(BASE,'metodo_cartoes','base_cartoes.sqlite')}?mode=ro&immutable=1", uri=True)
    b = pd.read_sql("select ID,b365_1,b365_x,b365_2,b365_cart_linha,b365_cart_over_fech,b365_esc_linha,b365_esc_over_fech,cart_total,esc_casa,esc_fora from jogos where Data>='2026-01-01'", c)
    b["stat_id"] = b.ID.astype(str)
    X["stat_id"] = X.stat_id.astype(str)
    y = X.reset_index().merge(b, on="stat_id").dropna(subset=["b365_1"])
    y = y[y.invertido == 0]
    for nome, op, sa in (("casa", "1", "b365_1"), ("empate", "X", "b365_x"), ("fora", "2", "b365_2")):
        dif = (y[op] / y[sa] - 1).abs()
        print(f"1X2 {nome} x Stats API: n {len(y)} corr {np.corrcoef(1/y[op],1/y[sa])[0,1]:.3f} mediana dif {dif.median():.3f} dif<=5% {(dif<=.05).mean():.3f} dif>25% {(dif>.25).mean():.3f}")
    ruins = y[(y["1"] / y.b365_1 - 1).abs() > .35][["fixtureId", "1", "b365_1", "X", "b365_x", "2", "b365_2", "confianca"]]
    print("muito diferentes:", len(ruins)); print(ruins.head(10).to_string())

    # Pinnacle x Bet365 nos mesmos jogos e na mesma linha
    for merc in ("Bookings - Over Under Full Time", "Corners - Over Under Full Time"):
        m = A[A.mercado == merc].pivot_table(index=["fixtureId", "casa", "linha"], columns="sel", values="odd", aggfunc="last").dropna().reset_index()
        m["marg"] = 1 / m["Over"] + 1 / m["Under"] - 1
        m = m[m.marg.between(0, .25)]
        m["dist"] = (m["Over"] - m["Under"]).abs()
        m["pov"] = (1 / m["Over"]) / (1 / m["Over"] + 1 / m["Under"])
        pri = m.sort_values("dist").groupby(["fixtureId", "casa"]).head(1).pivot(index="fixtureId", columns="casa", values="linha").dropna()
        print(merc, "linha principal mesmos jogos: n", len(pri), "media b365", round(pri.bet365.mean(), 2), "pin", round(pri.pinnacle.mean(), 2), "dif media", round((pri.pinnacle - pri.bet365).mean(), 2), "iguais", round((pri.pinnacle == pri.bet365).mean(), 3))
        pl = m.pivot_table(index=["fixtureId", "linha"], columns="casa", values="pov").dropna()
        if len(pl) > 5: print("  mesma linha: n", len(pl), "p_over b365", round(pl.bet365.mean(), 3), "pin", round(pl.pinnacle.mean(), 3), "corr", round(pl.corr().iloc[0, 1], 3), "dif abs media", round((pl.bet365 - pl.pinnacle).abs().mean(), 3))

    # mercados com linha
    Lk = L.assign(stat_id=L.stat_id.astype(str)).set_index("fixtureId")
    for merc, col, ls, os_, tot in (("Bookings - Over Under Full Time", "cart", "b365_cart_linha", "b365_cart_over_fech", ("cart_casa", "cart_fora")),
                                    ("Corners - Over Under Full Time", "esc", "b365_esc_linha", "b365_esc_over_fech", ("esc_casa", "esc_fora"))):
        for casa in ("bet365", "pinnacle"):
            m = A[(A.mercado == merc) & (A.casa == casa)]
            if not len(m): print(merc, casa, "sem dados"); continue
            pv = m.pivot_table(index=["fixtureId", "linha"], columns="sel", values="odd", aggfunc="last").dropna().reset_index()
            pv["marg"] = 1 / pv["Over"] + 1 / pv["Under"] - 1
            pv = pv[pv.marg.between(0, .25)]
            pv["dist"] = (pv["Over"] - pv["Under"]).abs()
            pv["p_over"] = (1 / pv["Over"]) / (1 / pv["Over"] + 1 / pv["Under"])
            pr = pv.sort_values("dist").groupby("fixtureId").head(1).set_index("fixtureId")
            pr = pr.join(Lk[list(tot) + ["stat_id"]])
            pr["tot"] = pr[tot[0]] + pr[tot[1]]
            pr = pr.dropna(subset=["tot"]); pr = pr[pr.linha % 1 != 0]
            pr["over"] = (pr.tot > pr.linha).astype(int)
            print(merc, casa, "jogos", len(pr), "linhas", pr.linha.value_counts().head(5).to_dict(), "margem med", round(pr.marg.median(), 4),
                  "p_over med", round(pr.p_over.mean(), 3), "over real", round(pr.over.mean(), 3), "Brier", round(((pr.p_over - pr.over) ** 2).mean(), 4))
            if casa == "bet365":
                z = pr.reset_index().merge(b[["stat_id", ls, os_]], on="stat_id").dropna(subset=[ls])
                igual = z[z.linha == z[ls]]
                print("  x Stats API: n", len(z), "mesma linha %", round((z.linha == z[ls]).mean(), 3), "corr over (mesma linha)", round(np.corrcoef(1 / igual["Over"], 1 / igual[os_])[0, 1], 3) if len(igual) > 5 else None,
                      "dif<=5%", round(((igual["Over"] / igual[os_] - 1).abs() <= .05).mean(), 3))
