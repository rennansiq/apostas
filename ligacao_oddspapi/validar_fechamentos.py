"""Confere fechamentos.csv.gz: contagens, frescor do preço, Stats API, calibração e aposta cega. Só leitura."""
import os, sqlite3
import numpy as np, pandas as pd
pd.set_option("display.width", 220, "display.max_rows", 200)
AQUI = os.path.dirname(os.path.abspath(__file__)); BASE = os.path.dirname(AQUI)
F = pd.read_csv(os.path.join(AQUI, "fechamentos.csv.gz"), low_memory=False)
print("linhas", len(F), "jogos", F.fixtureId.nunique(), "MB", round(os.path.getsize(os.path.join(AQUI, "fechamentos.csv.gz")) / 1e6, 1))

print("\n== jogos por mercado (com resultado)")
for m, g in F[F.lucro_b365.notna() | F.lucro_pin.notna()].groupby("mercado"):
    print(m, "b365 principal", g[g.b365_principal == 1].fixtureId.nunique(), "pin principal", g[g.pin_principal == 1].fixtureId.nunique(),
          "justa+b365", g[g.ev_b365_pin.notna() & (g.b365_travada == 0)].fixtureId.nunique(), "linhas por jogo", round(g.groupby("fixtureId").linha.nunique().mean(), 1))

print("\n== frescor do fechamento (min antes do jogo), linha principal")
for p in ("b365", "pin"):
    for m in ("1x2", "gols", "esc", "cart"):
        s = F[(F.mercado == m) & (F[f"{p}_principal"] == 1)][f"{p}_min_antes"]
        print(p, m, "n", len(s), "med", round(s.median(), 1), "p90", round(s.quantile(.9), 1), "neg", int((s < 0).sum()), ">120min %", round((s > 120).mean() * 100, 1))
print("linhas travadas %", {m: (round(g.b365_travada.mean() * 100, 1), round(g.pin_travada.mean() * 100, 1)) for m, g in F.groupby("mercado")})

print("\n== x Stats API (linha principal)")
c = sqlite3.connect(f"file:{os.path.join(BASE,'metodo_cartoes','base_cartoes.sqlite')}?mode=ro&immutable=1", uri=True)
b = pd.read_sql("select ID,b365_cart_linha,b365_cart_over_fech,b365_cart_under_fech,b365_esc_linha,b365_esc_over_fech,b365_esc_under_fech,b365_1 from jogos where Data>='2026-01-01'", c)
b["stat_id"] = b.ID.astype(str); F["stat_id"] = F.stat_id.astype(str)
for m, ls, ov in (("cart", "b365_cart_linha", "b365_cart_over_fech"), ("esc", "b365_esc_linha", "b365_esc_over_fech")):
    x = F[(F.mercado == m) & (F.sel == "Over") & (F.b365_principal == 1)].merge(b, on="stat_id").dropna(subset=[ls])
    e = x[x.linha == x[ls]]
    print(m, "n", len(x), "mesma linha %", round((x.linha == x[ls]).mean() * 100, 1), "corr", round(np.corrcoef(1 / e.b365_fech, 1 / e[ov])[0, 1], 3), "dif<=5% %", round(((e.b365_fech / e[ov] - 1).abs() <= .05).mean() * 100, 1))
x = F[(F.mercado == "1x2") & (F.sel == "1") & (F.b365_principal == 1)].merge(b, on="stat_id").dropna(subset=["b365_1"])
print("1x2 n", len(x), "corr", round(np.corrcoef(1 / x.b365_fech, 1 / x.b365_1)[0, 1], 3))

print("\n== calibração e aposta cega no fechamento, linha principal e ativa (lucro por unidade)")
for m in ("1x2", "gols", "btts", "esc", "esc_t1", "esc_t2", "cart", "cart_t1", "cart_t2"):
    g = F[F.mercado == m]
    for p in ("b365", "pin"):
        s = g[(g[f"{p}_principal"] == 1) & (g[f"{p}_travada"] == 0) & g[f"lucro_{p}"].notna()]
        if not len(s): continue
        by = {k: (len(v), round(v[f"lucro_{p}"].mean() * 100, 2)) for k, v in s.groupby("sel")}
        print(m, p, "jogos", s.fixtureId.nunique(), "margem med %", round(s[f"{p}_margem"].median() * 100, 1), "ROI por selecao (n,%)", by)

print("\n== valor: Bet365 ativa contra justa da Pinnacle, linha com as duas casas (prévia, não é backtest final)")
V = F[F.ev_b365_pin.notna() & (F.b365_travada == 0) & F.lucro_b365.notna() & (F.b365_fech.between(1.3, 4))].copy()
V["sem"] = V.inicio_op.str[:7]
for m in ("1x2", "gols", "btts", "esc", "cart"):
    g = V[V.mercado == m]
    for lim in (0, .02, .04, .06):
        s = g[g.ev_b365_pin > lim]
        if len(s) < 30: continue
        j = s.groupby("fixtureId").lucro_b365.first()
        ep = s.lucro_b365.std() / np.sqrt(s.fixtureId.nunique())
        print(m, f"ev>{lim:.0%}", "apostas", len(s), "jogos", s.fixtureId.nunique(), "ev medio %", round(s.ev_b365_pin.mean() * 100, 1), "ROI %", round(s.lucro_b365.mean() * 100, 2), "+-ep", round(ep * 100, 2))
print("\nfrescor nas apostas com ev>4%:", V[V.ev_b365_pin > .04].groupby("mercado")[["b365_min_antes", "pin_min_antes"]].median().round(1).to_dict())
