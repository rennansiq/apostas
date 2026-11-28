"""Features pré-jogo para estudo de cartões a partir de CSVs da FootyStats.

Uso:
    python3 features_jogo.py saida.csv arquivo1.csv [arquivo2.csv ...]

Para cada jogo, usando SOMENTE jogos anteriores (sem vazamento):
  - árbitro: média de cartões e de faltas nos últimos 10 jogos (todas as ligas dos CSVs)
  - mandante e visitante: médias dos últimos 10 jogos de
      cartões recebidos, cartões do adversário, cartões totais do jogo,
      faltas cometidas, faltas sofridas
  - contagens nos últimos 10 jogos: quantas vezes o OVER bateu em cada linha
      (cartões totais 2.5–7.5, cartões do time 0.5–3.5, faltas totais 19.5–31.5),
      para o árbitro e para cada time; *_n10 = jogos válidos na janela (under = n10 - over).
      freq_na_linha(df, "coluna_linha") escolhe a contagem da linha do próprio jogo.
  - tabela antes do jogo (ligas de pontos corridos): posição, pontos, jogos restantes,
      distância para a zona de rebaixamento e para a faixa de cima (título/vaga/acesso)
      e um índice must_win (0, 1, 2) por time
"""
import sys, csv, re
import numpy as np, pandas as pd

# ---------- configuração das zonas por liga (nome da coluna "Liga" da FootyStats) ----------
# topo = posições que contam como objetivo (título + vagas/acesso); rebaix = nº de rebaixados
ZONAS = {
    "Brazil Serie A": {"topo": 6, "rebaix": 4},
    "Brazil Serie B": {"topo": 4, "rebaix": 4},
    "Brazil Serie C": {"topo": 8, "rebaix": 2},   # 1ª fase: 8 avançam, 2 caem
    "England Premier League": {"topo": 5, "rebaix": 3},
    "England Championship": {"topo": 6, "rebaix": 3},
    "Spain La Liga": {"topo": 6, "rebaix": 3},
    "Italy Serie A": {"topo": 6, "rebaix": 3},
    "Germany Bundesliga": {"topo": 6, "rebaix": 3},   # 16º vai ao playoff
    "France Ligue 1": {"topo": 4, "rebaix": 3},
    "Netherlands Eredivisie": {"topo": 5, "rebaix": 3},
    "Portugal Liga NOS": {"topo": 4, "rebaix": 3},
    "Argentina Primera División": {"topo": 8, "rebaix": 2},  # formato muda por ano: revisar
}
PADRAO = {"topo": 4, "rebaix": 3}
LINHAS_CART = [2.5, 3.5, 4.5, 5.5, 6.5, 7.5]          # cartões totais do jogo
LINHAS_CART_TIME = [0.5, 1.5, 2.5, 3.5]                 # cartões recebidos por um time
LINHAS_FALT = [19.5, 21.5, 23.5, 25.5, 27.5, 29.5, 31.5]  # faltas totais do jogo
LIMIAR_PERTO = 3      # pontos: "decisivo"
LIMIAR_MEDIO = 6      # pontos: "pressão"
FRACAO_RETA_FINAL = 0.6


# ---------- leitura robusta do CSV da FootyStats (minutos dos gols com vírgulas sem aspas) ----------
def ler_footystats(path):
    with open(path, encoding="utf-8-sig") as fh:
        r = csv.reader(fh)
        h = next(r)
        n = len(h)
        multi = [c for c in ("Momentos Gols Casa", "Momentos Gols Fora", "homeGoals_timings", "awayGoals_timings") if c in h]
        rows = []
        for x in r:
            if len(x) == n:
                rows.append(x); continue
            try:
                gc, gf = int(x[h.index("Gols Casa")]), int(x[h.index("Gols Fora")])
            except Exception:
                continue
            a, b = max(gc, 1), max(gf, 1)
            width = {"Momentos Gols Casa": a, "Momentos Gols Fora": b, "homeGoals_timings": a, "awayGoals_timings": b}
            out, p = [], 0
            for col in h:
                w = width.get(col, 1) if col in multi else 1
                out.append(",".join(x[p:p + w])); p += w
            if p == len(x):
                rows.append(out)
    df = pd.DataFrame(rows, columns=h)
    df["arquivo_origem"] = path
    return df


def num(s):
    return pd.to_numeric(s.astype(str).str.rstrip("%"), errors="coerce")


