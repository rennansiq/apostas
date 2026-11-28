"""Monta a tabela de fechamento Bet365 e Pinnacle por jogo, linha e seleção, a partir de ligacao.csv.

Só lê as fontes; grava apenas nesta pasta:
    python montar_fechamentos.py           -> fechamentos.csv.gz (e extrato_bruto.pkl, para refazer sem varrer de novo)
    python montar_fechamentos.py --refazer -> recalcula a partir do extrato_bruto.pkl

Regras:
  - Só vale preço antes do início (o menor entre início previsto e real).
  - Odd <= 1,01 é linha travada, nunca preço: não entra em abertura nem fechamento.
    Se o último registro antes do início é uma trava, a linha estava fechada na hora do jogo: travada=1.
    O preço guardado nesse caso é o último válido, e não se conseguiria pegá-lo no fechamento.
  - principal=1: linha da casa, ativa no fim, com over e under mais próximos entre si.
  - pin_justa: probabilidade da Pinnacle sem margem, só com todas as seleções da linha ativas.
  - lucro_b365 e lucro_pin: lucro por unidade apostada no fechamento (linhas de quarto dividem a aposta).
"""
import glob, json, os, sys
from multiprocessing import Pool
import numpy as np, pandas as pd

AQUI = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(AQUI)
D = os.path.join(BASE, "coletores", "oddspapi", "oddspapi_coleta", "futebol")
BRUTO = os.path.join(AQUI, "extrato_bruto.pkl")
TRAVA = 1.01
NOMES = {"Full Time Result": "1x2", "Over Under Full Time": "gols", "Both Teams To Score": "btts",
         "Corners - Over Under Full Time": "esc", "Corners - Over Under Team 1": "esc_t1", "Corners - Over Under Team 2": "esc_t2",
         "Bookings - Over Under Full Time": "cart", "Bookings - Over Under Team 1": "cart_t1", "Bookings - Over Under Team 2": "cart_t2"}
MK = pd.DataFrame(json.load(open(os.path.join(BASE, "coletores", "oddspapi", "oddspapi_raw", "markets.json"), encoding="utf8")))
MK = MK[(MK.sportId == 10) & MK.marketName.isin(NOMES)]
MERC = {r.marketId: (NOMES[r.marketName], r.handicap) for r in MK.itertuples()}
SEL = {o["outcomeId"]: o["outcomeName"] for r in MK.itertuples() for o in r.outcomes}


def kick_times():
    L = pd.read_csv(os.path.join(AQUI, "ligacao.csv"), low_memory=False)
    J = pd.concat([pd.read_csv(p, usecols=["fixtureId", "inicio", "inicio_real"]) for p in glob.glob(D + "/*_jogos.csv.gz")]).drop_duplicates("fixtureId")
    J = J[J.fixtureId.isin(L.fixtureId)]
    a, b = J.inicio.str[:19], J.inicio_real.fillna(J.inicio).str[:19]
    return dict(zip(J.fixtureId, np.minimum(a.values.astype(str), b.values.astype(str)) if False else [min(x, y) for x, y in zip(a, b)]))


def um(args):
    p, kick = args
    partes = []; apos = 0
    try:
        for ch in pd.read_csv(p, usecols=["fixtureId", "casa", "marketId", "outcomeId", "hora", "odd", "limite"], chunksize=3_000_000,
                              dtype={"fixtureId": "str", "casa": "str", "marketId": "int32", "outcomeId": "int32", "hora": "str", "odd": "float32", "limite": "float32"}):
            ch = ch[ch.marketId.isin(MERC) & ch.fixtureId.isin(kick)]
            if not len(ch): continue
            k = ch.fixtureId.map(kick)
            antes = ch.hora.str[:19] < k
            apos += int((~antes).sum())
            partes.append(ch[antes])
    except Exception as e:
        return (p, None, repr(e)[:150])
    if not partes: return (p, pd.DataFrame(), apos)
    a = pd.concat(partes).sort_values("hora", kind="stable")
    g = ["fixtureId", "casa", "marketId", "outcomeId"]
    ult = a.groupby(g, sort=False).tail(1)[g + ["odd"]].rename(columns={"odd": "ult_bruto"})
    v = a[a.odd > TRAVA]
    fim = v.groupby(g, sort=False).tail(1)[g + ["hora", "odd", "limite"]].rename(columns={"hora": "hora_fech", "odd": "fech", "limite": "limite"})
    ini = v.groupby(g, sort=False).head(1)[g + ["hora", "odd"]].rename(columns={"hora": "hora_abert", "odd": "abert"})
    return (p, ult.merge(fim, on=g, how="left").merge(ini, on=g, how="left"), apos)


