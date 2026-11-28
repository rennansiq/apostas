"""Corrige a contagem de cartões da base para a regra da Bet365 (amarelo = 1, vermelho = 2).

A base antiga somava amarelos + vermelhos (vermelho = 1). Aqui:
  - jogos FootyStats: usa "Total Cartões Casa/Fora" do CSV, que já segue a regra da casa
    (vermelho direto = 2; segundo amarelo + vermelho = 3 no jogador). Quando falta ou é
    incoerente, usa amarelos + 2 x vermelhos.
  - jogos só da The Stats API: amarelos + 2 x vermelhos (complementos.sqlite).
Depois refaz todas as colunas derivadas de cartões com a mesma lógica de e_feat.py.

Uso (WSL):
    python3 metodo_cartoes/scripts/g_vermelho2.py <base_entrada.sqlite> <base_saida.sqlite>
A entrada é só lida. Grave a saída no disco do WSL (~/apostas_db): SQLite em /mnt/c dá I/O error.
"""
import sys, os, glob, json, sqlite3, importlib.util
import numpy as np, pandas as pd

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(os.path.dirname(AQUI))
spec = importlib.util.spec_from_file_location("f", os.path.join(AQUI, "features_jogo.py"))
f = importlib.util.module_from_spec(spec); spec.loader.exec_module(f)
tag = f.tag


def ler_csvs():
    paths = sorted(glob.glob(os.path.join(RAIZ, "metodo_cartoes", "datafootball", "*.csv")))
    fs = pd.concat([f.ler_footystats(p) for p in paths], ignore_index=True)
    fs["ID"] = pd.to_numeric(fs.ID, errors="coerce")
    return fs.drop_duplicates("ID")


def cartoes_footystats(fs):
    cols = ["ID", "Amarelos Casa", "Amarelos Fora", "Vermelhos Casa", "Vermelhos Fora", "Total Cartões Casa", "Total Cartões Fora"]
    fs = fs[cols].apply(pd.to_numeric, errors="coerce").set_index("ID")
    out = pd.DataFrame(index=fs.index)
    for lado in ("Casa", "Fora"):
        y, r, t = fs[f"Amarelos {lado}"], fs[f"Vermelhos {lado}"].clip(lower=0).fillna(0), fs[f"Total Cartões {lado}"]
        y = y.where(y >= 0)
        coerente = t.notna() & (t >= y + r) & (t <= y + 2 * r)
        out[lado.lower()] = np.where(coerente, t, y + 2 * r)
        out[f"fonte_{lado.lower()}"] = np.where(coerente, "total", "y+2r")
    return out


def cartoes_api():
    c = sqlite3.connect(f"file:{os.path.join(RAIZ, 'coletores', 'statsapi', 'complementos.sqlite')}?mode=ro", uri=True)
    rows = {}
    for mid, raw in c.execute("select match_id, raw from match_stats where http=200"):
        ov = (((json.loads(raw) or {}).get("data") or {}).get("overview") or {})
        try:
            y, r = ov["yellow_cards"]["all"], ov["red_cards"]["all"]
            rows[mid] = {"casa": (y["home"] or 0) + 2 * (r["home"] or 0), "fora": (y["away"] or 0) + 2 * (r["away"] or 0)}
        except Exception:
            pass
    return pd.DataFrame.from_dict(rows, orient="index")


