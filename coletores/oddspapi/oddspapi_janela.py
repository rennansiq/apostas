"""Testa até quando vai o histórico: dia 15 de cada mês (jan–jul/2026), 8 jogos por dia.
Custa 7 requisições (listas). Uso: python3 oddspapi_janela.py"""
import os, json
HERE = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(HERE, "oddspapi_teste.py"), encoding="utf-8").read().split("st, sports = get(")[0]
ns = {"__file__": os.path.join(HERE, "oddspapi_teste.py")}; exec(src, ns); get = ns["get"]
GRANDES = {17, 8, 23, 35, 34, 37, 238, 325, 155, 18, 7, 679, 384, 480}   # PL, LaLiga, Serie A, Bundesliga, Ligue1, Eredivisie, Portugal, BR-A, ARG, Champ, UCL, UEL, Lib, Sud
for mes in range(1, 8):
    d = f"2026-{mes:02d}-15"
    st, fx = get("/fixtures", {"sportId": 10, "from": d, "to": d})
    fx = [f for f in (fx or []) if f.get("statusId") == 2]
    fx.sort(key=lambda f: (f.get("tournamentId") not in GRANDES, not (f.get("externalProviders") or {}).get("pinnacleId")))
    ok = 0; tent = 0; ex = []
    for f in fx[:8]:
        tent += 1
        st, h = get("/historical-odds", {"fixtureId": f["fixtureId"], "bookmakers": "bet365,pinnacle"})
        if h:
            ok += 1; ex.append(f"{f.get('participant1Name')} x {f.get('participant2Name')} ({', '.join((h.get('bookmakers') or {}).keys())})")
    print(f"== {d}: {len(fx)} jogos encerrados na lista | histórico em {ok}/{tent} testados | ex.: {ex[:2]}", flush=True)