def varrer():
    kick = kick_times()
    arqs = [a for a in sorted(glob.glob(D + "/*_odds.csv.gz"), key=os.path.getsize) if os.path.basename(a)[:10] <= "2026-10-23"]
    print("arquivos", len(arqs), "jogos", len(kick), flush=True)
    res, apos = [], 0
    with Pool(4) as po:
        for i, (p, d, n) in enumerate(po.imap_unordered(um, [(a, kick) for a in arqs])):
            if d is None: print("ERRO", os.path.basename(p), n, flush=True); continue
            res.append(d); apos += n
            if i % 25 == 0: print(i, len(arqs), flush=True)
    A = pd.concat(res, ignore_index=True)
    # jogo repartido entre dois arquivos: fica o de fechamento mais tardio
    A = A.sort_values("hora_fech", na_position="first").drop_duplicates(["fixtureId", "casa", "marketId", "outcomeId"], keep="last")
    A["k"] = A.fixtureId.map(kick)
    A.to_pickle(BRUTO)
    print("registros", len(A), "precos depois do inicio ignorados", apos, flush=True)
    return A


def lucro_over(tot, linha, odd):
    """Lucro por unidade no over. Linhas de quarto dividem a aposta em duas."""
    def meia(l):
        return np.where(tot > l, odd - 1, np.where(tot == l, 0.0, -1.0))
    q = (linha * 4) % 2 == 1
    return np.where(q, (meia(linha - .25) + meia(linha + .25)) / 2, meia(linha))


def lucro_under(tot, linha, odd):
    def meia(l):
        return np.where(tot < l, odd - 1, np.where(tot == l, 0.0, -1.0))
    q = (linha * 4) % 2 == 1
    return np.where(q, (meia(linha - .25) + meia(linha + .25)) / 2, meia(linha))


