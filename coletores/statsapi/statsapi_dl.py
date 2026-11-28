"""Downloader The Stats API -> SQLite (jogos, estatísticas, odds Bet365/Pinnacle).
Uso:
  python statsapi_dl.py discover             # lista competições do Brasil e temporadas
  python statsapi_dl.py probe COMP_ID        # testa cobertura de odds/estatísticas por temporada
  python statsapi_dl.py download COMP_ID [SEASON_ID ...]   # baixa tudo (retoma de onde parou)
Chave: variável de ambiente STATSAPI_KEY ou arquivo api_key.txt na mesma pasta.
"""
import os, sys, json, time, sqlite3, urllib.request, urllib.parse, urllib.error

try:
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
except Exception:
    pass
HERE = os.path.dirname(os.path.abspath(__file__))
KEY = os.environ.get("STATSAPI_KEY") or open(os.path.join(HERE, "api_key.txt")).read().strip()
BASE = "https://api.thestatsapi.com/api"
DB = os.environ.get("DB_PATH") or os.path.join(HERE, "statsapi.sqlite")
BOOKS = "bet365,pinnacle"
WITH_STATS = os.environ.get("WITH_STATS", "0") == "1"  # WITH_STATS=0 -> só odds
REQS = [0]
MIN_INTERVAL = float(os.environ.get("MIN_INTERVAL", "1.0"))  # ~270 req/min (limite do plano Growth: 300/min)
_last = [0.0]


