"""Painel de apostas — servidor local.

Uso (no WSL, dentro da pasta apostas_db):
    python3 app/servidor.py
e abra http://localhost:8765 no navegador.

Lê metodo_cartoes/base_cartoes.sqlite. Na primeira execução calcula as previsões dos métodos
(walk-forward mês a mês: cada mês é previsto só com jogos anteriores) e guarda em app/cache_previsoes.pkl.
Quando a base mudar, o cache é refeito sozinho.
Dependências: só pandas e numpy.
"""
import os, sys, json, math, time, pickle, sqlite3, urllib.parse
from pathlib import Path
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
import numpy as np, pandas as pd

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
DB = os.environ.get("BASE_DB") or os.path.join(RAIZ, "metodo_cartoes", "base_cartoes.sqlite")
CACHE = os.environ.get("CACHE_PREVISOES") or os.path.join(AQUI, "cache_previsoes.pkl")
PORTA = int(os.environ.get("PORTA", "8765"))
VERSAO_MODELO = 3

# ---------------------------------------------------------------- carga
def carregar():
    con = sqlite3.connect(Path(DB).resolve().as_uri() + "?mode=ro", uri=True)
    d = pd.read_sql("select * from jogos", con)
    con.close()
    d["Data"] = d.Data.astype(str).str[:10]
    d = d.sort_values(["Data", "Hora", "ID"]).reset_index(drop=True)
    return d


# ---------------------------------------------------------------- modelos de contagem
def irls_poisson(X, y, it=30):
    b = np.zeros(X.shape[1]); b[0] = math.log(max(y.mean(), 1e-3))
    for _ in range(it):
        eta = np.clip(X @ b, -10, 10); mu = np.exp(eta)
        z = eta + (y - mu) / mu
        A = X.T @ (X * mu[:, None]) + 1e-6 * np.eye(X.shape[1])
        nb = np.linalg.solve(A, X.T @ (mu * z))
        if np.max(np.abs(nb - b)) < 1e-7:
            b = nb; break
        b = nb
    mu = np.exp(np.clip(X @ b, -10, 10))
    alpha = max(((y - mu) ** 2 - mu).sum() / (mu ** 2).sum(), 1e-4)
    return b, alpha


def walk_forward(df, feats, alvo, anos_treino=4, min_treino=800):
    """Prevê cada mês só com jogos anteriores. Devolve mu e alpha por linha."""
    mu = pd.Series(np.nan, index=df.index); al = pd.Series(np.nan, index=df.index)
    ok = df[feats].notna().all(axis=1)
    mes = df.Data.str[:7]
    treino_base = df[ok & df[alvo].notna() & (df.ok == 1)]
    for m in sorted(mes[ok].unique()):
        ini = f"{int(m[:4]) - anos_treino}{m[4:]}"
        tr = treino_base[(treino_base.Data < m + "-01") & (treino_base.Data >= ini + "-01")]
        if len(tr) < min_treino:
            continue
        X = np.c_[np.ones(len(tr)), tr[feats].values.astype(float)]
        b, a = irls_poisson(X, tr[alvo].values.astype(float))
        idx = df.index[ok & (mes == m)]
        Xp = np.c_[np.ones(len(idx)), df.loc[idx, feats].values.astype(float)]
        mu[idx] = np.exp(Xp @ b); al[idx] = a
    return mu, al


def nb_cdf_tab(mu, alpha, kmax=40):
    """Matriz P(X<=k) para k=0..kmax (binomial negativa média mu, var mu+alpha*mu²)."""
    mu = np.asarray(mu, float); r = 1.0 / np.asarray(alpha, float)
    k = np.arange(kmax + 1)[None, :]
    lg = np.vectorize(math.lgamma)
    logp = (lg(k + r[:, None]) - lg(r)[:, None] - lg(k + 1) + r[:, None] * np.log(r[:, None] / (r[:, None] + mu[:, None]))
            + k * np.log(mu[:, None] / (r[:, None] + mu[:, None])))
    return np.cumsum(np.exp(logp), axis=1)


