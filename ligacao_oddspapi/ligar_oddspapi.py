"""Liga os jogos da OddsPapi (futebol) às estatísticas (CSVs FootyStats + jogos só-API da base_cartoes).

Só lê as fontes; grava apenas nesta pasta. Rodar no Windows ou no WSL:
    python ligar_oddspapi.py

Como liga (a OddsPapi não traz placar nem ID comum com a FootyStats):
  - Hora FootyStats/base está em UTC-3; a da OddsPapi em UTC.
  - Passo 1: dois times parecidos e início a até 30 min (ou nomes quase iguais a até 36 h).
  - Passos 2 e 3: nas duplas de liga aprendidas no passo 1, mesmo horário e um time reconhecido,
    usando também os apelidos aprendidos. Confiança "media"; passo 3 = o outro time tem nome bem diferente.
  - Cada jogo de cada lado é usado uma vez só. Marcadores de reserva, base e feminino têm de bater.

Saídas:
  ligacao.csv       um jogo por linha: fixtureId, ID da estatística, confiança, resultado e estatísticas
  mapa_ligas.csv    dupla (país, liga da OddsPapi) -> liga da estatística, com contagem e cobertura
  apelidos.csv      nomes de times aprendidos
"""
import csv, glob, gzip, os, re, sqlite3, sys, unicodedata
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from functools import lru_cache
import pandas as pd

csv.field_size_limit(10**8)
AQUI = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(AQUI)
FUSO_H = 3  # FootyStats = UTC-3
GEN = {"fc","cf","sc","ac","afc","cd","ec","se","sv","ca","fk","sk","cr","club","de","do","da","the","ud","sd","fbc","esporte","clube","futebol","football","calcio","ssc","as","us","ss"}


def norm_txt(s, br=False):
    s = str(s)
    if br: s = re.sub(r"\s[A-Z]{2}$", "", s)  # "Santos FC SP" -> "Santos FC"
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9 ]", " ", s)


def toks(s):
    return tuple(sorted(w for w in s.split() if w not in GEN and len(w) > 1))


def marcador(s):
    """Reserva/base/feminino no nome do time."""
    m = re.search(r"\b(u\s?\d\d|ii|iii|b|c|reserves?|women|w|feminino|fem|youth|sub\s?\d\d)\b", s)
    return re.sub(r"\s", "", m.group(1)) if m else ""


@lru_cache(maxsize=2_000_000)
def sim(a, b):
    ta, tb = set(toks(a)), set(toks(b))
    if not ta or not tb: return SequenceMatcher(None, a, b).ratio()
    if marcador(a) != marcador(b): return 0.0
    r = SequenceMatcher(None, " ".join(sorted(ta)), " ".join(sorted(tb))).ratio()
    com = ta & tb
    cont = len(com) / min(len(ta), len(tb))
    if cont == 1 and max(len(w) for w in com) >= 4: return max(r, 0.9)
    return max(r, cont * 0.8)


LIGA_RUIM = re.compile(r"simulated|srl|reserves|\bu\s?\d\d\b|youth|friendl|ncaa|esoccer|cyber", re.I)
FEM = re.compile(r"women|femin|damallsvenskan|toppserien|nwsl", re.I)


