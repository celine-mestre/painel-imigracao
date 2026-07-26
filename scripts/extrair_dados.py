#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Extração automática de dados de migração e asilo (Portugal) a partir da API
de disseminação do Eurostat.

Secretaria-Geral do Governo (SGGov)
Direção de Serviços de Suporte à Decisão (DSSD)
Unidade de Pesquisa e Estatísticas (UPE)

O script grava um ficheiro JSON por conjunto de dados na pasta `data/`, sempre
com um bloco `meta` que regista a proveniência: código do conjunto, endereço
consultado, data de atualização declarada pelo Eurostat e data de extração.
Nenhum valor é gravado sem essa informação.

Execução local:
    python scripts/extrair_dados.py
    python scripts/extrair_dados.py --verboso
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import pathlib
import sys
import urllib.error
import urllib.parse
import urllib.request

# ---------------------------------------------------------------------------
# Configuração
# ---------------------------------------------------------------------------

BASE_URL = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data"
PASTA_DADOS = pathlib.Path(__file__).resolve().parent.parent / "data"
TEMPO_LIMITE = 90  # segundos
AGENTE = "SGGov-DSSD-UPE/1.0 (painel imigracao; extracao automatica)"

# Cada entrada descreve uma extração. Os filtros seguem os códigos de dimensão
# do Eurostat; ver a página do conjunto no Data Browser para os validar.
EXTRACOES: list[dict] = [
    {
        "ficheiro": "asilo_pedidos_mensal.json",
        "dataset": "migr_asyappctzm",
        "titulo": "Requerentes de asilo em Portugal — dados mensais",
        "filtros": {
            "geo": "PT",
            "citizen": "TOTAL",
            "sex": "T",
            "age": "TOTAL",
            "unit": "PER",
            "asyl_app": ["ASY_APP", "NASY_APP"],
            "lastTimePeriod": "48",
        },
        "chave_serie": "asyl_app",
    },
    {
        "ficheiro": "asilo_pendentes_mensal.json",
        "dataset": "migr_asypenctzm",
        "titulo": "Pedidos de asilo pendentes no fim do mês — Portugal",
        "filtros": {
            "geo": "PT",
            "citizen": "TOTAL",
            "sex": "T",
            "age": "TOTAL",
            "unit": "PER",
            "lastTimePeriod": "48",
        },
        "chave_serie": None,
    },
    {
        "ficheiro": "asilo_pedidos_anual.json",
        "dataset": "migr_asyappctza",
        "titulo": "Requerentes de asilo em Portugal — dados anuais",
        "filtros": {
            "geo": "PT",
            "citizen": "TOTAL",
            "sex": "T",
            "age": "TOTAL",
            "unit": "PER",
            "asyl_app": "ASY_APP",
            "sinceTimePeriod": "2017",
        },
        "chave_serie": None,
    },
    {
        "ficheiro": "asilo_decisoes_anual.json",
        "dataset": "migr_asydcfsta",
        "titulo": "Decisões de primeira instância sobre pedidos de asilo — Portugal",
        "filtros": {
            "geo": "PT",
            "citizen": "TOTAL",
            "sex": "T",
            "age": "TOTAL",
            "unit": "PER",
            "decision": ["TOTAL", "GENCONV", "SUB_PROT", "HUMSTAT", "REJECTED"],
            "sinceTimePeriod": "2017",
        },
        "chave_serie": "decision",
    },
    {
        "ficheiro": "titulos_residencia_anual.json",
        "dataset": "migr_resfirst",
        "titulo": "Primeiros títulos de residência emitidos — Portugal",
        "filtros": {
            "geo": "PT",
            "citizen": "TOTAL",
            "reason": "TOTAL",
            "duration": "TOTAL",
            "unit": "PER",
            "sinceTimePeriod": "2017",
        },
        "chave_serie": None,
    },
]


# ---------------------------------------------------------------------------
# Acesso à API
# ---------------------------------------------------------------------------


def construir_url(dataset: str, filtros: dict) -> str:
    """Constrói o endereço REST. Valores em lista geram parâmetros repetidos."""
    pares: list[tuple[str, str]] = [("format", "JSON"), ("lang", "EN")]
    for chave, valor in filtros.items():
        if isinstance(valor, (list, tuple)):
            pares.extend((chave, str(v)) for v in valor)
        else:
            pares.append((chave, str(valor)))
    return f"{BASE_URL}/{dataset}?{urllib.parse.urlencode(pares)}"


def obter(url: str) -> dict:
    pedido = urllib.request.Request(url, headers={"User-Agent": AGENTE})
    with urllib.request.urlopen(pedido, timeout=TEMPO_LIMITE) as resposta:
        return json.loads(resposta.read().decode("utf-8"))


# ---------------------------------------------------------------------------
# Descodificação JSON-stat 2.0
# ---------------------------------------------------------------------------