def prob_over_under(mu, alpha, linha):
    """P(over), P(under), P(push) para linha .5 ou inteira."""
    mu = np.asarray(mu, float); linha = np.asarray(linha, float)
    res = np.full((len(mu), 3), np.nan)
    v = ~(np.isnan(mu) | np.isnan(linha))
    if v.sum() == 0:
        return res
    cdf = nb_cdf_tab(mu[v], np.asarray(alpha, float)[v])
    L = linha[v]; fl = np.floor(L).astype(int); inteira = np.isclose(L, fl)
    rows = np.arange(v.sum())
    c_fl = cdf[rows, np.clip(fl, 0, 40)]
    c_fl1 = np.where(fl >= 1, cdf[rows, np.clip(fl - 1, 0, 40)], 0.0)
    p_under = np.where(inteira, c_fl1, c_fl)
    p_push = np.where(inteira, c_fl - c_fl1, 0.0)
    p_over = 1 - p_under - p_push
    res[v] = np.c_[p_over, p_under, p_push]
    return res


def rolling_times(d, col_casa, col_fora, n=10, minp=4):
    """Médias móveis (últimos n jogos, só anteriores) de 'a favor' e 'contra' por time."""
    a = pd.DataFrame({"i": d.index, "Data": d.Data, "team": d.team_casa, "pro": d[col_casa], "contra": d[col_fora], "casa": 1})
    b = pd.DataFrame({"i": d.index, "Data": d.Data, "team": d.team_fora, "pro": d[col_fora], "contra": d[col_casa], "casa": 0})
    L = pd.concat([a, b]).sort_values(["Data", "i"])
    g = L.groupby("team")
    L["pro_m"] = g.pro.transform(lambda s: s.shift().rolling(n, min_periods=minp).mean())
    L["contra_m"] = g.contra.transform(lambda s: s.shift().rolling(n, min_periods=minp).mean())
    L["n"] = g.pro.transform(lambda s: s.notna().astype(float).shift().rolling(n, min_periods=1).sum())
    h = L[L.casa == 1].set_index("i"); w = L[L.casa == 0].set_index("i")
    return h[["pro_m", "contra_m", "n"]], w[["pro_m", "contra_m", "n"]]


def liga_media(d, col, n=300, minp=50):
    s = d[col].where(d.ok == 1)
    return d.assign(_v=s).groupby("Liga")._v.transform(lambda x: x.shift().rolling(n, min_periods=minp).mean()).groupby(d.Liga).ffill()


def odd_justa(p_win, p_lose):
    with np.errstate(divide="ignore", invalid="ignore"):
        return 1 + p_lose / p_win


