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

## Retorno esperado: meia-vida de um ano (decisão de 02/12/2026)

O `mu_ewma` usava λ = 0,97 sobre retornos diários — meia-vida de 23 pregões:
o "retorno esperado anual" era o último mês e meio × 252. A fronteira ia de
1% a 158% ao ano, com papéis de −122% a +275%.

Backtest do site (2021–2026, 30 ações, teto 15%, 9 combinações de período e
rebalanceamento), retorno ao ano no perfil do meio da curva, trimestral:

| período | λ 0,97 | meia-vida 252 | média de 1 ano encolhida | mínima variância |
|---|---|---|---|---|
| 2 anos | 23,1% | 25,4% | 24,3% | 12,1% |
| 3 anos | 10,0% | 13,4% | 13,6% | 6,2% |
| 5 anos | 12,8% | 15,2% | 15,2% | 9,2% |

A ponta de retorno máximo foi a pior em todos os métodos. As janelas se
sobrepõem (todas terminam em 09/2026) e quase nenhuma configuração bateu o
Ibovespa: diferença de 1–2 pontos é ruído.

**Escolha do Marco: média exponencial com meia-vida de 252 pregões**
(λ = 0,5^(1/252) ≈ 0,99725; o pregão de um ano atrás pesa metade do de hoje).
`Params.meia_vida_retorno_dias = 252`, passado a `optimizer.estimar` pelo
robô, pelo `backtest_historico.py` e pela demonstração; no site,
`MEIA_VIDA_MU` em `app.js` para o backtest. Três testes conferem que os dois
lados usam o mesmo número e a mesma fórmula.

Prévia com a base de preços da Simulação até 01/12/2026 (os mesmos 30
papéis): retornos esperados de −83% a +71% (mediana −2%); fronteira de +17% a
+52% ao ano, volatilidade de 25% a 41%. Antes: −4% a +168%.

A aba Simulação continua com λ = 0,97 (é outro motor, com os testes dela).