def preparar(paths):
    df = pd.concat([ler_footystats(p) for p in paths], ignore_index=True).drop_duplicates("ID")
    df["Temporada_txt"] = df["Temporada"].astype(str)
    df["Temporada"] = df["Temporada_txt"].str.extract(r"(\d{4})")[0]   # "2025/2026" -> 2025
    for c in ["ID", "Temporada", "ID Casa", "ID Fora", "ID Árbitro", "Gols Casa", "Gols Fora",
              "Amarelos Casa", "Amarelos Fora", "Vermelhos Casa", "Vermelhos Fora", "Faltas Casa", "Faltas Fora"]:
        df[c] = num(df[c])
    df["Data"] = pd.to_datetime(df["Data"])
    df = df.sort_values(["Data", "Hora", "ID"]).reset_index(drop=True)
    neg = lambda c: df[c].where(df[c] >= 0)
    df["cart_casa"] = neg("Amarelos Casa") + neg("Vermelhos Casa").fillna(0)
    df["cart_fora"] = neg("Amarelos Fora") + neg("Vermelhos Fora").fillna(0)
    df["cart_total"] = df.cart_casa + df.cart_fora
    df["falt_casa"] = df["Faltas Casa"].where(df["Faltas Casa"] > 0)
    df["falt_fora"] = df["Faltas Fora"].where(df["Faltas Fora"] > 0)
    df["falt_total"] = df.falt_casa + df.falt_fora
    df["arbitro"] = df["ID Árbitro"].where(df["ID Árbitro"] > 0)
    df["ok"] = df.Status.eq("complete")
    return df


def media_movel(s, n=10, minp=5):
    return s.shift().rolling(n, min_periods=minp).mean()


def tag(x):
    return str(x).replace(".", "")


def soma_movel(s, n=10, minp=5):
    return s.shift().rolling(n, min_periods=minp).sum()


def conta_movel(s, n=10):
    return s.notna().astype(float).shift().rolling(n, min_periods=1).sum()


def indicadores(df):
    """Colunas 0/1 de over por linha (NaN quando o dado falta). Under = jogos_validos - over."""
    for L in LINHAS_CART:
        df[f"cart_over{tag(L)}"] = (df.cart_total > L).astype(float).where(df.cart_total.notna())
    for L in LINHAS_FALT:
        df[f"falt_over{tag(L)}"] = (df.falt_total > L).astype(float).where(df.falt_total.notna())
    return df


def features_arbitro(df):
    d = df[df.ok & df.arbitro.notna()]
    g = d.groupby("arbitro")
    out = pd.DataFrame(index=d.index)
    out["arb_cart_m10"] = g.cart_total.transform(media_movel)
    out["arb_falt_m10"] = g.falt_total.transform(media_movel)
    out["arb_jogos_antes"] = g.cumcount()
    out["arb_cart_n10"] = g.cart_total.transform(conta_movel)
    out["arb_falt_n10"] = g.falt_total.transform(conta_movel)
    for L in LINHAS_CART:
        out[f"arb_cart_over{tag(L)}_10"] = g[f"cart_over{tag(L)}"].transform(soma_movel)
    for L in LINHAS_FALT:
        out[f"arb_falt_over{tag(L)}_10"] = g[f"falt_over{tag(L)}"].transform(soma_movel)
    # jogos futuros/incompletos: usar a média até o último jogo completo do árbitro
    res = df[["arbitro"]].join(out)
    last = d.groupby("arbitro").apply(lambda x: pd.Series({
        "c": x.cart_total.tail(10).mean() if x.cart_total.tail(10).notna().sum() >= 5 else np.nan,
        "f": x.falt_total.tail(10).mean() if x.falt_total.tail(10).notna().sum() >= 5 else np.nan}))
    fut = ~df.ok & df.arbitro.notna()
    res.loc[fut, "arb_cart_m10"] = df.loc[fut, "arbitro"].map(last.c)
    res.loc[fut, "arb_falt_m10"] = df.loc[fut, "arbitro"].map(last.f)
    return res.drop(columns="arbitro")


