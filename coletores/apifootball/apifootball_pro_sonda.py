"""Teste do 1º dia da API-Football Pro: plano, casas, mercados de props da Bet365 e regra de cartões.
Uso: python3 apifootball_pro_sonda.py > apifootball_pro_sonda.txt   (~15 requisições)
"""
import os, json, time, urllib.request, urllib.error, datetime as dt

HERE = os.path.dirname(os.path.abspath(__file__))
KEY = open(os.path.join(HERE, "apifootball_key.txt")).read().strip()


def get(path):
    time.sleep(0.5)
    r = urllib.request.Request("https://v3.football.api-sports.io" + path, headers={"x-apisports-key": KEY})
    try:
        with urllib.request.urlopen(r, timeout=60) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        return {"errors": {"http": e.code}, "response": []}


s = get("/status")["response"]
print("PLANO:", s.get("subscription"), "| requisições:", s.get("requests"))

bks = get("/odds/bookmakers")["response"]
b365 = [b for b in bks if "365" in b["name"]]
print("\nCASAS:", len(bks), "| Bet365:", b365, "| outras de interesse:", [b for b in bks if any(k in b["name"].lower() for k in ("pinnacle", "betano", "estrela", "betfair"))])

bets = get("/odds/bets")["response"]
KW = ("card", "corner", "shot", "foul", "booking", "offside", "tackle")
print("\nMERCADOS NO CATÁLOGO (props):")
for b in bets:
    if any(k in b["name"].lower() for k in KW):
        print("  ", b["id"], b["name"])

# odds reais da Bet365 em jogos futuros da Série A 2026 e da Premier League
hoje = dt.date.today()
for liga, temp in ((71, 2026), (39, 2025)):
    fx = get(f"/fixtures?league={liga}&season={temp}&from={hoje}&to={hoje + dt.timedelta(days=7)}")["response"]
    print(f"\nLIGA {liga}: {len(fx)} jogos nos próximos 7 dias; árbitro já definido em {sum(1 for f in fx if f['fixture'].get('referee'))}")
    for f in fx[:2]:
        fid = f["fixture"]["id"]
        o = get(f"/odds?fixture={fid}&bookmaker={b365[0]['id'] if b365 else 8}")["response"]
        print(" ", f["teams"]["home"]["name"], "x", f["teams"]["away"]["name"], "| árbitro:", f["fixture"].get("referee"))
        if o:
            nomes = [bt["name"] for bk in o[0]["bookmakers"] for bt in bk["bets"]]
            print("    mercados Bet365:", len(nomes))
            print("    props:", [n for n in nomes if any(k in n.lower() for k in KW)])
        else:
            print("    sem odds da Bet365 ainda")

# regra de cartões: eventos de um jogo terminado (cartão para técnico/banco aparece?)
fx = get("/fixtures?league=71&season=2026&last=10")["response"]
for f in fx:
    ev = get(f"/fixtures/events?fixture={f['fixture']['id']}&type=Card")["response"]
    if ev:
        print("\nEVENTOS DE CARTÃO:", f["teams"]["home"]["name"], "x", f["teams"]["away"]["name"])
        for e in ev:
            print("  ", e["time"]["elapsed"], e["team"]["name"], "|", e["player"]["name"], "|", e["detail"], "|", e.get("comments"))
        st = get(f"/fixtures/statistics?fixture={f['fixture']['id']}")["response"]
        for t in st:
            print("   stats", t["team"]["name"], {x["type"]: x["value"] for x in t["statistics"] if x["type"] in ("Yellow Cards", "Red Cards", "Fouls", "Corner Kicks", "Total Shots", "Shots on Goal")})
        break
print("\nFIM")
