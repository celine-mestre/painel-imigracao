# -*- coding: utf-8 -*-
"""
Camada exploratória do Painel Imigração — SGGov · DSSD · UPE

Reutiliza o mesmo módulo de extração usado pelo fluxo do GitHub Actions.
Ao contrário do painel em HTML, aqui existe servidor: as chamadas à API
podem ser feitas em direto, com cache.

Execução:  streamlit run streamlit_app.py
"""

import importlib.util
import json
import pathlib

import pandas as pd
import streamlit as st

RAIZ = pathlib.Path(__file__).resolve().parent

_spec = importlib.util.spec_from_file_location("extrair", RAIZ / "scripts" / "extrair_dados.py")
extrair = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(extrair)

st.set_page_config(page_title="Painel Imigração — exploração", layout="wide")


@st.cache_data(ttl=60 * 60 * 12, show_spinner="A consultar o Eurostat…")
def obter_serie(indice: int) -> tuple[dict, pd.DataFrame]:
    """Consulta a API em direto e devolve os metadados e as observações."""
    config = extrair.EXTRACOES[indice]
    url = extrair.construir_url(config["dataset"], config["filtros"])
    documento = extrair.obter(url)
    observacoes = extrair.descodificar_jsonstat(documento)
    meta = {
        "dataset": config["dataset"],
        "titulo": config["titulo"],
        "url": url,
        "atualizacao_fonte": documento.get("updated"),
    }
    return meta, pd.DataFrame(observacoes)


st.title("Painel Imigração — camada de exploração")
st.caption(
    "Secretaria-Geral do Governo · Direção de Serviços de Suporte à Decisão · "
    "Unidade de Pesquisa e Estatísticas"
)

etiquetas = [f"{c['titulo']}  ({c['dataset']})" for c in extrair.EXTRACOES]
escolha = st.selectbox("Conjunto de dados", range(len(etiquetas)), format_func=etiquetas.__getitem__)

if st.button("Forçar nova consulta"):
    st.cache_data.clear()

try:
    meta, df = obter_serie(escolha)
except Exception as erro:  # noqa: BLE001 — mostrar o erro ao utilizador é o comportamento desejado
    st.error(f"Não foi possível consultar o Eurostat: {erro}")
    st.stop()

col1, col2 = st.columns(2)
col1.metric("Observações", len(df))
col2.metric("Atualização da fonte", (meta["atualizacao_fonte"] or "—")[:10])

if not df.empty and "time" in df:
    colunas_serie = [c for c in df.columns if c.endswith("_rotulo")]
    if colunas_serie:
        tabela = df.pivot_table(index="time", columns=colunas_serie[0], values="valor", aggfunc="sum")
    else:
        tabela = df.set_index("time")[["valor"]]
    st.line_chart(tabela)
    st.dataframe(tabela, use_container_width=True)

with st.expander("Proveniência"):
    st.code(meta["url"], language="text")
    st.json(meta)

st.divider()
st.caption(
    "Estes valores provêm do Eurostat e não substituem os do Relatório de Migrações e Asilo "
    "da Agência para a Integração, Migrações e Asilo (AIMA). As duas fontes seguem métodos de "
    "apuramento distintos e os totais não são diretamente comparáveis."
)