def features_times(df):
    base = df[["ID", "Data", "ok"]]
    casa = base.assign(team=df["ID Casa"], mando="casa", cart_rec=df.cart_casa, cart_adv=df.cart_fora,
                       falt_com=df.falt_casa, falt_sof=df.falt_fora, cart_jogo=df.cart_total)
    fora = base.assign(team=df["ID Fora"], mando="fora", cart_rec=df.cart_fora, cart_adv=df.cart_casa,
                       falt_com=df.falt_fora, falt_sof=df.falt_casa, cart_jogo=df.cart_total)
    L = pd.concat([casa, fora]).sort_values(["Data", "ID"])
    L["falt_jogo"] = L.falt_com + L.falt_sof
    vals = ["cart_rec", "cart_adv", "cart_jogo", "falt_com", "falt_sof"]
    conts = []
    for Lh in LINHAS_CART:
        c = f"cart_jogo_over{tag(Lh)}"; L[c] = (L.cart_jogo > Lh).astype(float).where(L.cart_jogo.notna()); conts.append(c)
    for Lh in LINHAS_CART_TIME:
        c = f"cart_rec_over{tag(Lh)}"; L[c] = (L.cart_rec > Lh).astype(float).where(L.cart_rec.notna()); conts.append(c)
    for Lh in LINHAS_FALT:
        c = f"falt_jogo_over{tag(Lh)}"; L[c] = (L.falt_jogo > Lh).astype(float).where(L.falt_jogo.notna()); conts.append(c)
    # só jogos completos entram na média; a média vale para o jogo seguinte
    Lc = L[L.ok].copy()
    g = Lc.groupby("team")
    for v in vals:
        Lc[v + "_m10"] = g[v].transform(media_movel)
    for c in conts:
        Lc[c + "_10"] = g[c].transform(soma_movel)
    Lc["cart_n10"] = g.cart_jogo.transform(conta_movel)
    Lc["falt_n10"] = g.falt_jogo.transform(conta_movel)
    extra = [c + "_10" for c in conts] + ["cart_n10", "falt_n10"]
    L = L.merge(Lc[["ID", "team"] + [v + "_m10" for v in vals] + extra], on=["ID", "team"], how="left")
    # jogos não completos: última média disponível
    lastv = Lc.groupby("team")[vals].apply(lambda x: x.tail(10).mean())
    for v in vals:
        m = L[v + "_m10"].isna() & ~L.ok
        L.loc[m, v + "_m10"] = L.loc[m, "team"].map(lastv[v])
    cols = [v + "_m10" for v in vals] + extra
    H = L[L.mando == "casa"].set_index("ID")[cols].add_prefix("casa_")
    A = L[L.mando == "fora"].set_index("ID")[cols].add_prefix("fora_")
    return H.join(A)


def tabela_antes(df):
    """Para cada jogo de liga de pontos corridos, a situação dos dois times ANTES do jogo."""
    rows = []
    for (liga, temp), d in df.groupby(["Liga", "Temporada"]):
        z = ZONAS.get(liga, PADRAO)
        times = pd.unique(pd.concat([d["ID Casa"], d["ID Fora"]]).dropna())
        nt = len(times)
        total = 2 * (nt - 1)
        pts = {t: 0 for t in times}; gp = {t: 0 for t in times}; sg = {t: 0 for t in times}; gm = {t: 0 for t in times}
        for data, dd in d.groupby("Data", sort=True):
            # tabela antes deste dia
            tab = pd.DataFrame({"pts": pts, "j": gp, "sg": sg, "gm": gm})
            tab = tab.sort_values(["pts", "sg", "gm"], ascending=False)
            tab["pos"] = np.arange(1, nt + 1)
            corte_topo = tab.pts.iloc[z["topo"] - 1] if nt >= z["topo"] else np.nan
            corte_salv = tab.pts.iloc[nt - z["rebaix"] - 1] if z["rebaix"] else np.nan  # último fora da Z
            primeiro_z = tab.pts.iloc[nt - z["rebaix"]] if z["rebaix"] else np.nan
            lider, vice = tab.pts.iloc[0], tab.pts.iloc[1]
            for _, r in dd.iterrows():
                for lado, t in (("casa", r["ID Casa"]), ("fora", r["ID Fora"])):
                    if t not in tab.index:
                        continue
                    p, j, pos = tab.at[t, "pts"], tab.at[t, "j"], tab.at[t, "pos"]
                    rest = total - j
                    na_z = pos > nt - z["rebaix"]
                    dist_z = (p - primeiro_z) if not na_z else (p - corte_salv)  # >0 folga; <0 precisa subir
                    dist_topo = p - corte_topo  # >=0 dentro; <0 precisa subir
                    alcanca_topo = dist_topo + 3 * rest >= 0
                    dist_lider = (p - vice) if pos == 1 else (p - lider)  # líder: folga sobre o vice
                    briga_titulo = (pos == 1 and dist_lider <= 3 * rest) or (pos > 1 and dist_lider + 3 * rest >= 0)
                    risco_z = (na_z or dist_z <= 3 * rest)
                    reta = j / total >= FRACAO_RETA_FINAL if total else False
                    perto = min(abs(dist_z) if risco_z else 99, abs(dist_topo) if alcanca_topo else 99,
                                abs(dist_lider) if briga_titulo else 99)
                    mw = 0
                    if reta and perto <= LIMIAR_PERTO:
                        mw = 2
                    elif (reta and perto <= LIMIAR_MEDIO) or (perto <= LIMIAR_PERTO and j / total >= 0.4):
                        mw = 1
                    rebaixado = na_z and (dist_z + 3 * rest < 0)
                    sem_objetivo = ((not alcanca_topo) and (not briga_titulo) and (not na_z) and (dist_z > 3 * rest)) or rebaixado
                    rows.append({"ID": r["ID"], "lado": lado, "pos": pos, "pts": p, "jogos": j, "restantes": rest,
                                 "dist_rebaix": dist_z, "dist_topo": dist_topo, "dist_lider": dist_lider, "na_zona": int(na_z),
                                 "must_win": mw, "sem_objetivo": int(sem_objetivo)})
            # atualiza com os jogos completos do dia
            for _, r in dd[dd.ok].iterrows():
                h, a, x, y = r["ID Casa"], r["ID Fora"], r["Gols Casa"], r["Gols Fora"]
                if pd.isna(x) or pd.isna(y) or h not in pts or a not in pts:
                    continue
                gp[h] += 1; gp[a] += 1; sg[h] += x - y; sg[a] += y - x; gm[h] += x; gm[a] += y
                if x > y: pts[h] += 3
                elif x < y: pts[a] += 3
                else: pts[h] += 1; pts[a] += 1
    T = pd.DataFrame(rows)
    if T.empty:
        return T
    W = T.pivot(index="ID", columns="lado")
    W.columns = [f"{b}_{a}" for a, b in W.columns]
    W["must_win_algum"] = W[["casa_must_win", "fora_must_win"]].max(axis=1)
    W["must_win_ambos"] = W[["casa_must_win", "fora_must_win"]].min(axis=1)
    return W


