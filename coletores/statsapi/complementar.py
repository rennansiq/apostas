"""Complementa o banco com detalhe do jogo (árbitro) e/ou estatísticas, gravando em complementos.sqlite.

Uso:
  python3 complementar.py MODO DATA_MIN comp_id [comp_id ...]
    MODO = detalhe | stats | ambos
    DATA_MIN = só jogos a partir desta data (AAAA-MM-DD)
Exemplos:
  python3 complementar.py ambos 2025-07-01 comp_4540
  python3 complementar.py detalhe 2025-01-01 comp_3039 comp_8814 comp_5840 comp_4643 comp_0256

Lê a lista de jogos do statsapi.sqlite (só leitura) e respeita o limite total de requisições:
para quando (usadas no download automático + usadas aqui) chegar em LIMITE_TOTAL.
Retoma de onde parou.
"""
import os, sys, json, re, sqlite3, time
import statsapi_dl as S

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = S.DB
DST = os.environ.get("DB_COMP") or os.path.join(os.path.dirname(SRC), "complementos.sqlite")
LIMITE_TOTAL = int(os.environ.get("LIMITE_TOTAL", "49300"))
LOG = os.path.join(HERE, "complementar_progresso.txt")


def log(m):
    line = time.strftime("%Y-%m-%d %H:%M:%S ") + m
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def ano(raw, name):
    try:
        s = json.loads(raw)
        for k in ("start_year", "year"):
            v = s.get(k)
            if v and str(v)[:4].isdigit():
                return int(str(v)[:4])
    except Exception:
        pass
    m = re.search(r"(20\d\d)", name or "")
    return int(m.group(1)) if m else 0


def main():
    modo, data_min, comps = sys.argv[1], sys.argv[2], sys.argv[3:]
    src = sqlite3.connect(f"file:{SRC}?mode=ro", uri=True, timeout=60)
    dst = sqlite3.connect(DST, timeout=60)
    dst.executescript("""
    CREATE TABLE IF NOT EXISTS match_detail(match_id TEXT PRIMARY KEY, competition_id TEXT, http INT, raw TEXT);
    CREATE TABLE IF NOT EXISTS match_stats(match_id TEXT PRIMARY KEY, competition_id TEXT, http INT, raw TEXT);
    CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
    """)
    r = dst.execute("SELECT v FROM meta WHERE k='usadas'").fetchone()
    usadas_aqui = int(r[0]) if r else 0

    def total():
        try:
            a = int(src.execute("SELECT v FROM meta WHERE k='usadas'").fetchone()[0])
        except Exception:
            a = 38000
        return a + usadas_aqui + S.REQS[0]

    def salvar():
        dst.execute("INSERT OR REPLACE INTO meta VALUES('usadas',?)", (str(usadas_aqui + S.REQS[0]),))
        dst.commit()

    tarefas = []
    for comp in comps:
        ms = src.execute("SELECT id, season_id, utc_date FROM matches WHERE competition_id=? AND utc_date>=? ORDER BY utc_date", (comp, data_min)).fetchall()
        if not ms:
            log(f"{comp}: nenhum jogo no banco a partir de {data_min} (a liga foi baixada?)")
        tarefas += [(comp, m[0]) for m in ms]
    fd = {x[0] for x in dst.execute("SELECT match_id FROM match_detail")}
    fs = {x[0] for x in dst.execute("SELECT match_id FROM match_stats")}
    precisa = []
    for comp, mid in tarefas:
        if modo in ("detalhe", "ambos") and mid not in fd:
            precisa.append(("d", comp, mid))
        if modo in ("stats", "ambos") and mid not in fs:
            precisa.append(("s", comp, mid))
    log(f"início modo={modo} desde {data_min} comps={comps}: {len(precisa)} requisições a fazer; total usado agora {total()} / limite {LIMITE_TOTAL}")
    for i, (tipo, comp, mid) in enumerate(precisa):
        if total() >= LIMITE_TOTAL:
            log(f"limite total atingido ({total()}). Parando.")
            break
        if tipo == "d":
            st, js = S.get(f"/football/matches/{mid}")
            if st != -1:
                dst.execute("INSERT OR REPLACE INTO match_detail VALUES(?,?,?,?)", (mid, comp, st, json.dumps(js)))
        else:
            st, js = S.get(f"/football/matches/{mid}/stats")
            if st != -1:
                dst.execute("INSERT OR REPLACE INTO match_stats VALUES(?,?,?,?)", (mid, comp, st, json.dumps(js)))
        if i % 25 == 0:
            salvar()
        if i % 200 == 0:
            log(f"  {i}/{len(precisa)} (total usado {total()})")
    salvar()
    log(f"FIM. total usado {total()}")


if __name__ == "__main__":
    main()