def montar(A):
    A = A.copy()
    A["mercado"] = A.marketId.map(lambda m: MERC[m][0]); A["linha"] = A.marketId.map(lambda m: MERC[m][1]); A["sel"] = A.outcomeId.map(SEL)
    print("selecoes", A.groupby("mercado").sel.unique().to_dict())
    A["travada"] = (A.ult_bruto <= TRAVA).astype(int)
    A = A[A.fech.notna()].copy()
    A["min_antes"] = (pd.to_datetime(A.k) - pd.to_datetime(A.hora_fech.str[:19])).dt.total_seconds() / 60
    # margem, justa e principal por casa
    ch = ["fixtureId", "casa", "mercado", "linha"]
    A["imp"] = 1 / A.fech
    A["n_sel"] = A.groupby(ch).sel.transform("size")
    A["n_ativas"] = (1 - A.travada).groupby([A[c] for c in ch]).transform("sum")
    A["margem"] = A.groupby(ch).imp.transform("sum") - 1
    esperado = A.mercado.map(lambda m: 3 if m == "1x2" else 2)
    A["completa"] = ((A.n_sel == esperado) & (A.n_ativas == esperado) & A.margem.between(-0.02, 0.30)).astype(int)
    A["justa"] = np.where(A.completa == 1, A.imp / (A.margem + 1), np.nan)
    A["dist"] = A.groupby(ch).fech.transform(lambda s: s.max() - s.min())
    pr = A[(A.completa == 1) & A.mercado.ne("1x2") & A.mercado.ne("btts")].drop_duplicates(ch).sort_values("dist").drop_duplicates(["fixtureId", "casa", "mercado"])[ch]
    pr["principal"] = 1
    A = A.merge(pr, on=ch, how="left"); A["principal"] = A.principal.fillna(0).astype(int)
    A.loc[A.mercado.isin(["1x2", "btts"]) & (A.completa == 1), "principal"] = 1
    # em larga por casa
    cols = ["abert", "fech", "min_antes", "travada", "margem", "principal", "justa"]
    pref = {"bet365": "b365", "pinnacle": "pin"}
    chave = ["fixtureId", "mercado", "linha", "sel"]
    out = None
    for casa, p in pref.items():
        t = A[A.casa == casa][chave + cols + ["limite"]].rename(columns={c: f"{p}_{c}" for c in cols + ["limite"]})
        out = t if out is None else out.merge(t, on=chave, how="outer")
    out = out.drop(columns=["b365_limite"])
    # resultado
    L = pd.read_csv(os.path.join(AQUI, "ligacao.csv"), low_memory=False)
    c = ["fixtureId", "stat_id", "liga_stat", "inicio_op", "invertido", "confianca", "gols_casa", "gols_fora", "esc_casa", "esc_fora", "cart_casa", "cart_fora"]
    out = out.merge(L[c], on="fixtureId")
    inv = out.invertido == 1
    for st in ("gols", "esc", "cart"):
        a, b = out[f"{st}_casa"].copy(), out[f"{st}_fora"].copy()
        out[f"{st}_t1"] = a.where(~inv, b); out[f"{st}_t2"] = b.where(~inv, a)
    tot = pd.Series(np.nan, index=out.index, dtype=float)
    for m, f in {"gols": lambda o: o.gols_t1 + o.gols_t2, "esc": lambda o: o.esc_t1 + o.esc_t2, "cart": lambda o: o.cart_t1 + o.cart_t2,
                 "esc_t1": lambda o: o.esc_t1, "esc_t2": lambda o: o.esc_t2, "cart_t1": lambda o: o.cart_t1, "cart_t2": lambda o: o.cart_t2}.items():
        ms = out.mercado == m
        tot[ms] = f(out[ms])
    out["total"] = tot
    for p in ("b365", "pin"):
        o = out[f"{p}_fech"].values.astype(float); lu = np.full(len(out), np.nan)
        s = out.sel.values; li = out.linha.values.astype(float); T = out.total.values
        ov, un = (s == "Over") & ~np.isnan(T), (s == "Under") & ~np.isnan(T)
        lu[ov] = lucro_over(T[ov], li[ov], o[ov]); lu[un] = lucro_under(T[un], li[un], o[un])
        g1, g2 = out.gols_t1.values, out.gols_t2.values
        rs = {"1": g1 > g2, "X": g1 == g2, "2": g1 < g2}
        for k, ganho in rs.items():
            m = (out.mercado.values == "1x2") & (s == k) & ~np.isnan(g1)
            lu[m] = np.where(ganho[m], o[m] - 1, -1.0)
        ambos = (g1 > 0) & (g2 > 0)
        for k, ganho in {"Yes": ambos, "No": ~ambos}.items():
            m = (out.mercado.values == "btts") & (s == k) & ~np.isnan(g1)
            lu[m] = np.where(ganho[m], o[m] - 1, -1.0)
        lu[np.isnan(o)] = np.nan  # casa sem preço nessa linha não tem aposta
        out[f"lucro_{p}"] = np.round(lu, 4)
    # vantagem da Bet365 sobre a odd justa da Pinnacle
    out["ev_b365_pin"] = np.round(out.b365_fech * out.pin_justa - 1, 4)
    fim = ["fixtureId", "stat_id", "liga_stat", "inicio_op", "confianca", "invertido", "mercado", "linha", "sel", "total",
           "b365_abert", "b365_fech", "b365_min_antes", "b365_travada", "b365_margem", "b365_principal",
           "pin_abert", "pin_fech", "pin_min_antes", "pin_travada", "pin_margem", "pin_principal", "pin_limite", "pin_justa",
           "ev_b365_pin", "lucro_b365", "lucro_pin"]
    out = out[fim].sort_values(["inicio_op", "fixtureId", "mercado", "linha", "sel"])
    for c in ("b365_min_antes", "pin_min_antes"): out[c] = out[c].round(1)
    for c in ("b365_margem", "pin_margem", "pin_justa"): out[c] = out[c].round(4)
    out.to_csv(os.path.join(AQUI, "fechamentos.csv.gz"), index=False, encoding="utf-8", compression="gzip")
    print("linhas", len(out), "jogos", out.fixtureId.nunique())
    return out


if __name__ == "__main__":
    A = pd.read_pickle(BRUTO) if "--refazer" in sys.argv else varrer()
    montar(A)
