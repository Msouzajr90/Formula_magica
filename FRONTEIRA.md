# Fronteira eficiente da aba de ações — correção de 02/12/2026

## O defeito

A aba "Fronteira eficiente" desenhava **uma carteira só**, e o controle
"Perfil de risco" não mudava nada: todas as "carteiras" eram a mesma.

## A causa, em duas camadas

**1. Um papel com dado errado do Yahoo envenenava a otimização inteira.**
AZUL3 (reestruturação de 2026) chegou ao `dados.json` com retornos
impossíveis — +4.499% em 10/02/2026, +14.101.212% em 09/04/2026, −100% em
20/04/2026 — e daí retorno esperado de 815.499% ao ano e volatilidade de
14 milhões por cento. O otimizador do site usa gradiente projetado com passo
1/L, e L (Gershgorin, a maior soma de linha da covariância) passou a 2×10^10.
Com passo de ~10^−11, nenhuma carteira saía dos pesos iguais em 900 passos,
qualquer que fosse o lambda; as 61 soluções eram idênticas e a limpeza de
duplicatas deixava uma.

**2. A fronteira não sabia onde estava a curva.** A versão antiga varria uma
grade fixa de lambdas escalada por max|μ|. Bastava um μ fora da curva para a
grade inteira cair numa região sem movimento — e mesmo com dado bom os pontos
se amontoavam nas pontas.

Nenhum teste pegava isso: o `validar_dados.py` só conferia contagens e
tamanhos, e não existia teste da fronteira do site.

## A correção

| camada | arquivo | o que faz |
|---|---|---|
| robô | `magicb3/prices.py` `series_suspeitas` | tira da otimização série com retorno ≥ +200% ou ≤ −90% num pregão, ou preço parado 10+ pregões depois da estreia (a mesma regra de lacuna da aba ETFs). A empresa continua no ranking. |
| robô | `magicb3/pipeline.py` | aplica a regra antes de estimar μ e Σ; registra o motivo |
| arquivo | `atualizar_dados.py` | exporta `estatisticas.fora` = {ticker: motivo} |
| publicação | `validar_dados.py` | recusa publicar com |μ| > 1.000% a.a. ou volatilidade > 300% a.a. |
| site | `app.js` `fronteira` | **por retorno-alvo**, como `optimizer.fronteira_eficiente`: 20 carteiras com retornos igualmente espaçados entre a de mínima variância e a de retorno máximo (respeitando o teto). Cada alvo é atingido achando o lambda por falsa posição (Illinois), com FISTA partindo da solução vizinha. |
| site | `app.js` | não otimiza série com estatística absurda nem que o arquivo seja antigo; diz no ranking quem ficou fora e por quê |
| backtest | `app.js` `rodarBacktest` | calcula só a carteira do perfil escolhido (mesmo alvo da tela); aplica a mesma regra de série suspeita em cada data; não conta como "dado" os zeros que o `historico.json` põe antes da estreia na bolsa |

O `otimizar` sem ponto de partida ficou idêntico (a Simulação confere a cópia
dela contra ele, com tolerância zero).

## Conferência

- `tests/test_fronteira_acoes.py`, 17 testes: a fronteira do site contra o
  scipy (SLSQP) em cinco casos — mesmos retornos e mesmo risco até 2×10^−5;
  pesos dentro do teto e somando 1; primeira carteira = mínima variância do
  scipy, última = retorno máximo; alvos igualmente espaçados; o ponto do
  backtest igual ao da tela; casos legítimos de uma carteira só (teto × n = 1,
  μ todos iguais, um ativo); a regra de série suspeita igual em Python e JS; o
  validador recusando o arquivo com AZUL3.
- Suíte inteira: 622 testes.
- No `dados.json` publicado em 01/12/2026: 20 carteiras, de 25,0% a 51,8% de
  volatilidade. A tela recalcula em ~160 ms; o backtest de 5 anos em ~350 ms.

## O que continua aberto: o retorno esperado

A fronteira agora vai de **1% a 158% ao ano** de retorno esperado, com papéis a
+275% (ALLD3) e −122% (TEND3). Não é defeito de conta: é o estimador. O
`mu_ewma` usa λ = 0,97 sobre retornos diários, o que dá meia-vida de 23
pregões — o "retorno esperado anual" é, na prática, o último mês e meio
multiplicado por 252. Depois da queda de 26/10/2026 isso puxa tudo. A escolha
de método é do Marco; opções na conversa de 02/12/2026.