def calcular_previsoes(d):
    t0 = time.time()
    P = pd.DataFrame({"ID": d.ID})
    # ---------- cartões: árbitro + times + liga (NB walk-forward)
    arb_ok = (d.arb_cart_n10 >= 5) & d.arb_cart_m10.notna()
    x = pd.DataFrame(index=d.index)
    x["l_liga"] = np.log(d.liga_cart_prev)
    x["l_arb"] = np.where(arb_ok, np.log(d.arb_cart_m10.clip(lower=0.5)), x.l_liga)
    x["sem_arb"] = (~arb_ok).astype(float)
    x["l_times"] = np.log(d.exp_cart_times.clip(lower=0.5))
    x["mw1"] = (d.must_win_algum.fillna(0) > 0).astype(float)
    x["mw2"] = (d.must_win_ambos.fillna(0) > 0).astype(float)
    feats = ["l_arb", "sem_arb", "l_times", "l_liga", "mw1", "mw2"]
    tmp = pd.concat([d[["Data", "ok", "cart_total"]], x], axis=1)
    P["cart_mu"], P["cart_alpha"] = walk_forward(tmp, feats, "cart_total")
    print(f"  cartões ok ({time.time() - t0:.0f}s)", flush=True)
    # ---------- escanteios: médias dos times + liga
    h, w = rolling_times(d, "esc_casa", "esc_fora")
    lam_h = (h.pro_m + w.contra_m) / 2; lam_a = (w.pro_m + h.contra_m) / 2
    tot = (lam_h + lam_a).reindex(d.index)
    liga_esc = liga_media(d.assign(esc_total=d.esc_casa + d.esc_fora), "esc_total")
    tmp = pd.DataFrame({"Data": d.Data, "ok": d.ok, "esc_total": d.esc_casa + d.esc_fora,
                        "l_times": np.log(tot.clip(lower=1)), "l_liga": np.log(liga_esc)})
    P["esc_mu"], P["esc_alpha"] = walk_forward(tmp, ["l_times", "l_liga"], "esc_total")
    P["esc_casa_m"] = lam_h.reindex(d.index).values; P["esc_fora_m"] = lam_a.reindex(d.index).values
    print(f"  escanteios ok ({time.time() - t0:.0f}s)", flush=True)
    # ---------- gols: força de ataque/defesa (Poisson)
    h, w = rolling_times(d, "gols_casa", "gols_fora", n=10, minp=4)
    lg_h = liga_media(d, "gols_casa"); lg_a = liga_media(d, "gols_fora")
    base = (lg_h + lg_a) / 2
    k = 5.0
    def enc(m, n, ref):  # encolhe para a média da liga quando há poucos jogos
        return (m.fillna(ref) * n.fillna(0) + ref * k) / (n.fillna(0) + k)
    hh, ww = h.reindex(d.index), w.reindex(d.index)
    att_h = enc(hh.pro_m, hh.n, base) / base; def_a = enc(ww.contra_m, ww.n, base) / base
    att_a = enc(ww.pro_m, ww.n, base) / base; def_h = enc(hh.contra_m, hh.n, base) / base
    P["lam_casa"] = (lg_h * att_h * def_a).values
    P["lam_fora"] = (lg_a * att_a * def_h).values
    print(f"  gols ok ({time.time() - t0:.0f}s)", flush=True)
    return P


def obter_previsoes(d):
    chave = (os.path.getmtime(DB), len(d), VERSAO_MODELO)
    if os.path.exists(CACHE):
        try:
            c = pickle.load(open(CACHE, "rb"))
            if c["chave"] == chave:
                return c["P"]
        except Exception:
            pass
    print("Calculando previsões dos métodos (só na primeira vez, ~1 min)...", flush=True)
    P = calcular_previsoes(d)
    pickle.dump({"chave": chave, "P": P}, open(CACHE, "wb"))
    return P


# ---------------------------------------------------------------- poisson de placares
def matriz_poisson(lh, la, n=7):
    i = np.arange(n + 1)
    ph = np.exp(-lh) * lh ** i / np.array([math.factorial(x) for x in i])
    pa = np.exp(-la) * la ** i / np.array([math.factorial(x) for x in i])
    return np.outer(ph, pa)


# ---------------------------------------------------------------- dados do app
print("Lendo base:", DB, flush=True)
D = carregar()
P = obter_previsoes(D)
D = D.merge(P, on="ID", how="left")
HOJE_BASE = D[D.ok == 1].Data.max()
print(f"Base: {len(D)} jogos, de {D.Data.min()} a {D.Data.max()} (último com resultado: {HOJE_BASE})", flush=True)

