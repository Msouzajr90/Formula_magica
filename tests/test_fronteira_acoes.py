# -*- coding: utf-8 -*-
"""Fronteira eficiente da aba de ações (app.js) e a limpeza das séries.

O defeito que estes testes guardam (12/2026): a aba desenhava UMA carteira em
vez da curva. Causa: AZUL3 entrou na otimização com retornos impossíveis do
Yahoo (+4.499% e +14.101.212% em dois pregões), volatilidade de 14 milhões por
cento, e o passo do gradiente (1/L) caiu a ~1e-11 — nenhum lambda saía dos
pesos iguais. Três camadas de correção, cada uma testada aqui:

1. `prices.series_suspeitas` tira a série da otimização no robô;
2. `validar_dados.py` recusa publicar estatística absurda;
3. a fronteira do site passou a ser por retorno-alvo, como a do Python, e é
   conferida ponto a ponto contra o scipy.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from magicb3 import optimizer, prices

RAIZ = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")
precisa_node = pytest.mark.skipif(NODE is None, reason="Node não instalado")


def js(fn: str, *args):
    r = subprocess.run([NODE, str(RAIZ / "tests" / "paridade_simulacao.mjs")],
                       input=json.dumps({"fn": fn, "args": list(args)}),
                       capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def _retornos(n=252, p=20, semente=3):
    rng = np.random.default_rng(semente)
    fator = rng.normal(0.0004, 0.013, n)
    betas = rng.uniform(0.4, 1.5, p)
    idio = rng.uniform(0.008, 0.025, p)
    deriva = rng.normal(0.0008, 0.0015, p)
    X = fator[:, None] * betas + rng.normal(0, 1, (n, p)) * idio + deriva
    idx = pd.bdate_range("2025-01-02", periods=n)
    return pd.DataFrame(X, index=idx, columns=[f"A{i:02d}3" for i in range(p)])


# ---------------------------------------------------------------------------
# 1. Séries suspeitas
# ---------------------------------------------------------------------------
def test_salto_impossivel_e_queda_total_saem():
    r = _retornos(p=4)
    r.iloc[100, 0] = 44.99           # AZUL3, 10/02/2026
    r.iloc[50, 1] = -1.0             # preço zerado
    r.iloc[60, 2] = 1.5              # +150%: raro, mas existe — fica
    fora = prices.series_suspeitas(r)
    assert set(fora) == {"A003", "A013"}
    assert "impossível" in fora["A003"]


def test_preco_parado_no_meio_sai_mas_zeros_antes_da_estreia_nao():
    r = _retornos(p=4)
    r.iloc[:40, 0] = 0.0             # estreou depois: não é lacuna
    r.iloc[100:110, 1] = 0.0         # 10 pregões parado: lacuna
    r.iloc[100:109, 2] = 0.0         # 9: tolera
    r.iloc[:, 3] = 0.0
    fora = prices.series_suspeitas(r)
    assert set(fora) == {"A013", "A033"}
    assert "10 pregões" in fora["A013"]


@precisa_node
def test_mesma_regra_no_navegador():
    r = _retornos(p=6)
    r.iloc[100, 0] = 44.99
    r.iloc[50, 1] = -0.95
    r.iloc[:40, 2] = 0.0
    r.iloc[100:110, 3] = 0.0
    r.iloc[100:109, 4] = 0.0
    py = prices.series_suspeitas(r)
    for c in r.columns:
        motivo = js("appjs:motivoSuspeita", r[c].tolist())
        assert (motivo is not None) == (c in py), c


def test_validador_recusa_estatistica_absurda(tmp_path):
    base = json.loads((RAIZ / "web" / "public" / "dados.json").read_text(encoding="utf-8"))
    est = base["estatisticas"]
    p = len(est["tickers"])
    est["mu"] = [0.1] * p
    est["cov"] = [[0.09 if i == j else 0.02 for j in range(p)] for i in range(p)]
    ok = tmp_path / "ok.json"
    ok.write_text(json.dumps(base))
    est["mu"][3] = 8154.99
    est["cov"][3][3] = 140731.9 ** 2
    ruim = tmp_path / "ruim.json"
    ruim.write_text(json.dumps(base))
    rodar = lambda f: subprocess.run(["python", str(RAIZ / "validar_dados.py"), str(f)],
                                     capture_output=True, text=True)
    assert rodar(ok).returncode == 0, rodar(ok).stdout
    r = rodar(ruim)
    assert r.returncode == 1 and "absurdas" in r.stdout


# ---------------------------------------------------------------------------
# 2. Fronteira do site contra o scipy
# ---------------------------------------------------------------------------
def _caso(p, semente, metodo_mu="ewma"):
    r = _retornos(p=p, semente=semente)
    S = optimizer.cov_ledoit_wolf(r)
    mu = {"ewma": optimizer.mu_ewma, "hist": optimizer.mu_hist}[metodo_mu](r)
    return mu, S


@precisa_node
@pytest.mark.parametrize("p,cap,semente,metodo", [
    (20, 0.15, 3, "ewma"), (30, 0.15, 5, "ewma"), (12, 0.30, 7, "hist"),
    (25, 0.08, 9, "ewma"), (10, 1.00, 11, "hist"),
])
def test_fronteira_bate_com_o_scipy(p, cap, semente, metodo):
    mu, S = _caso(p, semente, metodo)
    ref = optimizer.fronteira_eficiente(mu, S, pontos=20, w_max=cap)
    fr = js("appjs:fronteira", S.to_numpy().tolist(), mu.tolist(), cap, 20)
    assert len(fr) == 20 == len(ref.retorno)
    ret = np.array([q["ret"] for q in fr])
    vol = np.array([q["vol"] for q in fr])
    faixa = ref.retorno[-1] - ref.retorno[0]
    np.testing.assert_allclose(ret, ref.retorno, atol=2e-5 * faixa)
    # no mesmo retorno, o risco do site não pode ser maior que o do scipy
    np.testing.assert_allclose(vol, ref.risco, atol=2e-5)
    for q in fr:
        w = np.array(q["w"])
        assert w.min() >= -1e-12 and w.max() <= max(cap, 1 / p) + 1e-9
        assert w.sum() == pytest.approx(1, abs=1e-9)


@precisa_node
def test_fronteira_vai_da_minima_variancia_ao_retorno_maximo():
    mu, S = _caso(20, 13)
    fr = js("appjs:fronteira", S.to_numpy().tolist(), mu.tolist(), 0.15, 20)
    mv = optimizer.carteira_min_variancia(mu, S, w_max=0.15).to_numpy()
    assert fr[0]["vol"] == pytest.approx(float(np.sqrt(mv @ S.to_numpy() @ mv)), abs=1e-7)
    topo = js("appjs:carteiraRetornoMaximo", mu.tolist(), 0.15)
    assert fr[-1]["ret"] == pytest.approx(float(np.array(topo) @ mu.to_numpy()), abs=1e-12)
    ret = np.array([q["ret"] for q in fr])
    passos = np.diff(ret)
    assert passos.min() > 0 and passos.max() / passos.min() < 1.01     # alvos igualmente espaçados
    assert np.all(np.diff([q["vol"] for q in fr]) > -1e-9)              # risco cresce com o retorno


@precisa_node
@pytest.mark.parametrize("k", [0, 1, 7, 18, 19])
def test_backtest_usa_o_mesmo_ponto_que_a_tela(k):
    mu, S = _caso(15, 17)
    args = (S.to_numpy().tolist(), mu.tolist(), 0.2, 20)
    cheia = js("appjs:fronteira", *args)
    so = js("appjs:fronteira", *args, {"somente": k})
    assert len(so) == 1
    assert so[0]["ret"] == pytest.approx(cheia[k]["ret"], abs=1e-6)
    assert so[0]["vol"] == pytest.approx(cheia[k]["vol"], abs=1e-6)


@precisa_node
def test_casos_de_uma_carteira_so_continuam_uma_carteira_so():
    mu, S = _caso(10, 19)
    Sl = S.to_numpy().tolist()
    # teto × nº de ativos = 1: pesos iguais é a única carteira possível
    assert len(js("appjs:fronteira", Sl, mu.tolist(), 0.10, 20)) == 1
    # todos com o mesmo retorno esperado: só a mínima variância é eficiente
    assert len(js("appjs:fronteira", Sl, [0.12] * 10, 0.3, 20)) == 1
    assert len(js("appjs:fronteira", [[0.04]], [0.1], 0.15, 20)) == 1


@precisa_node
def test_com_um_papel_envenenado_a_fronteira_antiga_virava_um_ponto():
    """Documenta o mecanismo: a série absurda trava o gradiente. Por isso ela
    é barrada antes (robô, validador e o filtro `sana` da tela)."""
    mu, S = _caso(20, 23)
    S = S.to_numpy().copy()
    m = mu.to_numpy().copy()
    S[0, 0] = 140731.9 ** 2
    m[0] = 8154.99
    # o papel absurdo sai no primeiro passo; os outros 19 nunca saem dos
    # pesos iguais, seja qual for o lambda — todas as carteiras são a mesma
    ws = [np.array(js("otimizar_appjs", S.tolist(), m.tolist(), 0.15, lam, 900))
          for lam in (0.0, 5.0, 500.0)]
    for w in ws:
        assert np.allclose(w[1:], 1 / 19, atol=1e-4)
    assert np.allclose(ws[0], ws[2], atol=1e-3)


# ---------------------------------------------------------------------------
# 3. Retorno esperado: média exponencial com meia-vida de 1 ano (02/12/2026)
# ---------------------------------------------------------------------------
def test_meia_vida_do_retorno_igual_no_robo_e_no_site():
    import re
    from magicb3.config import Params
    fonte = (RAIZ / "web" / "public" / "app.js").read_text(encoding="utf-8")
    m = re.search(r"const MEIA_VIDA_MU = (\d+);", fonte)
    assert m and int(m.group(1)) == Params().meia_vida_retorno_dias == 252
    assert "muEwma(X, LAMBDA_MU)" in fonte          # o backtest usa a mesma


def test_meia_vida_vale_metade_do_peso():
    lam = optimizer.lambda_da_meia_vida(252)
    assert lam ** 252 == pytest.approx(0.5)
    r = _retornos(p=5)
    mu, _ = optimizer.estimar(r, "ewma", "ledoit_wolf", 252)
    pd.testing.assert_series_equal(mu, optimizer.mu_ewma(r, lam))
    # sem meia-vida continua o padrão antigo (a Simulação depende dele)
    mu97, _ = optimizer.estimar(r, "ewma", "ledoit_wolf")
    pd.testing.assert_series_equal(mu97, optimizer.mu_ewma(r))


@precisa_node
def test_media_exponencial_do_site_bate_com_a_do_robo():
    r = _retornos(p=6)
    lam = optimizer.lambda_da_meia_vida(252)
    # o backtest do site chama muEwma(X, LAMBDA_MU); sem lambda, é o padrão 0,97
    js_mu = js("appjs:muEwma", r.to_numpy().tolist(), lam)
    np.testing.assert_allclose(js_mu, optimizer.mu_ewma(r, lam).to_numpy(), rtol=1e-12)
