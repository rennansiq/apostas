"""Verifica entradas do Jarvis (basquete) na OddsPapi: Bet365 x Pinnacle no momento do envio.
Uso: python3 oddspapi_jarvis.py [ORCAMENTO]   (padrão 22 requisições)"""
import os, sys, csv, json, re, unicodedata, datetime as dt
HERE = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(HERE, "oddspapi_teste.py"), encoding="utf-8").read().split("st, sports = get(")[0]
ns = {"__file__": os.path.join(HERE, "oddspapi_teste.py")}; exec(src, ns); get, REQ = ns["get"], ns["REQ"]
ORC = 100000
LIM_LISTAS = int(sys.argv[1]) if len(sys.argv) > 1 else 60
LISTAS = [0]
OUT = os.path.join(HERE, "oddspapi_jarvis_fut"); os.makedirs(OUT, exist_ok=True)
def norm(s): return re.sub(r"[^a-z0-9 ]", " ", unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower())
def toks(s): return {w for w in norm(s).split() if len(w) >= 3 and w not in ("club", "women", "the", "fc", "sc", "cf", "ac", "u21", "u20", "u19", "u23", "futbol", "clube", "deportivo")}
alvos = list(csv.DictReader(open(os.path.join(HERE, "jarvis_fut_alvos.csv"), encoding="utf-8")))
LISTAS[0] += 1
st, mk = get("/markets", {"sportId": 10}, nome=None)
if mk: json.dump(mk, open(os.path.join(OUT, "markets_futebol.json"), "w"))
dias = sorted({a["Data"][:10] for a in alvos}, reverse=True)
fx = []
for d in dias:
    d0 = dt.date.fromisoformat(d)
    if LISTAS[0] >= LIM_LISTAS: break
    LISTAS[0] += 1
    st, f = get("/fixtures", {"sportId": 10, "from": (d0 - dt.timedelta(days=1)).isoformat(), "to": (d0 + dt.timedelta(days=1)).isoformat()})
    print("fixtures", d, st, len(f or []))
    fx += f or []
json.dump(fx, open(os.path.join(OUT, "fixtures.json"), "w"))
mapa = []
for a in alvos:
    if REQ[0] >= ORC: print("orçamento atingido"); break
    pass
    try: h, w = a["Partida"].split(" x ", 1)
    except ValueError: continue
    best, sc = None, 0
    for f in fx:
        s = min(len(toks(h) & toks(f.get("participant1Name", ""))), len(toks(w) & toks(f.get("participant2Name", ""))))
        if s > sc: best, sc = f, s
    if not best or sc < 1:
        print("não achei:", a["Partida"]); continue
    fid = best["fixtureId"]
    if os.path.exists(os.path.join(OUT, f"hist_{fid}.json")):
        mapa.append({**a, "fixtureId": fid, "nome_api": f"{best.get('participant1Name')} x {best.get('participant2Name')}", "startTime": best.get("startTime"), "status": 200}); continue
    st, hj = get("/historical-odds", {"fixtureId": fid, "bookmakers": "bet365,pinnacle"})
    if hj:
        json.dump(hj, open(os.path.join(OUT, f"hist_{fid}.json"), "w"))
    mapa.append({**a, "fixtureId": fid, "nome_api": f"{best.get('participant1Name')} x {best.get('participant2Name')}", "startTime": best.get("startTime"), "status": st})
    print(st, a["Partida"], "->", mapa[-1]["nome_api"])
with open(os.path.join(OUT, "mapa.csv"), "w", encoding="utf-8", newline="") as fh:
    if mapa:
        wr = csv.DictWriter(fh, fieldnames=list(mapa[0].keys())); wr.writeheader(); wr.writerows(mapa)
print(f"[requisições: {REQ[0]} | contam na cota (listas): {LISTAS[0]}]")