GRUPOS = {
    "Jogo": ["Data", "Hora", "Liga", "Temporada", "Casa", "Fora", "gols_casa", "gols_fora", "Status"],
    "Cartões": ["cart_casa", "cart_fora", "cart_total"],
    "Faltas": ["falt_casa", "falt_fora", "falt_total"],
    "Escanteios": ["esc_casa", "esc_fora"],
    "Chutes": ["chutes_casa", "chutes_fora", "sot_casa", "sot_fora"],
    "Árbitro": ["arbitro", "arb_cart_m10", "arb_falt_m10", "arb_jogos_antes"],
    "Médias times (10j)": ["casa_cart_jogo_m10", "fora_cart_jogo_m10", "casa_falt_com_m10", "fora_falt_com_m10", "exp_cart_times"],
    "Tabela": ["casa_pos", "fora_pos", "casa_must_win", "fora_must_win"],
    "Odds Bet365": ["b365_1", "b365_x", "b365_2", "b365_cart_linha", "b365_cart_over_fech", "b365_cart_under_fech", "b365_esc_linha", "b365_esc_over_fech", "b365_esc_under_fech"],
}
ROTULO = {"gols_casa": "Gols C", "gols_fora": "Gols F", "cart_casa": "Cart C", "cart_fora": "Cart F", "cart_total": "Cart T",
          "falt_casa": "Falt C", "falt_fora": "Falt F", "falt_total": "Falt T", "esc_casa": "Esc C", "esc_fora": "Esc F",
          "chutes_casa": "Chutes C", "chutes_fora": "Chutes F", "sot_casa": "No gol C", "sot_fora": "No gol F",
          "arbitro": "Árbitro", "arb_cart_m10": "Árb cart m10", "arb_falt_m10": "Árb falt m10", "arb_jogos_antes": "Árb jogos",
          "casa_cart_jogo_m10": "Cart jogos C m10", "fora_cart_jogo_m10": "Cart jogos F m10", "casa_falt_com_m10": "Falt C m10",
          "fora_falt_com_m10": "Falt F m10", "exp_cart_times": "Cart esp. times", "casa_pos": "Pos C", "fora_pos": "Pos F",
          "casa_must_win": "Must win C", "fora_must_win": "Must win F", "b365_1": "B365 1", "b365_x": "B365 X", "b365_2": "B365 2",
          "b365_cart_linha": "Linha cart", "b365_cart_over_fech": "Over cart", "b365_cart_under_fech": "Under cart",
          "b365_esc_linha": "Linha esc", "b365_esc_over_fech": "Over esc", "b365_esc_under_fech": "Under esc"}

METODOS = {
    "cartoes": {"nome": "Cartões — árbitro + times", "desc": "Binomial negativa com média do árbitro (10j), média dos times (10j), média da liga e must win. Vermelho = 2.",
                "mu": "cart_mu", "alpha": "cart_alpha", "real": "cart_total", "linha": "b365_cart_linha",
                "over": "b365_cart_over_fech", "under": "b365_cart_under_fech", "tipo": "ou", "unidade": "cartões"},
    "escanteios": {"nome": "Escanteios — médias dos times", "desc": "Binomial negativa com escanteios a favor/contra dos times (10j) e média da liga.",
                   "mu": "esc_mu", "alpha": "esc_alpha", "real": None, "linha": "b365_esc_linha",
                   "over": "b365_esc_over_fech", "under": "b365_esc_under_fech", "tipo": "ou", "unidade": "escanteios"},
    "1x2": {"nome": "1X2 — Poisson de gols", "desc": "Placar por Poisson com força de ataque/defesa (10j) e média da liga; aposta no lado de maior vantagem.",
            "tipo": "1x2"},
}
D["esc_total_real"] = D.esc_casa + D.esc_fora
METODOS["escanteios"]["real"] = "esc_total_real"


def limpo(v):
    if v is None:
        return None
    if isinstance(v, (float, np.floating)):
        return None if (math.isnan(v) or math.isinf(v)) else round(float(v), 4)
    if isinstance(v, (np.integer,)):
        return int(v)
    return v


def registros(df, cols):
    return [{c: limpo(v) for c, v in zip(cols, row)} for row in df[cols].itertuples(index=False, name=None)]