def ler_footystats():
    keep = ["ID","Liga","Data","Hora","Status","Casa","Fora","Gols Casa","Gols Fora","Escanteios Casa","Escanteios Fora","Amarelos Casa","Amarelos Fora",
            "Vermelhos Casa","Vermelhos Fora","Total Cartões Casa","Total Cartões Fora","Faltas Casa","Faltas Fora","Total Chutes Casa","Total Chutes Fora",
            "Chutes no Gol Casa","Chutes no Gol Fora","ID Árbitro","Odd 1","Odd X","Odd 2"]
    rows = {}
    for f in sorted(glob.glob(os.path.join(BASE, "metodo_cartoes", "datafootball", "*.csv"))):
        with open(f, encoding="utf-8-sig", newline="") as fh:
            r = csv.reader(fh); h = next(r); n = len(h); ig, ifo, iD = h.index("Gols Casa"), h.index("Gols Fora"), h.index("Data")
            for x in r:
                if x[iD] < "2026-01-01": continue
                if len(x) != n:  # minutos de gol com vírgula sem aspas
                    try: a, b = max(int(x[ig]), 1), max(int(x[ifo]), 1)
                    except ValueError: continue
                    w = {"Momentos Gols Casa": a, "Momentos Gols Fora": b, "homeGoals_timings": a, "awayGoals_timings": b}
                    out, p = [], 0
                    for col in h:
                        k = w.get(col, 1); out.append(",".join(x[p:p + k])); p += k
                    if p != len(x): continue
                    x = out
                rec = dict(zip(h, x)); rows[rec["ID"]] = [rec[k] for k in keep]
    d = pd.DataFrame(list(rows.values()), columns=keep)
    d = d[d.Status == "complete"].copy()
    for c in keep[7:]:
        d[c] = pd.to_numeric(d[c], errors="coerce")
        if c not in ("Odd 1", "Odd X", "Odd 2"): d[c] = d[c].where(d[c] >= 0)
    d["ID Árbitro"] = d["ID Árbitro"].where(d["ID Árbitro"] > 0)
    # regra Bet365: "Total Cartões" da FootyStats; se faltar ou incoerente, amarelo + 2 x vermelho (ver g_vermelho2.py)
    for lado in ("Casa", "Fora"):
        y, v, t = d[f"Amarelos {lado}"], d[f"Vermelhos {lado}"].fillna(0), d[f"Total Cartões {lado}"]
        ok = t.notna() & y.notna() & (t >= y + v) & (t <= y + 2 * v)  # mesma regra de cartoes_footystats
        d[f"cart_{lado.lower()}"] = t.where(ok, y + 2 * v)
    t = pd.DataFrame({
        "stat_id": d.ID.astype(str), "fonte_stat": "footystats", "liga_stat": d.Liga, "data_stat": d.Data, "hora_stat": d.Hora,
        "casa_stat": d.Casa, "fora_stat": d.Fora, "gols_casa": d["Gols Casa"], "gols_fora": d["Gols Fora"],
        "esc_casa": d["Escanteios Casa"], "esc_fora": d["Escanteios Fora"], "cart_casa": d.cart_casa, "cart_fora": d.cart_fora,
        "amarelos_casa": d["Amarelos Casa"], "amarelos_fora": d["Amarelos Fora"], "vermelhos_casa": d["Vermelhos Casa"], "vermelhos_fora": d["Vermelhos Fora"],
        "falt_casa": d["Faltas Casa"], "falt_fora": d["Faltas Fora"], "chutes_casa": d["Total Chutes Casa"], "chutes_fora": d["Total Chutes Fora"],
        "sot_casa": d["Chutes no Gol Casa"], "sot_fora": d["Chutes no Gol Fora"], "arbitro": d["ID Árbitro"].map(lambda v: f"fs{int(v)}" if pd.notna(v) else None),
    })
    return t


def ler_base_api():
    c = sqlite3.connect(f"file:{os.path.join(BASE,'metodo_cartoes','base_cartoes.sqlite')}?mode=ro&immutable=1", uri=True)
    d = pd.read_sql("""select ID,Liga,Data,Hora,Casa,Fora,gols_casa,gols_fora,esc_casa,esc_fora,cart_casa,cart_fora,falt_casa,falt_fora,
                       chutes_casa,chutes_fora,sot_casa,sot_fora,arbitro from jogos where fonte='api' and Data>='2026-01-01' and Status='complete'""", c)
    d = d.rename(columns={"ID": "stat_id", "Liga": "liga_stat", "Data": "data_stat", "Hora": "hora_stat", "Casa": "casa_stat", "Fora": "fora_stat"})
    d["stat_id"] = d.stat_id.astype(str); d["fonte_stat"] = "base_api"
    return d


