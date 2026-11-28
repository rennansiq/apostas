# Como apresentar o projeto em uma entrevista

## Abertura de um minuto

“Eu queria investigar como as estatísticas disponíveis antes de um jogo se relacionam com os preços oferecidos para cartões, escanteios e gols. O primeiro desafio foi identificar a mesma partida em fontes com nomes e IDs diferentes. Organizei os dados em SQLite e montei uma base com uma linha por jogo. No painel consigo consultar as variáveis históricas e comparar uma previsão com o preço e o resultado.”

## Demonstração de três minutos

1. Abra **Base de dados**, escolha uma liga e mostre uma linha. As estatísticas finais servem para avaliar a previsão. Para produzir essa previsão só podem entrar informações disponíveis até aquele momento.
2. Abra **Métodos** e selecione cartões. Explique que um vermelho vale dois na regra implementada. Uma divergência nessa regra pode mudar quais entradas parecem vencedoras. Mude a vantagem mínima e mostre tanto o número de entradas quanto o retorno.
3. Abra **Poisson**. Aumente a média esperada de gols do mandante e mostre como isso redistribui a probabilidade entre os placares. Identifique as partidas como fictícias quando usar a demonstração.

## Perguntas que a empresa pode fazer

**Por que vários bancos?** A coleta precisa conservar respostas e progresso. A análise precisa de uma visão por partida. Manter as duas permite rastrear divergências e consultar o painel sem repetir chamadas. Dois dos seis bancos são versões históricas da base analítica.

**Como tratou o risco de usar informação futura?** As médias dos times deslocam a série em um jogo antes de calcular a janela. Na avaliação mensal de cartões e escanteios, o treino termina antes do início do mês previsto. Ainda é preciso conferir quando cada variável e preço realmente estavam disponíveis.

**O que faria em seguida?** Validaria a calibração por liga e período e avaliaria filtros escolhidos previamente em um período reservado. Um retorno observado depois de testar muitas combinações pode refletir a escolha dos filtros. A demonstração fictícia serve para explicar o funcionamento. A avaliação esportiva exige a base histórica.
