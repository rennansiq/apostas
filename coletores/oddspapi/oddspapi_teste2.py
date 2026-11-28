import json, os, collections
import importlib.util
spec = importlib.util.spec_from_file_location("t", "oddspapi_teste.py")
# reaproveita apenas a função get, sem rodar o teste 1
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "oddspapi_teste.py"), encoding="utf-8").read().split("st, sports = get(")[0]
ns = {"__file__": os.path.join(os.path.dirname(os.path.abspath(__file__)), "oddspapi_teste.py")}; exec(src, ns); get = ns["get"]; OUT = ns["OUT"]
mk = {m["marketId"]: m for m in json.load(open(os.path.join(OUT, "markets.json"), encoding="utf-8"))}
st, fx = get("/fixtures", {"tournamentId": 325, "from": "2026-04-01", "to": "2026-04-13"}, nome="fx_brA_abr2026")
fx = [f for f in (fx or []) if f.get("statusId") == 2]; h = None
print("jogos Série A abr/2026 encerrados:", len(fx))
for f in fx[:2]:
    fid = f["fixtureId"]; print("\n==", f["participant1Name"], "x", f["participant2Name"], f["startTime"])
    st, h = get("/historical-odds", {"fixtureId": fid, "bookmakers": "bet365,pinnacle"}, nome=f"hist_{fid}")
    if not h: continue
    for bk, b in (h.get("bookmakers") or {}).items():
        mm = b.get("markets") or {}
        names = collections.Counter()
        for mid in mm:
            m = mk.get(int(mid)) if str(mid).isdigit() else None
            names[(m or {}).get("marketName", str(mid))] += 1
        print(f"  {bk}: {len(mm)} mercados")
        for n, c in names.most_common():
            if any(k in n.lower() for k in ("booking", "card", "corner", "shot", "foul")):
                print(f"     {c:3d} linhas  {n}")
print("\nchaves do histórico:", list((h or {}).keys())[:20])
