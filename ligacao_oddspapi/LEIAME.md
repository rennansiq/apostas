# Ligação OddsPapi com estatísticas

Futebol, 13/01 a 21/10/2026. Nenhuma base original é alterada. Rodar nesta ordem:

    python ligar_oddspapi.py          # ligacao.csv, mapa_ligas.csv, apelidos.csv
    python validar_ligacao.py         # confere a ligação numa amostra de dias
    python montar_fechamentos.py      # fechamentos.csv.gz (varre as odds, cerca de 20 min; --refazer usa extrato_bruto.pkl)
    python validar_fechamentos.py     # contagens, frescor, Stats API, aposta cega e prévia de valor

`pares_futebol.pkl` diz quais mercados cada jogo tem; `extrato_bruto.pkl` guarda o extrato antes dos cálculos.

## fechamentos.csv.gz: uma linha por jogo, mercado, linha e seleção

- `mercado`: 1x2, gols, btts, esc, esc_t1, esc_t2, cart, cart_t1, cart_t2 (t1 e t2 = casa e fora na OddsPapi).
- `total`: valor real da estatística no mercado. Cartões seguem a regra da Bet365 (vermelho = 2), vinda de `g_vermelho2.py`.
- `b365_*` e `pin_*`:
  - `abert`, `fech`: primeiro e último preço válido antes do início. Odd ≤ 1,01 é trava e não conta como preço.
  - `min_antes`: minutos entre o último preço e o início. O histórico só grava mudanças, então valor alto pode ser preço parado ou linha abandonada.
  - `travada`: 1 se o último registro antes do início foi uma trava. O preço não estava disponível no fechamento.
  - `margem`, `principal`: margem da linha e linha mais equilibrada da casa, ativa no fim.
- `pin_limite`: limite da Pinnacle no último preço.
- `pin_justa`: probabilidade da Pinnacle sem margem, só com todas as seleções ativas.
- `ev_b365_pin`: `b365_fech` × `pin_justa` − 1.
- `lucro_b365`, `lucro_pin`: lucro por unidade no fechamento. Linhas de quarto dividem a aposta. Vazio se a casa não tem preço ou falta a estatística.

## Cuidados

- Para backtest de valor, filtre `b365_travada == 0` e `b365_min_antes` baixo (por exemplo, até 60). Sem isso, preços parados da Bet365 inflam o resultado.
- Compare a mesma linha nas duas casas; a regra de contagem de cartões da Pinnacle não foi conferida.
- Jogos com `invertido == 1` têm casa e fora trocados entre as fontes; `total` e `lucro_*` já seguem a orientação da OddsPapi.