def main():
    D = os.path.join(BASE, "coletores", "oddspapi", "oddspapi_coleta", "futebol")
    J = pd.concat([pd.read_csv(p, usecols=["fixtureId","liga","pais","casa","fora","inicio","inicio_real","fim_real"])
                   for p in glob.glob(D + "/*_jogos.csv.gz")]).drop_duplicates("fixtureId")
    print("jogos OddsPapi listados", len(J))
    T = pd.concat([ler_footystats(), ler_base_api()], ignore_index=True)
    T["t"] = pd.to_datetime(T.data_stat + " " + T.hora_stat, errors="coerce") + pd.Timedelta(hours=FUSO_H)
    T = T[T.t.notna()].reset_index(drop=True)
    print("jogos com estatística 2026", len(T), T.fonte_stat.value_counts().to_dict(), T.data_stat.min(), T.data_stat.max())
    fim = T.t.max() + pd.Timedelta(hours=36)

    J["t"] = pd.to_datetime(J.inicio, utc=True).dt.tz_localize(None)
    pares = os.path.join(AQUI, "pares_futebol.pkl")
    P = pd.read_pickle(pares) if os.path.exists(pares) else None
    if P is not None:
        J = J[J.fixtureId.isin(P.fixtureId)]
    print("com odds", len(J))
    J["ruim"] = J.liga.fillna("").str.contains(LIGA_RUIM)
    Q = J[(~J.ruim) & (J.t <= fim)].copy()
    print("candidatos (sem amistoso/reserva/simulado, até o fim das estatísticas)", len(Q))
    Q["br"] = Q.pais.eq("Brazil")
    Q["nc"] = [norm_txt(a, b) for a, b in zip(Q.casa, Q.br)]; Q["nf"] = [norm_txt(a, b) for a, b in zip(Q.fora, Q.br)]
    Q["fem"] = (Q.liga.fillna("") + " " + Q.casa + " " + Q.fora).str.contains(FEM)
    T["nc"] = T.casa_stat.map(norm_txt); T["nf"] = T.fora_stat.map(norm_txt)
    T["fem"] = T.liga_stat.str.contains(FEM)
    # em liga feminina o marcador "Women"/"W" do nome não distingue nada
    tira_fem = lambda s: re.sub(r"\b(women|w|feminino|fem|ladies)\b", " ", s)
    for tab in (Q, T):
        for col in ("nc", "nf"):
            tab.loc[tab.fem, col] = tab.loc[tab.fem, col].map(tira_fem)
    Tt = list(T[["t", "nc", "nf", "fem", "liga_stat"]].itertuples(index=True, name=None))
    bins = defaultdict(list)
    for r in Tt: bins[int(r[1].timestamp() // 3600)].append(r)

    def cands(t, horas):
        h = int(t.timestamp() // 3600)
        for b in range(h - horas, h + horas + 1):
            yield from bins.get(b, ())

    # ---------- passo 1
    props = []
    for q in Q[["fixtureId", "t", "nc", "nf", "fem", "pais", "liga"]].itertuples(index=False):
        for idx, tt, nc, nf, fem, lg in cands(q.t, 36):
            if fem != q.fem: continue
            dt = abs((tt - q.t).total_seconds()) / 60
            perto = dt <= 30
            for inv, a, b in ((0, nc, nf), (1, nf, nc)):
                if not perto and not (set(toks(q.nc)) & set(toks(a))): continue
                s1 = sim(q.nc, a)
                if s1 < (0.8 if perto else 0.88): continue
                s2 = sim(q.nf, b)
                if s2 < (0.8 if perto else 0.88): continue
                props.append((min(s1, s2) - dt / 5000 - inv * 0.05, q.fixtureId, idx, inv, dt, min(s1, s2), "alta" if perto and not inv else "media", 1))
    props.sort(key=lambda r: -r[0])
    usados_f, usados_t, res = set(), set(), []
    for p in props:
        if p[1] in usados_f or p[2] in usados_t: continue
        usados_f.add(p[1]); usados_t.add(p[2]); res.append(p)
    print("passo 1", len(res))

    # ligas e apelidos aprendidos
    qi = Q.set_index("fixtureId")
    def aprender(res):
        lp, ap = Counter(), defaultdict(Counter)
        for _, fx, idx, inv, dt, s, conf, _p in res:
            q, t = qi.loc[fx], T.loc[idx]
            lp[(q.pais, q.liga, t.liga_stat)] += 1
            a, b = (t.nc, t.nf) if not inv else (t.nf, t.nc)
            ap[(q.pais, q.liga, q.nc)][a] += 1; ap[(q.pais, q.liga, q.nf)][b] += 1
        return lp, ap
    lp, ap = aprender(res)
    # ---------- passo 2 (repete até estabilizar: cada rodada aprende novos apelidos)
    for rodada in range(8):
        okl = {k for k, v in lp.items() if v >= 5}
        por_liga = defaultdict(set)
        for pa, li, ls in okl: por_liga[(pa, li)].add(ls)
        novos = []
        for q in Q[~Q.fixtureId.isin(usados_f)][["fixtureId", "t", "nc", "nf", "pais", "liga"]].itertuples(index=False):
            ligas = por_liga.get((q.pais, q.liga))
            if not ligas: continue
            ac, af = ap.get((q.pais, q.liga, q.nc), {}), ap.get((q.pais, q.liga, q.nf), {})
            melhor = []
            for idx, tt, nc, nf, fem, lg in cands(q.t, 1):
                if lg not in ligas or idx in usados_t: continue
                dt = abs((tt - q.t).total_seconds()) / 60
                if dt > 30: continue
                sa = 1.0 if nc in ac else sim(q.nc, nc); sb = 1.0 if nf in af else sim(q.nf, nf)
                # apelido já aprendido para outro nome = conflito, a não ser que o nome também pareça
                if (ac and nc not in ac and sa < 0.8) or (af and nf not in af and sb < 0.8): continue
                # um time reconhecido basta: time joga um jogo por vez na mesma liga e horário
                # (é o que resolve CA Paranaense = Atlético PR, CR Brasil = CRB, Zed = Masr)
                if max(sa, sb) >= 0.8: melhor.append((max(sa, sb) + min(sa, sb), idx, dt, min(sa, sb)))
            melhor.sort(key=lambda r: -r[0])
            if melhor and (len(melhor) == 1 or melhor[0][0] - melhor[1][0] > 0.15):
                m = melhor[0]; novos.append((m[0], q.fixtureId, m[1], 0, m[2], m[3], "media", 2 if m[3] >= 0.35 else 3))
        novos.sort(key=lambda r: -r[0])
        add = 0
        for p in novos:
            if p[1] in usados_f or p[2] in usados_t: continue
            usados_f.add(p[1]); usados_t.add(p[2]); res.append(p); add += 1
        print("passo 2 rodada", rodada, "novos", add)
        if not add: break
        lp, ap = aprender(res)

    # ---------- saída
    R = pd.DataFrame(res, columns=["_s", "fixtureId", "_idx", "invertido", "dif_min", "sim_min", "confianca", "passo"]).drop(columns="_s")
    Tcols = [c for c in T.columns if c not in ("t", "nc", "nf", "fem")]
    R = R.merge(T[Tcols], left_on="_idx", right_index=True).drop(columns="_idx")
    R = R.merge(J[["fixtureId", "pais", "liga", "casa", "fora", "inicio", "fim_real"]].rename(columns={"casa": "casa_op", "fora": "fora_op", "liga": "liga_op", "pais": "pais_op", "inicio": "inicio_op"}), on="fixtureId")
    if P is not None:
        mk = pd.DataFrame(__import__("json").load(open(os.path.join(BASE, "coletores", "oddspapi", "oddspapi_raw", "markets.json"), encoding="utf8")))[["marketId", "marketName"]]
        P2 = P[P.fixtureId.isin(R.fixtureId)].merge(mk, on="marketId")
        n = P2.marketName.str.lower()
        for nome, msk in {"esc": n.str.startswith("corners"), "cart": n.str.startswith("bookings"), "1x2": n.eq("full time result"), "gols": n.eq("over under full time")}.items():
            for casa in ("bet365", "pinnacle"):
                ids = set(P2[msk & (P2.casa == casa)].fixtureId)
                R[f"op_{nome}_{casa[:3]}"] = R.fixtureId.isin(ids).astype(int)
    R = R.sort_values(["inicio_op", "fixtureId"])
    R.to_csv(os.path.join(AQUI, "ligacao.csv"), index=False, encoding="utf-8-sig")

    linked = R.groupby(["pais_op", "liga_op", "liga_stat"]).size().rename("ligados").reset_index()
    tot = Q.groupby(["pais", "liga"]).size().rename("jogos_op_com_odds").reset_index().rename(columns={"pais": "pais_op", "liga": "liga_op"})
    M = linked.merge(tot, on=["pais_op", "liga_op"]); M["cobertura_op"] = (M.ligados / M.jogos_op_com_odds).round(3)
    nT = T.groupby("liga_stat").size().rename("jogos_stat_2026").reset_index(); M = M.merge(nT, on="liga_stat")
    M["cobertura_stat"] = (M.ligados / M.jogos_stat_2026).round(3)
    M.sort_values("ligados", ascending=False).to_csv(os.path.join(AQUI, "mapa_ligas.csv"), index=False, encoding="utf-8-sig")
    A = pd.DataFrame([(k[0], k[1], k[2], max(v, key=v.get), sum(v.values())) for k, v in ap.items()], columns=["pais", "liga", "nome_op", "nome_stat", "n"])
    A[A.nome_op != A.nome_stat].to_csv(os.path.join(AQUI, "apelidos.csv"), index=False, encoding="utf-8-sig")
    print("LIGADOS", len(R), R.confianca.value_counts().to_dict(), "invertidos", int(R.invertido.sum()), "dif>30min", int((R.dif_min > 30).sum()))
    print(R.fonte_stat.value_counts().to_dict())
    print(R.groupby("passo").size().to_dict())


if __name__ == "__main__":
    main()
