import json, os
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "oddspapi_teste.py"), encoding="utf-8").read().split("st, sports = get(")[0]
ns = {"__file__": os.path.join(os.path.dirname(os.path.abspath(__file__)), "oddspapi_teste.py")}; exec(src, ns); get = ns["get"]
# jogo da planilha: Grêmio x Vasco, 12/09/2026 (Brasileirão A)
st, fx = get("/fixtures", {"tournamentId": 325, "from": "2026-09-11", "to": "2026-09-13"}, nome="fx_brA_set2026")
alvo = [f for f in (fx or []) if "gremio" in (f.get("participant1Name", "") + f.get("participant2Name", "")).lower()]
print("jogos 11-13/set:", len(fx or []), "| Grêmio:", [(f["participant1Name"], f["participant2Name"], f["startTime"]) for f in alvo])
if alvo:
    f = alvo[0]; fid = f["fixtureId"]
    st, h = get("/historical-odds", {"fixtureId": fid, "bookmakers": "bet365,pinnacle"}, nome=f"hist_set_{fid}")
    for bk, b in ((h or {}).get("bookmakers") or {}).items():
        print(f"  {bk}: {len(b.get('markets') or {})} mercados")
    if not h:
        print("  sem histórico para setembro")
