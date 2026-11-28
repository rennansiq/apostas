"""Demonstração local com partidas fictícias e semente fixa."""
from datetime import date, timedelta
from pathlib import Path
from random import Random
import os
import runpy
import sqlite3
from tempfile import TemporaryDirectory

PASTA = Path(__file__).resolve().parent


def partidas():
    sorteio = Random(42)
    for i in range(1440):
        dia = date(2024, 1, 1) + timedelta(days=i // 4)
        casa, fora = sorteio.sample(range(12), 2)
        gc, gf = sorteio.randrange(5), sorteio.randrange(4)
        cc, cf = sorteio.randrange(5), sorteio.randrange(5)
        ec, ef = sorteio.randrange(10), sorteio.randrange(9)
        yield (i + 1, "Liga demonstrativa", dia.year, dia.isoformat(), "16:00",
               "complete", f"Clube {casa+1:02}", f"Clube {fora+1:02}", str(casa),
               str(fora), gc, gf, cc, cf, ec, ef, cc+cf, 1, "Árbitro fictício",
               10, 4.0, 4.0, 4.0, 4.5, 1.90, 1.90, 8.5, 1.90, 1.90, 2.1, 3.2, 3.0)


if __name__ == "__main__":
    with TemporaryDirectory() as pasta:
        banco = Path(pasta) / "demo.sqlite"
        with sqlite3.connect(banco) as con:
            con.executescript((PASTA / "esquema.sql").read_text(encoding="utf-8"))
            campos = ("ID Liga Temporada Data Hora Status Casa Fora team_casa team_fora "
                      "gols_casa gols_fora cart_casa cart_fora esc_casa esc_fora cart_total ok "
                      "arbitro arb_cart_n10 arb_cart_m10 liga_cart_prev exp_cart_times "
                      "b365_cart_linha b365_cart_over_fech b365_cart_under_fech b365_esc_linha "
                      "b365_esc_over_fech b365_esc_under_fech b365_1 b365_x b365_2").split()
            con.executemany(f"INSERT INTO jogos ({','.join(campos)}) VALUES "
                            f"({','.join('?' for _ in campos)})", partidas())
        con.close()
        os.environ["BASE_DB"] = str(banco)
        os.environ["CACHE_PREVISOES"] = str(Path(pasta) / "demo.pkl")
        print("Demonstração com 1.440 partidas fictícias.", flush=True)
        runpy.run_path(str(PASTA.parent / "app" / "servidor.py"), run_name="__main__")
