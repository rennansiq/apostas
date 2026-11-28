"""Download automático de odds (Bet365/Pinnacle) de várias ligas, até o limite de requisições.

Passo 1 (lista competições, ~15 requisições):
    python3 auto_dl.py listar
    -> grava competicoes.tsv na pasta do script

Passo 2 (roda sozinho por horas, retoma se interromper):
    python3 auto_dl.py rodar
    -> lê prioridade.txt (um competition_id por linha, em ordem) e baixa as odds

Regras:
- só temporadas com início >= ANO_MIN
- em cada temporada baixa primeiro 4 jogos de amostra; se nenhum tiver escanteios da Bet365,
  pula o resto da temporada (economiza cota)
- para quando o total de requisições (somando execuções anteriores) chegar em LIMITE
"""
import os, sys, json, time, re
import statsapi_dl as S

HERE = os.path.dirname(os.path.abspath(__file__))
ANO_MIN = int(os.environ.get("ANO_MIN", "2021"))
LIMITE = int(os.environ.get("LIMITE", "48500"))
USADAS_ANTES = 5500  # Série A + B + testes já feitos
LOG = os.path.join(HERE, "auto_progresso.txt")


def log(msg):
    line = time.strftime("%Y-%m-%d %H:%M:%S ") + msg
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def con_meta():
    con = S.db()
    con.execute("CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS season_status(season_id TEXT PRIMARY KEY, competition_id TEXT, name TEXT, status TEXT, n INT)")
    if not con.execute("SELECT v FROM meta WHERE k='usadas'").fetchone():
        con.execute("INSERT INTO meta VALUES('usadas',?)", (str(USADAS_ANTES),))
    con.commit()
    return con


def usadas(con):
    return int(con.execute("SELECT v FROM meta WHERE k='usadas'").fetchone()[0])


def salvar_uso(con, base):
    con.execute("UPDATE meta SET v=? WHERE k='usadas'", (str(base + S.REQS[0]),))
    con.commit()


def listar():
    rows = list(S.paged("/football/competitions", {"type": "league"}))
    rows += list(S.paged("/football/competitions", {"type": "cup"}))
    with open(os.path.join(HERE, "competicoes.tsv"), "w", encoding="utf-8") as fh:
        fh.write("id\tname\tcountry\ttype\todds\txg\n")
        for c in rows:
            fh.write(f"{c['id']}\t{c['name']}\t{c.get('country')}\t{c.get('type')}\t{c.get('odds_available')}\t{c.get('xg_available')}\n")
    con = con_meta(); base = usadas(con); salvar_uso(con, base)
    log(f"competicoes.tsv gravado com {len(rows)} competições. Requisições totais: {usadas(con)}")


def ano(s):
    for k in ("start_year", "year"):
        v = s.get(k)
        if v and str(v)[:4].isdigit():
            return int(str(v)[:4])
    m = re.search(r"(20\d\d)", s.get("name") or "")
    return int(m.group(1)) if m else 0


def tem_escanteio(js):
    for b in (js or {}).get("data", {}).get("bookmakers", []):
        if "match_corners" in (b.get("markets") or {}):
            return True
    return False


def salvar_jogo(con, comp, sid, m):
    sc = m.get("score") or {}
    con.execute("INSERT OR REPLACE INTO matches VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", (
        m["id"], comp, sid, m.get("utc_date"), m.get("status"), m["home_team"]["id"], m["home_team"]["name"],
        m["away_team"]["id"], m["away_team"]["name"], sc.get("home"), sc.get("away"), int(bool(m.get("odds_available"))), json.dumps(m)))


def baixar_odds(con, mid):
    st, js = S.get(f"/football/matches/{mid}/odds", {"bookmaker": S.BOOKS})
    if st != -1:
        con.execute("INSERT OR REPLACE INTO match_odds_raw VALUES(?,?,?)", (mid, st, json.dumps(js)))
    return st, js


