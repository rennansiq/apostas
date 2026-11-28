"""Coleta completa de odds históricas (Bet365 + Pinnacle) da OddsPapi, dia a dia, do mais recente ao mais antigo.

Uso:
  python3 oddspapi_coleta.py futebol      # sportId 10
  python3 oddspapi_coleta.py basquete     # sportId 11
Opções (variáveis de ambiente):
  DATA_INICIO=2026-10-21   dia inicial (padrão: ontem)
  LIMITE_LISTAS=120        máximo de listas de jogos (são as que contam na cota)
  SO_PINNACLE=1            só jogos que a Pinnacle cobre (padrão 0: baixa todos)

Saída em oddspapi_coleta/<esporte>/:
  AAAA-MM-DD_odds.csv.gz      todo o histórico de odds dos jogos do dia
                              colunas: fixtureId,casa,marketId,outcomeId,jogador,hora,odd,limite
  AAAA-MM-DD_jogos.csv.gz     dados dos jogos (times, liga, horários, IDs externos)
  progresso.txt               log
Retoma de onde parou (jogos já baixados são pulados).
Para sozinho após 3 dias seguidos sem nenhum histórico (fim da janela disponível).
"""
import os, sys, json, csv, gzip, time, re, datetime as dt

HERE = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(HERE, "oddspapi_teste.py"), encoding="utf-8").read().split("st, sports = get(")[0]
ns = {"__file__": os.path.join(HERE, "oddspapi_teste.py")}; exec(src, ns); get = ns["get"]

ESPORTE = sys.argv[1] if len(sys.argv) > 1 else "futebol"
SPORT = {"futebol": 10, "basquete": 11}[ESPORTE]
LIM = int(os.environ.get("LIMITE_LISTAS", "120"))
SO_PIN = os.environ.get("SO_PINNACLE", "0") == "1"
NDIAS = int(os.environ.get("DIAS_POR_LISTA", "5"))
inicio = os.environ.get("DATA_INICIO") or (dt.date.today() - dt.timedelta(days=1)).isoformat()
OUT = os.path.join(HERE, "oddspapi_coleta", ESPORTE); os.makedirs(OUT, exist_ok=True)
LOG = os.path.join(OUT, "progresso.txt")
CONT = os.path.join(HERE, "oddspapi_coleta", "listas_usadas.txt")


def log(m):
    line = time.strftime("%Y-%m-%d %H:%M:%S ") + m
    print(line, flush=True)
    open(LOG, "a", encoding="utf-8").write(line + "\n")


def listas_usadas():
    try: return int(open(CONT).read().strip())
    except Exception: return 0


def soma_lista():
    n = listas_usadas() + 1
    with open(CONT, "w") as fh:
        fh.write(str(n))


def ja_baixados(dia):
    p = os.path.join(OUT, f"{dia}_feitos.txt")
    return set(open(p).read().split()) if os.path.exists(p) else set()


dia = dt.date.fromisoformat(inicio)
vazios = 0
log(f"início {ESPORTE} a partir de {dia} | listas já usadas: {listas_usadas()} / limite {LIM}")
while True:
    if listas_usadas() >= LIM:
        log("limite de listas atingido; parando"); break
    d = dia.isoformat()
    fx_path = os.path.join(OUT, f"{d}_jogos.csv.gz")
    if not os.path.exists(fx_path):
        # 1 requisição cobre NDIAS dias (d-NDIAS+1 .. d); grava um arquivo de jogos por dia
        ini = dia - dt.timedelta(days=NDIAS - 1)
        st, fx = get("/fixtures", {"sportId": SPORT, "from": ini.isoformat(), "to": (dia + dt.timedelta(days=1)).isoformat()}); soma_lista()
        fx = [f for f in (fx or []) if f.get("statusId") == 2]
        BASE = re.compile(r"\bU-?(1[0-9]|20)\b|\bsub-?(1[0-9]|20)\b|youth|juvenil|juniores|primavera", re.I)
        fx = [f for f in fx if not any(BASE.search(str(f.get(k, ""))) for k in ("tournamentName", "participant1Name", "participant2Name"))]
        if SO_PIN:
            fx = [f for f in fx if (f.get("externalProviders") or {}).get("pinnacleId")]
        por_dia = {}
        for f in fx:
            por_dia.setdefault(f.get("startTime", "")[:10], []).append(f)
        for k in range(NDIAS):
            dd = (ini + dt.timedelta(days=k)).isoformat()
            pth = os.path.join(OUT, f"{dd}_jogos.csv.gz")
            if os.path.exists(pth):
                continue
            jg = [{"fixtureId": f["fixtureId"], "liga": f.get("tournamentName"), "pais": f.get("categoryName"), "tournamentId": f.get("tournamentId"),
                   "casa": f.get("participant1Name"), "fora": f.get("participant2Name"), "inicio": f.get("startTime"),
                   "inicio_real": f.get("trueStartTime"), "fim_real": f.get("trueEndTime"),
                   "ids_externos": json.dumps(f.get("externalProviders") or {})} for f in por_dia.get(dd, [])]
            cols = ["fixtureId", "liga", "pais", "tournamentId", "casa", "fora", "inicio", "inicio_real", "fim_real", "ids_externos"]
            with gzip.open(pth, "wt", encoding="utf-8", newline="") as fh0:
                w0 = csv.DictWriter(fh0, fieldnames=cols); w0.writeheader(); w0.writerows(jg)
    jogos = list(csv.DictReader(gzip.open(fx_path, "rt", encoding="utf-8")))
    feitos = ja_baixados(d)
    faltam = [j for j in jogos if j["fixtureId"] not in feitos]
    log(f"{d}: {len(jogos)} jogos encerrados ({len(faltam)} a baixar)")
    com_hist = 0
    odds_path = os.path.join(OUT, f"{d}_odds.csv.gz")
    novo = not os.path.exists(odds_path)
    fh = gzip.open(odds_path, "at", encoding="utf-8", newline="")
    w = csv.writer(fh)
    if novo:
        w.writerow(["fixtureId", "casa", "marketId", "outcomeId", "jogador", "hora", "odd", "limite"])
    feitos_f = open(os.path.join(OUT, f"{d}_feitos.txt"), "a")
    for i, j in enumerate(faltam):
        fid = j["fixtureId"]
        st, h = get("/historical-odds", {"fixtureId": fid, "bookmakers": "bet365,pinnacle"})
        if st == -1:
            continue
        if h:
            com_hist += 1
            for bk, b in (h.get("bookmakers") or {}).items():
                for mid, m in (b.get("markets") or {}).items():
                    for oid, o in (m.get("outcomes") or {}).items():
                        for pl, ser in (o.get("players") or {}).items():
                            for p in ser:
                                w.writerow([fid, bk, mid, oid, pl, p.get("createdAt", "")[:19], p.get("price"), p.get("limit")])
        feitos_f.write(fid + "\n")
        if i % 25 == 0:
            fh.flush(); feitos_f.flush()
            log(f"   {d}: {i+1}/{len(faltam)} (com histórico: {com_hist})")
    fh.close(); feitos_f.close()
    log(f"{d}: concluído, {com_hist} jogos com histórico")
    if jogos and com_hist == 0 and faltam:
        vazios += 1
        if vazios >= 3:
            log("3 dias seguidos sem histórico: fim da janela disponível. Parando."); break
    else:
        vazios = 0
    dia -= dt.timedelta(days=1)
log("FIM")
