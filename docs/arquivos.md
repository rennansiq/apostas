# Guia dos arquivos locais

| Local | O que procurar |
|---|---|
| Bancos/ | Seis atalhos do Windows. Comece por “01 - Painel” para consultar a base analítica. |
| dados/brasil/ | apostas.sqlite reúne a análise brasileira e odds históricas. base_analise.csv é a exportação tabular. |
| coletores/statsapi/ | statsapi_dl.py obtém partidas e odds. auto_dl.py coordena lotes. complementar.py obtém detalhes. statsapi.sqlite e complementos.sqlite armazenam os resultados. competicoes.tsv e prioridade.txt orientam a coleta. probe_raw contém sondagens. Os TXT também registram progresso e execução. |
| coletores/apifootball/ | Coleta de árbitros e sondagens da API-Football. A subpasta apifootball guarda respostas de partidas. apifootball_pack guarda material auxiliar. |
| coletores/oddspapi/ | oddspapi_coleta guarda jogos, cotações compactadas e checkpoints. oddspapi_raw guarda catálogos. As famílias jarvis e tipster contêm seleções e estudos dirigidos. Os arquivos de alvos orientam essas consultas. oddspapi_teste.py também fornece código usado pelos coletores. |
| coletores/cbf/ | Sondagem de disponibilidade de súmulas e respectivo resultado. |
| metodo_cartoes/ | base_cartoes.sqlite alimenta o painel. As bases antes_apifootball e vermelho1 preservam versões anteriores. datafootball guarda CSVs de origem. scripts guarda as etapas de integração, cálculo de variáveis e ajuste da regra de cartões. Os CSVs próximos à base são produtos de análise. |
| ligacao_oddspapi/ | Código de associação, mapas de ligas e apelidos, verificações e tabela de fechamentos. |
| experimentos/ | esc_beta investiga distribuições de escanteios. esc_cenarios compara condições e janelas. esc_chutes relaciona finalizações e escanteios. CSVs e relatórios acompanham cada estudo. |
| app/ | servidor.py carrega a base e atende a interface index.html. chart.umd.js desenha os gráficos. cache_previsoes.pkl reduz o tempo de inicialização. |
| docs/historico/ | Documentação original. Os caminhos e estados de coleta ali registrados são anteriores à reorganização. |

As credenciais em TXT ficam junto ao respectivo coletor e são excluídas do Git. Os coletores usam cota das APIs quando executados. Pastas __pycache__ contêm arquivos gerados pelo Python.
