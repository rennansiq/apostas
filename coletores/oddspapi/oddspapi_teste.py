"""Teste de cobertura da OddsPapi: grava as respostas brutas em oddspapi_raw/ para análise.
Uso: python3 oddspapi_teste.py
Chave: arquivo oddspapi_key.txt na mesma pasta.
"""
import os, json, time, urllib.request, urllib.parse, urllib.error, datetime as dt

HERE = os.path.dirname(os.path.abspath(__file__))
KEY = open(os.path.join(HERE, "oddspapi_key.txt")).read().strip()
BASE = "https://api.oddspapi.io/v4"
OUT = os.path.join(HERE, "oddspapi_raw"); os.makedirs(OUT, exist_ok=True)
REQ = [0]


def get(path, params=None, nome=None, tent=5):
    q = dict(params or {}); q["apiKey"] = KEY
    url = BASE + path + "?" + urllib.parse.urlencode(q)
    for i in range(tent):
        time.sleep(5.5 if "historical" in path else 1.5)
        REQ[0] += 1
        req = urllib.request.Request(url, headers={"Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                js = json.loads(r.read().decode("utf-8"))
                if nome:
                    json.dump(js, open(os.path.join(OUT, nome + ".json"), "w", encoding="utf-8"), ensure_ascii=False)
                print(f"200 {path} {params or ''} -> {str(js)[:150]}", flush=True)
                return 200, js
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "ignore")[:300]
            print(f"{e.code} {path} {params or ''} {body}", flush=True)
            if e.code == 429:
                time.sleep(6 * (i + 1)); continue
            if nome:
                open(os.path.join(OUT, nome + f".erro{e.code}.txt"), "w").write(body)
            return e.code, None
        except Exception as e:
            print("erro rede", e, flush=True); time.sleep(5)
    return -1, None


def ts(s):
    return int(dt.datetime.strptime(s, "%Y-%m-%d").replace(tzinfo=dt.timezone.utc).timestamp())


st, sports = get("/sports", nome="sports")
soccer = None
for s in sports or []:
    if str(s.get("sportName", "")).lower() in ("soccer", "football"):
        soccer = s.get("sportId")
print("sportId futebol:", soccer)

st, tours = get("/tournaments", {"sportId": soccer}, nome="tournaments")
alvo = {}
for t in tours or []:
    n = f"{t.get('categoryName')} | {t.get('tournamentName')}"
    nl = n.lower()
    if ("brazil" in nl and "serie a" in nl) or ("england" in nl and t.get("tournamentName") == "Premier League") \
       or ("argentina" in nl and ("liga profesional" in nl or "primera" in nl)) or "libertadores" in nl or "sudamericana" in nl:
        alvo[n] = t["tournamentId"]
print("torneios encontrados:", json.dumps(alvo, ensure_ascii=False, indent=1))

st, markets = get("/markets", {"sportId": soccer}, nome="markets")
if markets:
    interessa = [m for m in markets if any(k in str(m.get("marketName", "")).lower() for k in ("card", "booking", "corner", "shot", "foul"))]
    json.dump(interessa, open(os.path.join(OUT, "markets_interessa.json"), "w", encoding="utf-8"), ensure_ascii=False)
    print("mercados de cartões/escanteios/chutes/faltas:", len(interessa))

br = next((v for k, v in alvo.items() if "brazil" in k.lower()), None)
fins = []
if br:
    tentativas = [
        ("fx_a", {"tournamentId": br, "from": "2026-04-01", "to": "2026-04-13"}),
        ("fx_b", {"tournamentId": br, "startTimeFrom": ts("2026-04-01"), "startTimeTo": ts("2026-04-13")}),
        ("fx_c", {"tournamentId": br}),
    ]
    for nome, params in tentativas:
        st, fx = get("/fixtures", params, nome=nome)
        if fx:
            lst = fx if isinstance(fx, list) else fx.get("data", [])
            fins = [f for f in lst if str(f.get("startTime", ""))[:7] in ("2026-04",) or
                    (isinstance(f.get("startTime"), int) and ts("2026-04-01") <= f["startTime"] <= ts("2026-04-13"))]
            fins = fins or lst
            if fins:
                break
    print("jogos retornados:", len(fins))
    if fins:
        f = fins[0]
        fid = f.get("fixtureId")
        print("jogo de teste:", json.dumps(f, ensure_ascii=False)[:400])
        for nome, path, params in [
            ("hist", "/historical-odds", {"fixtureId": fid, "bookmakers": "bet365,pinnacle"}),
            ("odds", "/odds", {"fixtureId": fid, "bookmakers": "bet365,pinnacle"}),
        ]:
            get(path, params, nome=f"{nome}_{fid}")
print(f"[requisições: {REQ[0]}] arquivos em {OUT}")