def janela(q):
    fim = q.get("fim") or HOJE_BASE
    periodo = q.get("periodo", "7d")
    f = pd.Timestamp(fim)
    ini = {"1d": f, "7d": f - pd.Timedelta(days=6), "30d": f - pd.Timedelta(days=29)}.get(periodo)
    inicio = q.get("inicio") if periodo == "custom" else ("2000-01-01" if periodo == "tudo" else ini.strftime("%Y-%m-%d"))
    return inicio, fim


def api_meta(q):
    ligas = D.groupby("Liga").agg(n=("ID", "size"), temporadas=("Temporada", lambda s: sorted({int(x) for x in s.dropna()}, reverse=True))).reset_index()
    return {"ligas": registros(ligas.sort_values("n", ascending=False), ["Liga", "n", "temporadas"]), "grupos": GRUPOS, "rotulos": ROTULO,
            "data_min": D.Data.min(), "data_max": D.Data.max(), "ultimo_resultado": HOJE_BASE,
            "metodos": {k: {"nome": v["nome"], "desc": v["desc"], "tipo": v["tipo"]} for k, v in METODOS.items()}}


def api_base(q):
    df = D
    if q.get("liga"):
        df = df[df.Liga == q["liga"]]
    if q.get("temporada"):
        df = df[df.Temporada == int(q["temporada"])]
    if q.get("busca"):
        s = q["busca"].lower()
        df = df[df.Casa.str.lower().str.contains(s, regex=False) | df.Fora.str.lower().str.contains(s, regex=False)]
    grupos = [g for g in (q.get("grupos") or "Jogo,Cartões,Escanteios,Odds Bet365").split(",") if g in GRUPOS]
    cols = [c for g in grupos for c in GRUPOS[g] if c in df.columns]
    if "Jogo" not in grupos:
        cols = ["Data", "Casa", "Fora"] + cols
    asc = q.get("ordem", "desc") == "asc"
    df = df.sort_values(["Data", "Hora"], ascending=asc)
    pag = int(q.get("pag", 1)); tam = int(q.get("tam", 50))
    df = df.copy()
    df.loc[df.ok != 1, ["gols_casa", "gols_fora"]] = np.nan
    resumo = {}
    for c in ("gols_casa", "cart_total", "falt_total", "esc_total_real"):
        if c in df:
            resumo[c] = limpo(df[c].mean())
    resumo["gols_total"] = limpo((df.gols_casa + df.gols_fora).mean())
    return {"total": len(df), "pag": pag, "colunas": cols, "linhas": registros(df.iloc[(pag - 1) * tam: pag * tam], cols), "medias": resumo}


def base_csv(q):
    q = dict(q); q["pag"] = 1; q["tam"] = 10 ** 9
    r = api_base(q)
    return pd.DataFrame(r["linhas"], columns=r["colunas"]).to_csv(index=False).encode("utf-8-sig")