def features_cartoes(D):
    """Refaz as colunas de cartões como em e_feat.py. Devolve DataFrame com o mesmo índice de D."""
    D = D.copy()
    for L in f.LINHAS_CART:
        D[f"cart_over{tag(L)}"] = (D.cart_total > L).astype(float).where(D.cart_total.notna())
    sh = lambda s, n=10, m=5: s.shift().rolling(n, min_periods=m).mean()
    C = D[D.ok].copy()
    C["liga_cart_prev"] = C.groupby("Liga").cart_total.transform(lambda s: s.shift().rolling(300, min_periods=50).mean())
    C["cart_exc"] = C.cart_total - C.liga_cart_prev
    R = C[C.arbitro.notna()].copy(); g = R.groupby("arbitro"); out = {}
    out["arb_cart_m10"] = g.cart_total.transform(sh)
    out["arb_cart_n10"] = g.cart_total.transform(lambda s: s.notna().astype(float).shift().rolling(10, min_periods=1).sum())
    out["arb_cart_exc_m10"] = g.cart_exc.transform(sh)
    out["arb_cart_m10_liga"] = R.groupby(["arbitro", "Liga"]).cart_total.transform(lambda s: sh(s, 10, 3))
    for L in f.LINHAS_CART:
        out[f"arb_cart_over{tag(L)}_10"] = g[f"cart_over{tag(L)}"].transform(lambda s: s.shift().rolling(10, min_periods=5).sum())
    RA = pd.DataFrame(out, index=R.index)
    fut = D.index[~D.ok & D.arbitro.notna()]
    if len(fut):
        agg = R.groupby("arbitro").tail(10).groupby("arbitro").agg(arb_cart_m10=("cart_total", "mean"), arb_cart_exc_m10=("cart_exc", "mean"))
        RA = pd.concat([RA, D.loc[fut, ["arbitro"]].join(agg, on="arbitro").drop(columns="arbitro")])
    novo = pd.DataFrame(index=D.index).join(RA)
    novo["liga_cart_prev"] = C.liga_cart_prev
    novo["liga_cart_prev"] = novo.groupby(D.Liga).liga_cart_prev.ffill()
    novo["arb_cart_esperado"] = novo.liga_cart_prev + novo.arb_cart_exc_m10
    tf = D[["ID", "Data", "ok", "team_casa", "team_fora", "cart_casa", "cart_fora", "cart_total", "falt_casa", "falt_fora"]].copy()
    tf.columns = ["ID", "Data", "ok", "ID Casa", "ID Fora", "cart_casa", "cart_fora", "cart_total", "falt_casa", "falt_fora"]
    TM = f.features_times(tf)
    TM = TM[[c for c in TM.columns if "cart" in c]]
    novo = novo.join(D[["ID"]].join(TM, on="ID").drop(columns="ID"))
    novo["exp_cart_times"] = (novo.casa_cart_jogo_m10 + novo.fora_cart_jogo_m10) / 2
    for L in f.LINHAS_CART:
        novo[f"cart_over{tag(L)}"] = D[f"cart_over{tag(L)}"]
    return novo


COLS_U = ["ID", "Liga", "Data", "Hora", "ok", "team_casa", "team_fora", "cart_casa", "cart_fora", "falt_casa", "falt_fora", "arbitro"]


def jogos_extras(fs, ids_base):
    """Jogos dos CSVs fora da base (outras ligas, 2017-2020). As médias móveis de árbitro e times
    da base original foram calculadas com eles, então entram no cálculo e saem no fim."""
    X = fs[~fs.ID.isin(ids_base)]
    n = lambda c: pd.to_numeric(X[c], errors="coerce")
    neg = lambda c: n(c).where(n(c) >= 0)
    return pd.DataFrame({"ID": X.ID, "Liga": X.Liga, "Data": pd.to_datetime(X.Data), "Hora": X.Hora, "ok": X.Status.eq("complete"),
                         "team_casa": "fs" + n("ID Casa").astype("Int64").astype(str), "team_fora": "fs" + n("ID Fora").astype("Int64").astype(str),
                         "cart_casa": neg("Amarelos Casa") + neg("Vermelhos Casa").fillna(0), "cart_fora": neg("Amarelos Fora") + neg("Vermelhos Fora").fillna(0),
                         "falt_casa": n("Faltas Casa").where(n("Faltas Casa") > 0), "falt_fora": n("Faltas Fora").where(n("Faltas Fora") > 0),
                         "arbitro": ("fs" + n("ID Árbitro").astype("Int64").astype(str)).where(n("ID Árbitro") > 0)})


