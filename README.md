# Análise de futebol com Python e SQLite

Como comparar uma previsão pré-jogo com o preço disponível e o resultado da partida? Este projeto integra estatísticas e históricos de odds para investigar cartões, escanteios e gols. A base local contém **44.392 jogos de 24 ligas**, com datas de 01/01/2021 a 28/10/2026. A demonstração distribuída aqui usa **1.440 jogos fictícios**.

## Rodar a demonstração

Na raiz do projeto, execute os comandos abaixo. Ambiente testado com Python 3.13, pandas 2.3 e NumPy 2.3.

~~~sh
python -m pip install -r requirements.txt
python demo/painel.py
~~~

Abra http://localhost:8765. Em **Base de dados**, filtre uma liga e exporte o CSV. Em **Métodos**, escolha cartões e altere a vantagem mínima para ver como muda o conjunto de entradas. Em **Poisson**, varie os gols esperados de cada equipe para explorar a distribuição dos placares. A demonstração funciona sem credenciais e recria os mesmos jogos em um banco temporário a cada execução.

Para abrir o histórico nesta máquina, execute **python app/servidor.py**. O painel consulta a tabela jogos de metodo_cartoes/base_cartoes.sqlite. A variável BASE_DB permite indicar outro banco com o mesmo esquema.

## Da coleta ao painel

| Etapa | Implementação e decisão |
|---|---|
| [Coletar](coletores/) | Os clientes estão divididos por fornecedor. Uma partida tem vários preços por mercado, casa e instante. Os checkpoints permitem retomar downloads. |
| [Conciliar partidas](ligacao_oddspapi/LEIAME.md) | Times e datas ajudam a associar IDs de fontes diferentes. A tabela de fechamentos guarda o último preço válido antes do início. |
| [Preparar a base](metodo_cartoes/) | Uma linha por jogo reúne estatísticas, árbitro e variáveis históricas. Para cartões, a regra usada conta um vermelho como dois. |
| [Estudar hipóteses](experimentos/) | Experimentos de escanteios comparam distribuições, cenários e finalizações. Os estudos de cenários também usam SciPy e scikit-learn. |
| [Avaliar](app/) | O painel calcula médias sobre jogos anteriores e ajusta os modelos de cartões e escanteios mês a mês. Para gols, usa médias de ataque e defesa para calcular probabilidades de placares com Poisson. |

A cobertura varia por liga, temporada e mercado. O retorno histórico depende dos preços disponíveis e dos filtros escolhidos. A base completa, as respostas dos fornecedores e as credenciais ficam na instalação local. A reconstrução histórica requer intermediários como fs_raw.pkl e tips.pkl. A [demonstração](demo/) funciona diretamente com o esquema SQL e um gerador determinístico.

[Catálogo dos arquivos](docs/arquivos.md) · [Roteiro de entrevista](docs/entrevista.md)
