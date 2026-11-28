"""Baixa a lista de jogos (com árbitro) da API-Football para as ligas com buraco de árbitro na base.
Plano grátis: só temporadas 2022–2024. 1 requisição = 1 liga x 1 temporada.
Uso: python3 apifootball_arbitros.py
Grava apifootball/fx_<liga>_<temporada>.json; pula o que já existe (retoma de onde parou).
Para sozinho antes de estourar a cota diária (deixa 5 de reserva).
"""
import os, json, time, urllib.request, urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
KEY = open(os.path.join(HERE, "apifootball_key.txt")).read().strip()
OUT = os.path.join(HERE, "apifootball"); os.makedirs(OUT, exist_ok=True)
LIGAS = {71: "Brasil Serie A", 72: "Brasil Serie B", 75: "Brasil Serie C", 73: "Copa do Brasil",
         13: "Libertadores", 11: "Sudamericana", 128: "Argentina", 253: "MLS", 136: "Italia Serie B",
         203: "Turquia", 62: "Franca Ligue 2", 283: "Romenia", 94: "Portugal", 106: "Polonia",
         2: "Champions League", 179: "Escocia", 119: "Dinamarca", 188: "Australia"}
TEMPORADAS = (2024, 2023, 2022)


def get(path):
    time.sleep(7)
    r = urllib.request.Request("https://v3.football.api-sports.io" + path, headers={"x-apisports-key": KEY})
    try:
        with urllib.request.urlopen(r, timeout=60) as resp:
            return json.loads(resp.read().decode()), dict(resp.headers)
    except urllib.error.HTTPError as e:
        return {"errors": {"http": e.code}}, {}


for season in TEMPORADAS:
    for lid, nome in LIGAS.items():
        p = os.path.join(OUT, f"fx_{lid}_{season}.json")
        if os.path.exists(p):
            continue
        js, h = get(f"/fixtures?league={lid}&season={season}")
        resto = h.get("x-ratelimit-requests-remaining") or h.get("X-RateLimit-Requests-Remaining")
        fx = js.get("response") or []
        if js.get("errors") and not fx:
            print(f"{nome} {season}: ERRO {js.get('errors')}", flush=True)
            if "request" in str(js.get("errors")).lower() or "limit" in str(js.get("errors")).lower():
                print("cota do dia acabou; rode de novo amanhã"); raise SystemExit
            continue
        json.dump(fx, open(p, "w", encoding="utf-8"), ensure_ascii=False)
        liga_api = fx[0]["league"]["name"] if fx else "?"
        print(f"{nome} {season}: {len(fx)} jogos, {sum(1 for f in fx if f['fixture'].get('referee'))} com árbitro "
              f"[API: {liga_api}] | restam hoje: {resto}", flush=True)
        if resto is not None and int(resto) <= 5:
            print("parando para não estourar a cota; rode de novo amanhã"); raise SystemExit
print("FIM")