def api_metodo(q):
    m = METODOS[q.get("metodo", "cartoes")]
    inicio, fim = janela(q)
    edge_min = float(q.get("edge", 5)) / 100
    lado_f = q.get("lado", "ambos")
    odd_min, odd_max = float(q.get("odd_min", 1.0)), float(q.get("odd_max", 100))
    df = D[(D.Data >= inicio) & (D.Data <= fim)]
    futuros = D[(D.ok == 0) & (D.Data > HOJE_BASE)]
    if q.get("liga"):
        df = df[df.Liga == q["liga"]]; futuros = futuros[futuros.Liga == q["liga"]]
    if m["tipo"] == "ou":
        df = df[df[m["mu"]].notna() & df[m["linha"]].notna() & df[m["over"]].notna() & (df.ok == 1)].copy()
        pr = prob_over_under(df[m["mu"]].values, df[m["alpha"]].values, df[m["linha"]].values)
        df["p_over"], df["p_under"], df["p_push"] = pr[:, 0], pr[:, 1], pr[:, 2]
        df["justa_over"] = odd_justa(df.p_over, df.p_under); df["justa_under"] = odd_justa(df.p_under, df.p_over)
        df["casa_over"], df["casa_under"] = df[m["over"]], df[m["under"]]
        df["ev_over"] = df.p_over * (df.casa_over - 1) - df.p_under
        df["ev_under"] = df.p_under * (df.casa_under - 1) - df.p_over
        if lado_f == "over":
            df["ev_under"] = -9
        if lado_f == "under":
            df["ev_over"] = -9
        df["entrada"] = np.where(df.ev_over >= df.ev_under, "Over", "Under")
        df["ev"] = df[["ev_over", "ev_under"]].max(axis=1)
        df["odd"] = np.where(df.entrada == "Over", df.casa_over, df.casa_under)
        df["justa"] = np.where(df.entrada == "Over", df.justa_over, df.justa_under)
        real, L = df[m["real"]], df[m["linha"]]
        ganhou = np.where(df.entrada == "Over", real > L, real < L)
        push = np.isclose(real, L)
        df["aposta"] = (df.ev >= edge_min) & (df.odd >= odd_min) & (df.odd <= odd_max) & real.notna()
        df["resultado"] = np.where(~df.aposta, "", np.where(push, "push", np.where(ganhou, "green", "red")))
        df["lucro"] = np.where(df.resultado == "green", df.odd - 1, np.where(df.resultado == "red", -1.0, 0.0))
        df["real"] = real; df["linha"] = L; df["mu"] = df[m["mu"]]
        cols = ["ID", "Data", "Hora", "Liga", "Casa", "Fora", "arbitro", "mu", "linha", "p_over", "justa_over", "justa_under",
                "casa_over", "casa_under", "entrada", "justa", "odd", "ev", "aposta", "real", "resultado", "lucro"]
        fu = futuros[futuros[m["mu"]].notna()].copy()
        prox = []
        for r in fu.itertuples():
            mu, al = getattr(r, m["mu"]), getattr(r, m["alpha"])
            linhas = {}
            for Lx in ([2.5, 3.5, 4.5, 5.5, 6.5] if m["unidade"] == "cartões" else [7.5, 8.5, 9.5, 10.5, 11.5]):
                po, pu, pp = prob_over_under([mu], [al], [Lx])[0]
                linhas[str(Lx)] = {"p_over": limpo(po), "justa_over": limpo(odd_justa(po, pu)), "justa_under": limpo(odd_justa(pu, po))}
            prox.append({"ID": int(r.ID), "Data": r.Data, "Hora": r.Hora, "Liga": r.Liga, "Casa": r.Casa, "Fora": r.Fora,
                         "arbitro": r.arbitro if isinstance(r.arbitro, str) else None, "mu": limpo(mu), "linhas": linhas})
    else:
        df = df[df.lam_casa.notna() & df.b365_1.notna() & (df.ok == 1)].copy()
        p1, px, p2 = [], [], []
        for lh, la in zip(df.lam_casa, df.lam_fora):
            M = matriz_poisson(lh, la, 10)
            p1.append(np.tril(M, -1).sum()); px.append(np.trace(M)); p2.append(np.triu(M, 1).sum())
        df["p1"], df["px"], df["p2"] = p1, px, p2
        evs = np.c_[df.p1 * df.b365_1 - 1, df.px * df.b365_x - 1, df.p2 * df.b365_2 - 1]
        lados = np.array(["1", "X", "2"])
        mask = {"ambos": [1, 1, 1], "over": [1, 0, 1], "under": [0, 1, 0]}.get(lado_f, [1, 1, 1])
        evs = np.where(np.array(mask)[None, :] == 1, evs, -9)
        k = evs.argmax(axis=1)
        df["entrada"] = lados[k]; df["ev"] = evs.max(axis=1)
        df["odd"] = np.choose(k, [df.b365_1.values, df.b365_x.values, df.b365_2.values])
        pk = np.choose(k, [df.p1.values, df.px.values, df.p2.values]); df["justa"] = 1 / pk
        res = np.where(df.gols_casa > df.gols_fora, "1", np.where(df.gols_casa == df.gols_fora, "X", "2"))
        df["aposta"] = (df.ev >= edge_min) & (df.odd >= odd_min) & (df.odd <= odd_max) & df.gols_casa.notna()
        df["resultado"] = np.where(~df.aposta, "", np.where(res == df.entrada, "green", "red"))
        df["lucro"] = np.where(df.resultado == "green", df.odd - 1, np.where(df.resultado == "red", -1.0, 0.0))
        df["placar"] = df.gols_casa.astype("Int64").astype(str) + "-" + df.gols_fora.astype("Int64").astype(str)
        df["justa_1"], df["justa_x"], df["justa_2"] = 1 / df.p1, 1 / df.px, 1 / df.p2
        cols = ["ID", "Data", "Hora", "Liga", "Casa", "Fora", "lam_casa", "lam_fora", "justa_1", "justa_x", "justa_2",
                "b365_1", "b365_x", "b365_2", "entrada", "justa", "odd", "ev", "aposta", "placar", "resultado", "lucro"]
        fu = futuros[futuros.lam_casa.notna()]
        prox = []
        for r in fu.itertuples():
            M = matriz_poisson(r.lam_casa, r.lam_fora, 10)
            q1, qx, q2 = np.tril(M, -1).sum(), np.trace(M), np.triu(M, 1).sum()
            prox.append({"ID": int(r.ID), "Data": r.Data, "Hora": r.Hora, "Liga": r.Liga, "Casa": r.Casa, "Fora": r.Fora,
                         "lam_casa": limpo(r.lam_casa), "lam_fora": limpo(r.lam_fora),
                         "justa_1": limpo(1 / q1), "justa_x": limpo(1 / qx), "justa_2": limpo(1 / q2)})
    ap = df[df.aposta].sort_values(["Data", "Hora"])
    dia = ap.groupby("Data").lucro.sum().cumsum()
    resumo = {"jogos": len(df), "entradas": len(ap), "green": int((ap.resultado == "green").sum()), "red": int((ap.resultado == "red").sum()),
              "push": int((ap.resultado == "push").sum()), "unidades": limpo(ap.lucro.sum()),
              "roi": limpo(ap.lucro.sum() / len(ap) * 100) if len(ap) else None, "odd_media": limpo(ap.odd.mean()),
              "ev_medio": limpo(ap.ev.mean() * 100) if len(ap) else None}
    ligas = ap.groupby("Liga").agg(n=("lucro", "size"), green=("resultado", lambda s: (s == "green").sum()), lucro=("lucro", "sum")).reset_index()
    ligas["roi"] = ligas.lucro / ligas.n * 100
    seq, mx, mn, cur = ap.resultado.tolist(), 0, 0, 0
    for s_ in seq:
        if s_ == "push":
            continue
        cur = (cur + 1 if cur > 0 else 1) if s_ == "green" else (cur - 1 if cur < 0 else -1)
        mx, mn = max(mx, cur), min(mn, cur)
    resumo["seq_green"], resumo["seq_red"] = mx, -mn
    so = q.get("so_entradas", "1") == "1"
    tab = (ap if so else df).sort_values(["Data", "Hora"], ascending=False).head(1500)
    return {"inicio": inicio if inicio > "2001" else (df.Data.min() if len(df) else None), "fim": fim, "metodo": METODOS[q.get("metodo", "cartoes")]["nome"],
            "resumo": resumo, "curva": [{"Data": k_, "u": limpo(v)} for k_, v in dia.items()],
            "ligas": registros(ligas.sort_values("n", ascending=False), ["Liga", "n", "green", "lucro", "roi"]),
            "colunas": cols, "linhas": registros(tab, cols), "proximos": prox[:400], "tipo": m["tipo"]}


