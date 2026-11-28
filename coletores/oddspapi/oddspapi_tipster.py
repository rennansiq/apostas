"""Baixa o histórico de odds (Bet365 + Pinnacle) dos jogos das entradas de cartões do tipster.
Uso: python3 oddspapi_tipster.py [ORCAMENTO]
  ORCAMENTO = máximo de requisições nesta execução (padrão 210)
Lê oddspapi_alvos.csv (pré-jogo primeiro, do mais recente ao mais antigo; depois ao vivo).
Grava: oddspapi_tipster/hist_<fixtureId>.json e oddspapi_tipster/mapa.csv (entrada -> fixtureId).
Para um grupo (pré ou ao vivo) após 3 jogos seguidos sem histórico (fora da janela do plano grátis).
Retoma de onde parou.
"""
import os, sys, csv, json, re, unicodedata, datetime as dt

HERE = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(HERE, "oddspapi_teste.py"), encoding="utf-8").read().split("st, sports = get(")[0]
ns = {"__file__": os.path.join(HERE, "oddspapi_teste.py")}; exec(src, ns)
get, REQ = ns["get"], ns["REQ"]
ORC = int(sys.argv[1]) if len(sys.argv) > 1 else 210
OUT = os.path.join(HERE, "oddspapi_tipster"); os.makedirs(OUT, exist_ok=True)
MAPA = os.path.join(OUT, "mapa.csv")

ALIAS = {"atleticomg": "atleticomineiro", "atleticopr": "athleticoparanaense", "athleticopr": "athleticoparanaense",
         "saopaulo": "saopaulo", "rbbragantino": "bragantino", "redbullbragantino": "bragantino",
         "vascodagama": "vasco", "manutd": "manchesterunited", "mancity": "manchestercity",
         "psg": "parissaintgermain", "inter": "internazionale", "atleticomadrid": "atleticomadrid"}


def norm(s):
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z]", "", s)


def toks(s):
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    t = [w for w in re.split(r"[^a-z]+", s) if len(w) >= 3 and w not in ("club", "clube", "esporte", "futebol", "sport", "the", "fc", "sc", "cf", "ac")]
    return set(t)


def parecido(a, b):
    na, nb = ALIAS.get(norm(a), norm(a)), norm(b)
    if na and (na in nb or nb.startswith(na[:6])):
        return 2
    return len(toks(a) & toks(b))


feito = {}
if os.path.exists(MAPA):
    for r in csv.DictReader(open(MAPA, encoding="utf-8")):
        feito[r["bet_id"]] = r
mapa_f = open(MAPA, "a", encoding="utf-8", newline="")
w = csv.DictWriter(mapa_f, fieldnames=["bet_id", "fixtureId", "status", "nome_api"])
if not feito:
    w.writeheader()

alvos = list(csv.DictReader(open(os.path.join(HERE, "oddspapi_alvos.csv"), encoding="utf-8")))
cache_fx = {}
sem_hist_seguidos = {"0": 0, "1": 0}
parado = set()
baixados = {f[5:-5] for f in os.listdir(OUT) if f.startswith("hist_")}

for a in alvos:
    if REQ[0] >= ORC:
        print("orçamento desta execução atingido"); break
    grupo = "0" if a["tipo"] == "PRÉ" else "1"
    if a["bet_id"] in feito or grupo in parado:
        continue
    d = dt.date.fromisoformat(a["data"])
    chave = (a["tournamentId"], d.strftime("%Y-%m"))
    if chave not in cache_fx:
        ini = d.replace(day=1); fim = (ini + dt.timedelta(days=32)).replace(day=1)
        st, fx = get("/fixtures", {"tournamentId": a["tournamentId"], "from": (ini - dt.timedelta(days=1)).isoformat(),
                                   "to": fim.isoformat()})
        cache_fx[chave] = fx or []
    cands = []
    for f in cache_fx[chave]:
        fd = dt.date.fromisoformat(f["startTime"][:10])
        if abs((fd - d).days) > 1:
            continue
        s = min(parecido(a["casa"], f.get("participant1Name", "")), parecido(a["fora"], f.get("participant2Name", "")))
        s2 = min(parecido(a["casa"], f.get("participant2Name", "")), parecido(a["fora"], f.get("participant1Name", "")))
        cands.append((max(s, s2), f))
    cands.sort(key=lambda x: -x[0])
    if not cands or cands[0][0] < 1:
        w.writerow({"bet_id": a["bet_id"], "fixtureId": "", "status": "jogo_nao_encontrado", "nome_api": ""}); mapa_f.flush()
        print(f"  não achei: {a['data']} {a['casa']} x {a['fora']} ({a['comp']})"); continue
    f = cands[0][1]; fid = f["fixtureId"]; nome = f"{f.get('participant1Name')} x {f.get('participant2Name')}"
    if fid in baixados:
        w.writerow({"bet_id": a["bet_id"], "fixtureId": fid, "status": "ok", "nome_api": nome}); mapa_f.flush(); continue
    st, h = get("/historical-odds", {"fixtureId": fid, "bookmakers": "bet365,pinnacle"})
    if h:
        json.dump(h, open(os.path.join(OUT, f"hist_{fid}.json"), "w", encoding="utf-8"))
        baixados.add(fid); sem_hist_seguidos[grupo] = 0; status = "ok"
    else:
        sem_hist_seguidos[grupo] += 1; status = f"sem_historico_{st}"
        if sem_hist_seguidos[grupo] >= 3:
            parado.add(grupo); print(f"grupo {'pré' if grupo == '0' else 'ao vivo'}: 3 jogos seguidos sem histórico, parando esse grupo")
    w.writerow({"bet_id": a["bet_id"], "fixtureId": fid, "status": status, "nome_api": nome}); mapa_f.flush()
    print(f"  {status}: {a['data']} {a['tipo']} {a['casa']} x {a['fora']} -> {nome}")

print(f"[requisições nesta execução: {REQ[0]}] históricos baixados: {len(baixados)}")