def features_base(D, E):
    """Calcula as features no universo base + extras e devolve só as linhas da base, no índice de D."""
    U = pd.concat([D[COLS_U], E[COLS_U]], ignore_index=True)
    U["cart_total"] = U.cart_casa + U.cart_fora
    U = U.sort_values(["Data", "Hora", "ID"]).reset_index(drop=True)
    V = features_cartoes(U)
    V.index = U.ID.values
    V = V.loc[D.ID.values]
    V.index = D.index
    return V


def ler(db):
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    D = pd.read_sql("select * from jogos", con); con.close()
    D["Data"] = pd.to_datetime(D.Data)
    D["ok"] = D.ok.astype(bool)
    return D.sort_values(["Data", "Hora", "ID"]).reset_index(drop=True)


def comparar(a, b, cols):
    ruins = {}
    for c in cols:
        x, y = a[c].astype(float), b[c].astype(float)
        dif = ~((x - y).abs().lt(1e-9) | (x.isna() & y.isna()))
        if dif.any():
            ruins[c] = int(dif.sum())
    return ruins


if __name__ == "__main__":
    ent, sai = sys.argv[1], sys.argv[2]
    D = ler(ent)
    csv_ = ler_csvs()
    E = jogos_extras(csv_, set(D.ID))
    # 1) validação: com a contagem antiga, o script tem de reproduzir as colunas guardadas
    velho = features_base(D, E)
    ruins = comparar(velho, D, velho.columns)
    print("colunas de cartões refeitas:", len(velho.columns), "| jogos extras:", len(E),
          "| divergências com a contagem antiga:", ruins or "nenhuma")
    # 2) nova contagem
    fs, api = cartoes_footystats(csv_), cartoes_api()
    e = E.ID.isin(fs.index)
    E.loc[e, "cart_casa"] = E.loc[e, "cart_casa"].where(E.loc[e, "cart_casa"].isna(), E.loc[e, "ID"].map(fs.casa))
    E.loc[e, "cart_fora"] = E.loc[e, "cart_fora"].where(E.loc[e, "cart_fora"].isna(), E.loc[e, "ID"].map(fs.fora))
    novo_c, novo_f = D.cart_casa.copy(), D.cart_fora.copy()
    m = D.fonte.eq("footystats") & D.ID.isin(fs.index)
    novo_c[m] = D.loc[m, "ID"].map(fs.casa).values; novo_f[m] = D.loc[m, "ID"].map(fs.fora).values
    a = D.fonte.eq("api") & D.api_id.isin(api.index)
    novo_c[a] = D.loc[a, "api_id"].map(api.casa).values; novo_f[a] = D.loc[a, "api_id"].map(api.fora).values
    # só troca onde a base já tinha cartões (mantém os buracos como estavam)
    novo_c = novo_c.where(D.cart_casa.notna()); novo_f = novo_f.where(D.cart_fora.notna())
    print("jogos alterados:", int(((novo_c + novo_f) != D.cart_total).sum()), "de", int(D.cart_total.notna().sum()),
          "| sem fonte de vermelho:", int((D.cart_total.notna() & ~m & ~a).sum()))
    D["cart_casa"], D["cart_fora"] = novo_c, novo_f
    D["cart_total"] = D.cart_casa + D.cart_fora
    novo = features_base(D, E)
    for c in novo.columns:
        D[c] = novo[c]
    D["Data"] = D.Data.dt.strftime("%Y-%m-%d")
    D["ok"] = D.ok.astype(int)
    if os.path.exists(sai):
        os.remove(sai)
    con = sqlite3.connect(sai)
    D.to_sql("jogos", con, index=False)
    con.execute("create index i on jogos(Data)"); con.commit(); con.close()
    print("gravado", sai, D.shape)
