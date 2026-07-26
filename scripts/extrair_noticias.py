#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Recolha de notícias sobre migração e asilo a partir de fontes em formato RSS.

Secretaria-Geral do Governo
Direção de Serviços de Suporte à Decisão
Unidade de Pesquisa e Estatísticas

O script grava apenas o título, a fonte, a data de publicação e a hiperligação
de cada notícia. Não guarda o texto dos artigos, resumos nem imagens, para não
reproduzir conteúdo protegido por direitos de autor. O painel remete sempre
para o sítio de origem.

A recolha corre no servidor, à semelhança da extração de dados estatísticos.
O navegador não consegue ler estas fontes diretamente, porque a generalidade
dos servidores de notícias não autoriza pedidos de outros domínios.

Execução:
    python scripts/extrair_noticias.py
    python scripts/extrair_noticias.py --verboso
"""

from __future__ import annotations

import argparse
import datetime as dt
import email.utils
import html
import json
import pathlib
import re
import sys
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

PASTA_DADOS = pathlib.Path(__file__).resolve().parent.parent / "data"
TEMPO_LIMITE = 45
AGENTE = "Mozilla/5.0 (compatible; SGGov-DSSD-UPE/1.0; monitorizacao institucional)"

JANELA_DIAS = 45      # notícias mais antigas são descartadas
MAXIMO_TOTAL = 40     # limite de itens gravados
MAXIMO_POR_FONTE = 15

BASE_GOOGLE = "https://news.google.com/rss/search"
LOCALIZACAO = {"hl": "pt-PT", "gl": "PT", "ceid": "PT:pt-150"}


def pesquisa_google(consulta: str) -> str:
    parametros = {"q": consulta}
    parametros.update(LOCALIZACAO)
    return f"{BASE_GOOGLE}?{urllib.parse.urlencode(parametros)}"


# Cada entrada define um tema de monitorização. Ajuste as consultas conforme
# as necessidades do serviço; os títulos aparecem como etiqueta no painel.
FONTES: list[dict] = [
    {"tema": "Imigração em Portugal", "url": pesquisa_google("imigração Portugal when:45d")},
    {"tema": "Asilo e proteção internacional", "url": pesquisa_google('asilo OR "proteção internacional" Portugal when:45d')},
    {"tema": "Agência para a Integração, Migrações e Asilo", "url": pesquisa_google("AIMA migrações when:45d")},
    {"tema": "Política migratória europeia", "url": pesquisa_google('"pacto migração" OR "política migratória" União Europeia when:45d')},
]


# ---------------------------------------------------------------------------
# Leitura e análise das fontes
# ---------------------------------------------------------------------------


def obter(url: str) -> bytes:
    pedido = urllib.request.Request(url, headers={"User-Agent": AGENTE})
    with urllib.request.urlopen(pedido, timeout=TEMPO_LIMITE) as resposta:
        return resposta.read()


def texto(elemento, caminho: str, espacos: dict | None = None) -> str:
    achado = elemento.find(caminho, espacos or {})
    if achado is None or achado.text is None:
        return ""
    return html.unescape(achado.text).strip()


def converter_data(bruta: str) -> str | None:
    """Aceita datas RFC 822 (RSS) e ISO 8601 (Atom)."""
    if not bruta:
        return None
    try:
        return email.utils.parsedate_to_datetime(bruta).astimezone(dt.timezone.utc).isoformat()
    except (TypeError, ValueError):
        pass
    try:
        return dt.datetime.fromisoformat(bruta.replace("Z", "+00:00")).astimezone(dt.timezone.utc).isoformat()
    except ValueError:
        return None


def separar_fonte(titulo: str, fonte: str) -> tuple[str, str]:
    """
    O Google Notícias acrescenta " - Publicação" ao fim do título.
    Devolve o título sem esse sufixo e o nome da publicação.
    """
    if fonte:
        sufixo = f" - {fonte}"
        if titulo.endswith(sufixo):
            titulo = titulo[: -len(sufixo)]
        return titulo.strip(), fonte
    partes = titulo.rsplit(" - ", 1)
    if len(partes) == 2 and 2 < len(partes[1]) < 45:
        return partes[0].strip(), partes[1].strip()
    return titulo.strip(), ""


def analisar(conteudo: bytes) -> list[dict]:
    """Extrai os itens de um documento RSS 2.0 ou Atom."""
    raiz = ET.fromstring(conteudo)
    ATOM = {"a": "http://www.w3.org/2005/Atom"}
    itens: list[dict] = []

    nos = raiz.findall(".//item")
    if nos:  # RSS 2.0
        for no in nos:
            titulo = texto(no, "title")
            if not titulo:
                continue
            titulo, fonte = separar_fonte(titulo, texto(no, "source"))
            itens.append({
                "titulo": titulo,
                "fonte": fonte,
                "publicado": converter_data(texto(no, "pubDate")),
                "ligacao": texto(no, "link"),
            })
        return itens

    for no in raiz.findall(".//a:entry", ATOM):  # Atom
        titulo = texto(no, "a:title", ATOM)
        if not titulo:
            continue
        ligacao = no.find("a:link", ATOM)
        titulo, fonte = separar_fonte(titulo, "")
        itens.append({
            "titulo": titulo,
            "fonte": fonte,
            "publicado": converter_data(texto(no, "a:updated", ATOM) or texto(no, "a:published", ATOM)),
            "ligacao": ligacao.get("href", "") if ligacao is not None else "",
        })
    return itens


def normalizar(titulo: str) -> str:
    """Chave de comparação usada para eliminar repetições entre fontes."""
    sem_acentos = unicodedata.normalize("NFKD", titulo.lower())
    sem_acentos = "".join(c for c in sem_acentos if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", sem_acentos).strip()


# ---------------------------------------------------------------------------
# Execução
# ---------------------------------------------------------------------------


def main() -> int:
    analisador = argparse.ArgumentParser(description=__doc__)
    analisador.add_argument("--verboso", action="store_true", help="mostrar os endereços consultados")
    argumentos = analisador.parse_args()

    PASTA_DADOS.mkdir(parents=True, exist_ok=True)
    limite = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=JANELA_DIAS)

    recolhidas: list[dict] = []
    vistas: set[str] = set()
    registo_fontes: list[dict] = []

    for fonte in FONTES:
        print(f"A consultar «{fonte['tema']}» …")
        if argumentos.verboso:
            print(f"  → {fonte['url']}")
        try:
            itens = analisar(obter(fonte["url"]))
        except (urllib.error.URLError, urllib.error.HTTPError, ET.ParseError, ValueError) as erro:
            print(f"  ✗ falhou: {erro}", file=sys.stderr)
            registo_fontes.append({"tema": fonte["tema"], "url": fonte["url"], "itens": 0, "estado": str(erro)})
            continue

        guardados = 0
        for item in itens:
            if guardados >= MAXIMO_POR_FONTE:
                break
            if not item["titulo"] or not item["ligacao"]:
                continue
            if item["publicado"]:
                quando = dt.datetime.fromisoformat(item["publicado"])
                if quando < limite:
                    continue
            chave = normalizar(item["titulo"])
            if not chave or chave in vistas:
                continue
            vistas.add(chave)
            item["tema"] = fonte["tema"]
            recolhidas.append(item)
            guardados += 1

        print(f"  ✓ {guardados} notícias retidas de {len(itens)} lidas")
        registo_fontes.append({"tema": fonte["tema"], "url": fonte["url"], "itens": guardados, "estado": "ok"})

    recolhidas.sort(key=lambda n: n["publicado"] or "", reverse=True)
    recolhidas = recolhidas[:MAXIMO_TOTAL]

    resultado = {
        "meta": {
            "extraido_em": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "n_noticias": len(recolhidas),
            "janela_dias": JANELA_DIAS,
            "fontes": registo_fontes,
            "nota": (
                "Apenas título, fonte, data e hiperligação. O painel não reproduz "
                "o texto das notícias e remete a leitura para o sítio de origem."
            ),
        },
        "noticias": recolhidas,
    }

    (PASTA_DADOS / "noticias.json").write_text(
        json.dumps(resultado, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    print(f"\nConcluído. {len(recolhidas)} notícias gravadas em {PASTA_DADOS / 'noticias.json'}.")
    return 0 if recolhidas else 1


if __name__ == "__main__":
    raise SystemExit(main())
