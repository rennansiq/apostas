"""Teste da API-Football: plano, cota e quais temporadas o plano grátis libera (com árbitro).
Uso: python3 apifootball_sonda.py > apifootball_sonda.txt
Gasta ~6 requisições da cota diária (o /status não conta).
"""
import os, json, time, urllib.request, urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
KEY = open(os.path.join(HERE, "apifootball_key.txt")).read().strip()


def get(path):
    time.sleep(7)  # plano grátis: ~10 req/min
    r = urllib.request.Request("https://v3.football.api-sports.io" + path, headers={"x-apisports-key": KEY})
    try:
        with urllib.request.urlopen(r, timeout=60) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        return {"http": e.code, "body": e.read().decode()[:300]}


s = get("/status")
print("STATUS:", json.dumps(s.get("response"), ensure_ascii=False))
# Série A (71) em várias temporadas: mostra quantos jogos e quantos têm árbitro
for season in (2026, 2025, 2024, 2023):
    js = get(f"/fixtures?league=71&season={season}")
    fx = js.get("response") or []
    com_arb = [f for f in fx if (f.get("fixture") or {}).get("referee")]
    print(f"Serie A {season}: jogos={len(fx)} com_arbitro={len(com_arb)} erros={js.get('errors')}")
    if com_arb:
        f = com_arb[-1]
        print("   ex:", f["fixture"]["date"][:10], f["teams"]["home"]["name"], "x", f["teams"]["away"]["name"], "|", f["fixture"]["referee"])
js = get("/fixtures?league=73&season=2026")
fx = js.get("response") or []
print("Copa do Brasil 2026:", len(fx), "com árbitro:", sum(1 for f in fx if f["fixture"].get("referee")), js.get("errors"))
