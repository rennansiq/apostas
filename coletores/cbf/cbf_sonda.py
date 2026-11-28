"""Sonda do site da CBF: mostra o robots.txt e testa onde ficam as súmulas e a lista de jogos.
Uso: python3 cbf_sonda.py > cbf_sonda.txt   (depois me mande o cbf_sonda.txt)
Faz ~40 requisições, com pausa de 2 s entre elas.
"""
import urllib.request, urllib.error, time, shutil, importlib.util

UA = {"User-Agent": "Mozilla/5.0 (pesquisa academica; coleta lenta)"}


def req(url, metodo="GET", n=600):
    time.sleep(2)
    try:
        r = urllib.request.urlopen(urllib.request.Request(url, headers=UA, method=metodo), timeout=30)
        corpo = r.read(n) if metodo == "GET" else b""
        return r.status, r.headers.get("Content-Type"), r.headers.get("Content-Length"), corpo
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("Content-Type"), None, b""
    except Exception as e:
        return -1, str(e)[:80], None, b""


print("=== robots.txt ===")
for h in ("https://www.cbf.com.br", "https://conteudo.cbf.com.br"):
    st, ct, cl, b = req(h + "/robots.txt", n=5000)
    print(f"--- {h} [{st}]"); print(b.decode("utf-8", "ignore"))

print("=== súmulas (PDF) ===")
for ano in (2025, 2026):
    for cod in (142, 242, 342, 542, 424, 4241, 125, 1251):
        u = f"https://conteudo.cbf.com.br/sumulas/{ano}/{cod}1se.pdf"
        st, ct, cl, b = req(u, n=8)
        print(st, ct, cl, b[:5], u)

print("=== páginas / API de jogos ===")
for u in ["https://www.cbf.com.br/futebol-brasileiro/competicoes/campeonato-brasileiro-serie-a/2025",
          "https://www.cbf.com.br/futebol-brasileiro/tabelas/campeonato-brasileiro/serie-a/2025",
          "https://www.cbf.com.br/api/proxy?path=/jogos/campeonato/2025",
          "https://www.cbf.com.br/futebol-brasileiro/jogos/campeonato-brasileiro/serie-a/2025/1"]:
    st, ct, cl, b = req(u, n=1500)
    print(st, ct, u); print("   ", b.decode("utf-8", "ignore").replace("\n", " ")[:600])

print("=== ferramentas de PDF ===")
print("pdftotext:", shutil.which("pdftotext"))
for m in ("pypdf", "pdfplumber", "fitz"):
    print(m, bool(importlib.util.find_spec(m)))