def descodificar_jsonstat(documento: dict) -> list[dict]:
    """
    Converte uma resposta JSON-stat 2.0 numa lista de observações.

    O formato guarda os valores num cubo achatado: a posição de cada valor
    resulta do produto das dimensões declaradas em `id` / `size`. Esta função
    reconstrói as coordenadas de cada posição preenchida.
    """
    dimensoes: list[str] = documento.get("id", [])
    tamanhos: list[int] = documento.get("size", [])
    valores = documento.get("value", {})

    if not dimensoes or not tamanhos:
        return []

    # Para cada dimensão, ordenar as categorias pelo índice declarado.
    categorias: dict[str, list[str]] = {}
    rotulos: dict[str, dict[str, str]] = {}
    for nome in dimensoes:
        bloco = documento.get("dimension", {}).get(nome, {}).get("category", {})
        indice = bloco.get("index", {})
        if isinstance(indice, dict):
            ordenadas = sorted(indice, key=lambda k: indice[k])
        else:  # algumas dimensões vêm como lista simples
            ordenadas = list(indice)
        categorias[nome] = ordenadas
        rotulos[nome] = bloco.get("label", {}) or {}

    # Multiplicadores posicionais (ordem row-major, da última dimensão para a primeira).
    multiplicadores = [1] * len(tamanhos)
    for i in range(len(tamanhos) - 2, -1, -1):
        multiplicadores[i] = multiplicadores[i + 1] * tamanhos[i + 1]

    # `value` pode vir como dicionário esparso ou como lista densa.
    if isinstance(valores, list):
        iterador = ((i, v) for i, v in enumerate(valores) if v is not None)
    else:
        iterador = ((int(k), v) for k, v in valores.items() if v is not None)

    observacoes: list[dict] = []
    for posicao, valor in iterador:
        registo: dict = {}
        resto = posicao
        for i, nome in enumerate(dimensoes):
            idx, resto = divmod(resto, multiplicadores[i])
            try:
                codigo = categorias[nome][idx]
            except (IndexError, KeyError):
                codigo = str(idx)
            registo[nome] = codigo
            if nome not in ("time", "geo", "freq"):
                registo[f"{nome}_rotulo"] = rotulos[nome].get(codigo, codigo)
        registo["valor"] = valor
        observacoes.append(registo)

    observacoes.sort(key=lambda r: (r.get("time", ""), r.get("valor", 0)))
    return observacoes


def organizar_series(observacoes: list[dict], chave_serie: str | None) -> dict:
    """Reorganiza as observações em séries temporais prontas a desenhar."""
    if chave_serie is None:
        return {
            "total": {
                "periodos": [o["time"] for o in observacoes],
                "valores": [o["valor"] for o in observacoes],
            }
        }

    series: dict[str, dict] = {}
    for o in observacoes:
        codigo = o.get(chave_serie, "?")
        entrada = series.setdefault(
            codigo,
            {"rotulo": o.get(f"{chave_serie}_rotulo", codigo), "periodos": [], "valores": []},
        )
        entrada["periodos"].append(o["time"])
        entrada["valores"].append(o["valor"])
    return series


# ---------------------------------------------------------------------------
# Execução
# ---------------------------------------------------------------------------


def executar_extracao(config: dict, verboso: bool) -> dict:
    url = construir_url(config["dataset"], config["filtros"])
    if verboso:
        print(f"  → {url}")

    documento = obter(url)
    observacoes = descodificar_jsonstat(documento)

    if not observacoes:
        raise ValueError(
            f"O conjunto {config['dataset']} respondeu sem observações. "
            "Confirme os códigos de dimensão no Data Browser do Eurostat."
        )

    resultado = {
        "meta": {
            "titulo": config["titulo"],
            "dataset": config["dataset"],
            "fonte": documento.get("source", "Eurostat"),
            "rotulo_fonte": documento.get("label", ""),
            "url_consulta": url,
            "atualizacao_fonte": documento.get("updated"),
            "extraido_em": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "n_observacoes": len(observacoes),
            "periodo_inicial": observacoes[0].get("time"),
            "periodo_final": max(o.get("time", "") for o in observacoes),
        },
        "series": organizar_series(observacoes, config["chave_serie"]),
    }

    destino = PASTA_DADOS / config["ficheiro"]
    destino.write_text(
        json.dumps(resultado, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return resultado["meta"]


def main() -> int:
    analisador = argparse.ArgumentParser(description=__doc__)
    analisador.add_argument("--verboso", action="store_true", help="mostrar os endereços consultados")
    argumentos = analisador.parse_args()

    PASTA_DADOS.mkdir(parents=True, exist_ok=True)

    resumo: list[dict] = []
    falhas: list[dict] = []

    for config in EXTRACOES:
        print(f"A extrair {config['dataset']} …")
        try:
            meta = executar_extracao(config, argumentos.verboso)
        except (urllib.error.URLError, urllib.error.HTTPError, ValueError, KeyError) as erro:
            print(f"  ✗ falhou: {erro}", file=sys.stderr)
            falhas.append({"dataset": config["dataset"], "erro": str(erro)})
            continue
        print(
            f"  ✓ {meta['n_observacoes']} observações "
            f"({meta['periodo_inicial']} a {meta['periodo_final']})"
        )
        resumo.append(meta)

    # Um único ficheiro de controlo, lido pelo rodapé do painel.
    controlo = {
        "extraido_em": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "conjuntos": resumo,
        "falhas": falhas,
        "responsavel": "SGGov · DSSD · UPE",
    }
    (PASTA_DADOS / "_controlo.json").write_text(
        json.dumps(controlo, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    if falhas:
        print(f"\nConcluído com {len(falhas)} falha(s).", file=sys.stderr)
        # Falha parcial não invalida a execução: os restantes ficheiros ficam atualizados.
        return 0 if resumo else 1

    print(f"\nConcluído. {len(resumo)} conjuntos atualizados em {PASTA_DADOS}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