def api_jogos(q):
    df = D[D.Data == q.get("data", HOJE_BASE)]
    if q.get("liga"):
        df = df[df.Liga == q["liga"]]
    df = df[df.lam_casa.notna()]
    return {"jogos": registros(df.sort_values(["Liga", "Hora"]), ["ID", "Data", "Hora", "Liga", "Casa", "Fora", "gols_casa", "gols_fora"])}


def api_poisson(q):
    info = {}
    if q.get("id"):
        r = D[D.ID == int(q["id"])].iloc[0]
        lh, la = float(r.lam_casa), float(r.lam_fora)
        info = {"Casa": r.Casa, "Fora": r.Fora, "Liga": r.Liga, "Data": r.Data, "Hora": r.Hora,
                "placar": None if pd.isna(r.gols_casa) else f"{int(r.gols_casa)}-{int(r.gols_fora)}",
                "odds": {"1": limpo(r.b365_1), "X": limpo(r.b365_x), "2": limpo(r.b365_2)}}
        if q.get("lh"):
            lh, la = float(q["lh"]), float(q["la"])
    else:
        lh, la = float(q.get("lh", 1.4)), float(q.get("la", 1.1))
    n = 6
    M = matriz_poisson(lh, la, 10)
    p1, px, p2 = np.tril(M, -1).sum(), np.trace(M), np.triu(M, 1).sum()
    tot = {}
    for L in (0.5, 1.5, 2.5, 3.5, 4.5):
        po = sum(M[i, j] for i in range(11) for j in range(11) if i + j > L)
        tot[str(L)] = {"over": limpo(po), "under": limpo(1 - po)}
    btts = 1 - M[0, :].sum() - M[:, 0].sum() + M[0, 0]
    top = sorted(((M[i, j], f"{i}-{j}") for i in range(11) for j in range(11)), reverse=True)[:6]
    return {"lh": lh, "la": la, "matriz": [[limpo(M[i, j]) for j in range(n + 1)] for i in range(n + 1)],
            "p": {"1": limpo(p1), "X": limpo(px), "2": limpo(p2)}, "dupla": {"1X": limpo(p1 + px), "12": limpo(p1 + p2), "X2": limpo(px + p2)},
            "gols": tot, "btts": limpo(btts), "top": [{"placar": s, "p": limpo(p)} for p, s in top],
            "limpo": {"casa": limpo(M[:, 0].sum()), "fora": limpo(M[0, :].sum())}, "info": info}


ROTAS = {"/api/meta": api_meta, "/api/base": api_base, "/api/metodo": api_metodo, "/api/jogos": api_jogos, "/api/poisson": api_poisson}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype):
        self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        try:
            if u.path in ROTAS:
                return self._send(200, json.dumps(ROTAS[u.path](q), ensure_ascii=False).encode(), "application/json; charset=utf-8")
            if u.path == "/api/base.csv":
                return self._send(200, base_csv(q), "text/csv; charset=utf-8")
            if u.path == "/chart.umd.js":
                return self._send(200, open(os.path.join(AQUI, "chart.umd.js"), "rb").read(), "application/javascript")
            if u.path in ("/", "/index.html"):
                return self._send(200, open(os.path.join(AQUI, "index.html"), "rb").read(), "text/html; charset=utf-8")
            self._send(404, b"nao encontrado", "text/plain")
        except Exception as e:
            import traceback; traceback.print_exc()
            self._send(500, json.dumps({"erro": str(e)}).encode(), "application/json")


if __name__ == "__main__":
    print(f"\nPainel pronto: abra http://localhost:{PORTA} no navegador  (Ctrl+C para parar)\n", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORTA), H).serve_forever()