def rodar():
    con = con_meta()
    base = usadas(con)
    prio = [l.split("#")[0].strip() for l in open(os.path.join(HERE, "prioridade.txt"), encoding="utf-8")]
    prio = [p for p in prio if p]
    log(f"início: {len(prio)} competições na fila, {base} requisições já usadas, limite {LIMITE}")
    feitos = {r[0] for r in con.execute("SELECT season_id FROM season_status WHERE status IN ('ok','sem_escanteio','vazia')")}
    for comp in prio:
        if base + S.REQS[0] >= LIMITE:
            break
        st, js = S.get(f"/football/competitions/{comp}/seasons")
        seasons = sorted([s for s in (js or {}).get("data", []) if ano(s) >= ANO_MIN], key=ano, reverse=True)
        cname = comp
        for s in seasons:
            sid = s["id"]
            if sid in feitos:
                continue
            if base + S.REQS[0] >= LIMITE:
                break
            ms = list(S.paged("/football/matches", {"competition_id": comp, "season_id": sid, "status": "finished", "sort": "utc_date"}))
            for m in ms:
                salvar_jogo(con, comp, sid, m)
            con.commit()
            com_odds = [m for m in ms if m.get("odds_available")]
            if not com_odds:
                con.execute("INSERT OR REPLACE INTO season_status VALUES(?,?,?,?,?)", (sid, comp, s.get("name"), "vazia", len(ms)))
                con.commit(); salvar_uso(con, base)
                log(f"{comp} {s.get('name')}: sem jogos com odds, pulando")
                continue
            done = {r[0] for r in con.execute("SELECT match_id FROM match_odds_raw")}
            idx = sorted({0, len(com_odds) // 3, 2 * len(com_odds) // 3, len(com_odds) - 1})
            amostra = [com_odds[i] for i in idx]
            achou = False
            for m in amostra:
                if m["id"] in done:
                    r = con.execute("SELECT raw FROM match_odds_raw WHERE match_id=?", (m["id"],)).fetchone()
                    js = json.loads(r[0]) if r and r[0] else None
                else:
                    _, js = baixar_odds(con, m["id"])
                achou = achou or tem_escanteio(js)
            con.commit()
            if not achou:
                con.execute("INSERT OR REPLACE INTO season_status VALUES(?,?,?,?,?)", (sid, comp, s.get("name"), "sem_escanteio", len(ms)))
                con.commit(); salvar_uso(con, base)
                log(f"{comp} {s.get('name')}: amostra sem escanteios, pulando ({base + S.REQS[0]} usadas)")
                continue
            done = {r[0] for r in con.execute("SELECT match_id FROM match_odds_raw")}
            falta = [m for m in com_odds if m["id"] not in done]
            if base + S.REQS[0] + len(falta) > LIMITE:
                falta = falta[: max(0, LIMITE - base - S.REQS[0])]
            log(f"{comp} {s.get('name')}: baixando {len(falta)} jogos ({base + S.REQS[0]} usadas)")
            for i, m in enumerate(falta):
                baixar_odds(con, m["id"])
                if i % 25 == 0:
                    con.commit(); salvar_uso(con, base)
            con.commit()
            restantes = len([m for m in com_odds if m["id"] not in {r[0] for r in con.execute("SELECT match_id FROM match_odds_raw")}])
            status = "ok" if restantes == 0 else "parcial"
            con.execute("INSERT OR REPLACE INTO season_status VALUES(?,?,?,?,?)", (sid, comp, s.get("name"), status, len(ms)))
            con.commit(); salvar_uso(con, base)
            log(f"{comp} {s.get('name')}: {status}, {len(com_odds) - restantes}/{len(com_odds)} jogos com odds ({base + S.REQS[0]} usadas)")
    salvar_uso(con, base)
    log(f"FIM. Requisições totais usadas: {usadas(con)}")


if __name__ == "__main__":
    {"listar": listar, "rodar": rodar}[sys.argv[1]]()