def get(path, params=None, retries=8):
    url = BASE + path + ("?" + urllib.parse.urlencode(params) if params else "")
    for i in range(retries):
        wait = MIN_INTERVAL - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()
        REQS[0] += 1
        req = urllib.request.Request(url, headers={"Authorization": "Bearer " + KEY, "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                return r.status, json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "ignore")[:300]
            if e.code in (404, 409):
                return e.code, None
            if e.code == 429 or e.code >= 500:
                ra = e.headers.get("Retry-After")
                pause = float(ra) if ra and ra.replace(".", "").isdigit() else min(10 * (i + 1), 90)
                print(f"    [HTTP {e.code}] {body[:160]} -> esperando {pause:.0f}s", flush=True)
                time.sleep(pause)
                continue
            raise RuntimeError(f"HTTP {e.code} {url}: {body}")
        except Exception as e:
            pause = min(10 * (i + 1), 90)
            print(f"    [erro de rede: {type(e).__name__}: {e}] -> esperando {pause}s", flush=True)
            time.sleep(pause)
    return -1, None


def paged(path, params):
    p = dict(params, per_page=100, page=1)
    while True:
        st, js = get(path, p)
        if not js:
            return
        for x in js.get("data", []):
            yield x
        meta = js.get("meta", {})
        if p["page"] >= meta.get("total_pages", 1):
            return
        p["page"] += 1


def db():
    con = sqlite3.connect(DB)
    con.executescript("""
    CREATE TABLE IF NOT EXISTS competitions(id TEXT PRIMARY KEY, name TEXT, raw TEXT);
    CREATE TABLE IF NOT EXISTS seasons(id TEXT PRIMARY KEY, competition_id TEXT, name TEXT, year TEXT, raw TEXT);
    CREATE TABLE IF NOT EXISTS matches(id TEXT PRIMARY KEY, competition_id TEXT, season_id TEXT, utc_date TEXT,
        status TEXT, home_id TEXT, home TEXT, away_id TEXT, away TEXT, home_goals INT, away_goals INT,
        odds_available INT, raw TEXT);
    CREATE TABLE IF NOT EXISTS match_detail(match_id TEXT PRIMARY KEY, raw TEXT);
    CREATE TABLE IF NOT EXISTS match_stats_raw(match_id TEXT PRIMARY KEY, http INT, raw TEXT);
    CREATE TABLE IF NOT EXISTS match_odds_raw(match_id TEXT PRIMARY KEY, http INT, raw TEXT);
    """)
    return con


def discover():
    con = db()
    comps = list(paged("/football/competitions", {"country": "Brazil"}))
    if not comps:
        comps = list(paged("/football/competitions", {"search": "Serie"}))
    for c in comps:
        con.execute("INSERT OR REPLACE INTO competitions VALUES(?,?,?)", (c["id"], c["name"], json.dumps(c)))
        print(c["id"], "|", c["name"], "|", c.get("country"), "| type:", c.get("type"), "| odds:", c.get("odds_available"), "| xg:", c.get("xg_available"))
    con.commit()


def seasons(comp):
    con = db()
    st, js = get(f"/football/competitions/{comp}/seasons")
    out = (js or {}).get("data", [])
    for s in out:
        con.execute("INSERT OR REPLACE INTO seasons VALUES(?,?,?,?,?)", (s["id"], comp, s.get("name"), str(s.get("year")), json.dumps(s)))
    con.commit()
    return out


def summarize_odds(js):
    """retorna {bookmaker: [mercados]} e se há escanteios"""
    res = {}
    for b in (js or {}).get("data", {}).get("bookmakers", []):
        mk = b.get("markets") or {}
        out = {}
        for k, v in sorted(mk.items()):
            out[k] = sorted(v.keys())[:10] if (isinstance(v, dict) and "corner" in k.lower()) else ""
        res[b.get("bookmaker")] = out
    return res


def probe(comp):
    for s in seasons(comp):
        st, js = get("/football/matches", {"competition_id": comp, "season_id": s["id"], "status": "finished", "per_page": 100})
        data = (js or {}).get("data", [])
        total = (js or {}).get("meta", {}).get("total")
        print(f"\n== {s.get('name')} ({s['id']}) jogos encerrados: {total}")
        if not data:
            continue
        sample = [data[0], data[len(data) // 2], data[-1]]
        for m in sample:
            so, jo = get(f"/football/matches/{m['id']}/odds", {"bookmaker": BOOKS})
            os.makedirs(os.path.join(HERE, "probe_raw"), exist_ok=True)
            with open(os.path.join(HERE, "probe_raw", f"{comp}_{s['id']}_{m['id']}.json"), "w", encoding="utf-8") as fh:
                json.dump({"http": so, "match": m, "odds": jo}, fh, ensure_ascii=False)
            ss, ck = "-", "-"
            if WITH_STATS:
                ss, jss = get(f"/football/matches/{m['id']}/stats")
                ov = (jss or {}).get("data", {}).get("overview", {}) if jss else {}
                ck = ov.get("corner_kicks", {}).get("all") if isinstance(ov, dict) else None
            print(f"  {m['utc_date'][:10]} {m['home_team']['name']} x {m['away_team']['name']} | odds_flag={m.get('odds_available')} odds_http={so} {summarize_odds(jo)} | stats_http={ss} escanteios={ck}")


def download(comp, season_ids=None):
    con = db()
    ss = seasons(comp)
    if season_ids:
        ss = [s for s in ss if s["id"] in season_ids]
    for s in ss:
        ms = list(paged("/football/matches", {"competition_id": comp, "season_id": s["id"], "status": "finished", "sort": "utc_date"}))
        for m in ms:
            sc = m.get("score") or {}
            con.execute("INSERT OR REPLACE INTO matches VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                m["id"], comp, s["id"], m.get("utc_date"), m.get("status"), m["home_team"]["id"], m["home_team"]["name"],
                m["away_team"]["id"], m["away_team"]["name"], sc.get("home"), sc.get("away"), int(bool(m.get("odds_available"))), json.dumps(m)))
        con.commit()
        done_s = {r[0] for r in con.execute("SELECT match_id FROM match_stats_raw")}
        done_o = {r[0] for r in con.execute("SELECT match_id FROM match_odds_raw")}
        t0 = time.time()
        for i, m in enumerate(ms):
            mid = m["id"]
            if WITH_STATS and mid not in done_s:
                st, js = get(f"/football/matches/{mid}/stats")
                con.execute("INSERT OR REPLACE INTO match_stats_raw VALUES(?,?,?)", (mid, st, json.dumps(js)))
            if not m.get("odds_available"):
                if mid not in done_o:
                    con.execute("INSERT OR REPLACE INTO match_odds_raw VALUES(?,?,?)", (mid, 0, "null"))
            elif mid not in done_o:
                st, js = get(f"/football/matches/{mid}/odds", {"bookmaker": BOOKS})
                if st == -1:
                    print(f"    falhou {mid}, fica para a próxima execução", flush=True)
                else:
                    con.execute("INSERT OR REPLACE INTO match_odds_raw VALUES(?,?,?)", (mid, st, json.dumps(js)))
            if i % 20 == 0:
                con.commit()
                print(f"  {s.get('name')}: {i+1}/{len(ms)}  ({time.time()-t0:.0f}s)", flush=True)
        con.commit()
        print(f"OK {s.get('name')}: {len(ms)} jogos", flush=True)


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "discover":
        discover()
    elif cmd == "probe":
        probe(sys.argv[2])
    elif cmd == "download":
        download(sys.argv[2], sys.argv[3:] or None)
    elif cmd == "raw":
        st, js = get(sys.argv[2], dict(a.split("=", 1) for a in sys.argv[3:]))
        print(st, json.dumps(js, ensure_ascii=False)[:6000])
    print(f"[requisições usadas nesta execução: {REQS[0]}]")
