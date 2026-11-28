import json, os
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "oddspapi_teste.py"), encoding="utf-8").read().split("st, sports = get(")[0]
ns = {"__file__": os.path.join(os.path.dirname(os.path.abspath(__file__)), "oddspapi_teste.py")}; exec(src, ns); get = ns["get"]
st, fx = get("/fixtures", {"tournamentId": 325, "from": "2026-10-18", "to": "2026-10-20"}, nome="fx_brA_out2026")
fx = [f for f in (fx or []) if f.get("statusId") == 2]
print("jogos encerrados 18-20/out:", len(fx))
if fx:
    f = fx[0]; fid = f["fixtureId"]; print("==", f["participant1Name"], "x", f["participant2Name"], f["startTime"])
    for bk in ("pinnacle", "bet365"):
        st, h = get("/historical-odds", {"fixtureId": fid, "bookmakers": bk}, nome=f"hist_{bk}_{fid}")
        if h:
            b = (h.get("bookmakers") or {}).get(bk, {})
            print(f"  {bk}: chaves={list(h.keys())[:8]} mercados={len((b.get('markets') or {}))}")