def freq_na_linha(df, col_linha, prefixo="cart"):
    """Dada uma coluna com a linha do jogo (ex.: linha de cartões da casa de apostas),
    devolve quantas vezes o OVER bateu nos últimos 10 jogos do árbitro e de cada time, nessa linha.
    Under = *_n10 - over."""
    out = {}
    for quem, col_tpl, ncol in (("arb", "arb_{p}_over{t}_10", "arb_{p}_n10"),
                                ("casa", "casa_{p}_jogo_over{t}_10", "casa_{p}_n10"),
                                ("fora", "fora_{p}_jogo_over{t}_10", "fora_{p}_n10")):
        vals = np.full(len(df), np.nan)
        for i, L in enumerate(df[col_linha].values):
            c = col_tpl.format(p=prefixo, t=tag(L)) if pd.notna(L) else None
            if c and c in df.columns:
                vals[i] = df[c].values[i]
        out[f"{quem}_{prefixo}_over_linha_10"] = vals
        out[f"{quem}_{prefixo}_under_linha_10"] = df[ncol.format(p=prefixo)].values - vals
    return pd.DataFrame(out, index=df.index)


def montar(paths):
    df = indicadores(preparar(paths))
    A = features_arbitro(df)
    df = df.join(A)
    Tm = features_times(df)
    df = df.merge(Tm, left_on="ID", right_index=True, how="left")
    Tb = tabela_antes(df[df["Liga"].notna()])
    df = df.merge(Tb, left_on="ID", right_index=True, how="left")
    df = df.copy()
    df["exp_cart_times"] = (df.casa_cart_jogo_m10 + df.fora_cart_jogo_m10) / 2
    df["exp_falt_times"] = (df.casa_falt_com_m10 + df.fora_falt_com_m10)
    return df


if __name__ == "__main__":
    out = sys.argv[1]
    df = montar(sys.argv[2:])
    keep = ["ID", "Liga", "Temporada", "Temporada_txt", "Data", "Hora", "Status", "Casa", "Fora", "ID Casa", "ID Fora", "Gols Casa", "Gols Fora",
            "arbitro", "cart_casa", "cart_fora", "cart_total", "falt_casa", "falt_fora", "falt_total",
            "arb_cart_m10", "arb_falt_m10", "arb_jogos_antes",
            "casa_cart_rec_m10", "casa_cart_adv_m10", "casa_cart_jogo_m10", "casa_falt_com_m10", "casa_falt_sof_m10",
            "fora_cart_rec_m10", "fora_cart_adv_m10", "fora_cart_jogo_m10", "fora_falt_com_m10", "fora_falt_sof_m10",
            "exp_cart_times", "exp_falt_times"]
    keep += [c for c in df.columns if (c.endswith("_10") or c.endswith("_n10")) and c not in keep]
    keep += [c for c in df.columns if c.startswith(("casa_pos", "fora_pos", "casa_pts", "fora_pts", "casa_jogos", "fora_jogos",
                                                     "casa_restantes", "fora_restantes", "casa_dist", "fora_dist",
                                                     "casa_na_zona", "fora_na_zona", "casa_must", "fora_must", "must_win",
                                                     "casa_sem", "fora_sem"))]
    df[keep].to_csv(out, index=False, encoding="utf-8-sig")
    print(f"{len(df)} jogos -> {out}")
