# Painel Imigração — Portugal

Painel analítico da Unidade de Pesquisa e Estatísticas, da Direção de Serviços de Suporte à
Decisão, na Secretaria-Geral do Governo.

Parte dos indicadores atualiza-se automaticamente a partir da interface de programação do
Eurostat. A restante mantém a periodicidade da fonte original. O painel assinala sempre qual é
qual.

---

## Como funciona

O GitHub Pages serve ficheiros estáticos e não executa código no servidor. Consultar as fontes
diretamente a partir do navegador esbarraria nas restrições de partilha de recursos entre
origens diferentes, conhecidas por CORS. A recolha faz-se, por isso, do lado do servidor.

```
GitHub Actions (dias úteis, 6h00 UTC)
        │
        ├─ scripts/extrair_dados.py     →  consulta o Eurostat
        ├─ scripts/extrair_noticias.py  →  consulta as fontes em formato RSS
        │
        ├─ data/*.json                  →  gravado no repositório
        │
        └─ index.html                   →  lê data/*.json no navegador
```

Esta arquitetura traz quatro vantagens:

- nenhuma chave ou credencial fica exposta no navegador
- as restrições de origem cruzada deixam de se colocar, porque quem consulta as fontes é o
  servidor do GitHub
- cada recolha fica registada no histórico do repositório, o que constitui um arquivo temporal
  sem infraestrutura adicional
- o painel abre e funciona mesmo quando uma recolha falha

---

## Dados estatísticos

### O que atualiza automaticamente

| Indicador | Conjunto Eurostat | Periodicidade |
|---|---|---|
| Requerentes de asilo, série mensal | `migr_asyappctzm` | mensal |
| Pedidos pendentes no fim do mês | `migr_asypenctzm` | mensal |
| Requerentes de asilo, série anual | `migr_asyappctza` | anual |
| Decisões de primeira instância | `migr_asydcfsta` | anual |
| Primeiros títulos de residência | `migr_resfirst` | anual |

### O que não atualiza automaticamente

A Agência para a Integração, Migrações e Asilo (AIMA) não disponibiliza uma interface de
programação. Publica o Relatório de Migrações e Asilo em formato PDF, uma vez por ano. Mantêm-se
em atualização manual anual:

- a distribuição geográfica por distrito e por concelho
- a proteção temporária e os grupos vulneráveis
- o total de cidadãos estrangeiros com título de residência
- o Radar de Qualidade da Proteção Internacional, série de 2017 a 2024

### Não sobrepor as duas fontes

Os valores da AIMA resultam de registo administrativo. Os do Eurostat resultam de estatística
harmonizada ao nível europeu. Os totais divergem, o desvio acentuou-se a partir de 2022, e as
séries não devem ser somadas nem usadas indistintamente no mesmo indicador. O painel apresenta
os dados do Eurostat num bloco próprio, com uma nota de comparabilidade visível.

---

## Notícias

O script `scripts/extrair_noticias.py` lê quatro fontes em formato RSS, definidas na lista
`FONTES`, e grava `data/noticias.json`.

**Guarda apenas o título, a fonte, a data e a hiperligação.** Não guarda o texto dos artigos,
resumos nem imagens. O painel apresenta os títulos e remete a leitura para o sítio de origem.
Esta restrição é deliberada e não deve ser alterada sem verificar previamente os direitos de
utilização das publicações envolvidas.

O script elimina repetições entre fontes, descarta notícias com mais de 45 dias e retém, no
máximo, 40 títulos.

### Limitações da fonte

As consultas usam o agregador do Google Notícias, que não exige autenticação mas tem limites
conhecidos:

- devolve cerca de 100 itens por consulta, sem paginação
- as hiperligações apontam para o agregador e não diretamente para a publicação
- os resultados não são imediatos, pelo que a designação "tempo real" não se aplica

Por esse motivo, a secção passou a chamar-se **Notícias — Monitorização de Fontes Abertas**.
Se o serviço vier a dispor de acesso programático à ferramenta de monitorização já contratada
pela Secretaria-Geral do Governo, essa passa a ser a fonte institucional adequada, e o
agregador fica como recurso complementar.

---

## Primeira execução

```bash
git clone <repositório>
cd <repositório>
python scripts/extrair_dados.py --verboso
python scripts/extrair_noticias.py --verboso
```

Cada script imprime o que recolheu. Abra depois o painel através de um servidor local. Abrir o
ficheiro diretamente do disco impede a leitura da pasta `data/`:

```bash
python -m http.server 8000
# http://localhost:8000
```

### Verificações a fazer nesta primeira execução

Os códigos de dimensão dos filtros do Eurostat — `asyl_app`, `decision`, `citizen` e `unit` —
foram definidos a partir da documentação dos conjuntos e não foram confirmados contra uma
resposta real. Se um conjunto devolver zero observações, o script indica-o e mostra o endereço
consultado. Confirme então os códigos na página do conjunto no Data Browser do Eurostat e
corrija a lista `EXTRACOES` em `scripts/extrair_dados.py`.

O mesmo se aplica às consultas de notícias. Se uma fonte devolver zero títulos, ajuste a
expressão de pesquisa na lista `FONTES` em `scripts/extrair_noticias.py`.

Confronte também os primeiros valores extraídos com os do Relatório de Migrações e Asilo. A
diferença entre as duas fontes é esperada, mas convém confirmar que tem a ordem de grandeza
prevista e não resulta de um filtro mal construído.

---

## Publicação no GitHub Pages

1. Em `Settings → Pages`, escolha `Deploy from a branch`, ramo `main`, pasta `/ (root)`.
2. Em `Settings → Actions → General → Workflow permissions`, selecione **Read and write
   permissions**. Sem esta autorização, o fluxo não consegue gravar os dados recolhidos.
3. Execute o fluxo uma vez a partir de `Actions → Atualizar dados do painel → Run workflow`.

O fluxo corre nos dias úteis, às 6h00 UTC. A recolha de notícias justifica a cadência diária.
Os dados do Eurostat mudam poucas vezes por mês, mas só geram um novo registo quando os valores
mudam de facto, pelo que o histórico se mantém legível.

---

## Camada de exploração em Streamlit

O ficheiro `streamlit_app.py` reutiliza o módulo de extração, mas consulta o Eurostat em
direto, com memória temporária de doze horas. Serve para explorar os conjuntos e não substitui
o painel:

```bash
pip install -r requirements.txt
streamlit run streamlit_app.py
```

---

## Estrutura

```
index.html                              painel
scripts/extrair_dados.py                extração estatística e descodificação JSON-stat
scripts/extrair_noticias.py             recolha de notícias em formato RSS
.github/workflows/atualizar-dados.yml   fluxo agendado
data/                                   ficheiros gerados; não editar à mão
streamlit_app.py                        camada de exploração
```

Cada ficheiro em `data/` inclui um bloco `meta` com a origem, o endereço consultado, a data de
atualização declarada pela fonte e a data de recolha. No rodapé do painel, a data do conteúdo
editorial aparece separada da data da última recolha automática.

---

## Convenções de escrita

O painel e esta documentação seguem o Livro de Estilo da Secretaria-Geral do Governo. Em
particular:

- os milhares separam-se por espaço e os decimais por vírgula, tanto no texto como nos gráficos
- as percentagens escrevem-se coladas ao símbolo
- as datas escrevem-se por extenso
- as siglas surgem por extenso na primeira ocorrência
- o tratamento é formal, com recurso ao imperativo ou a construções impessoais

A formatação numérica está concentrada na função `fmtNum` do painel. Altere-a aí, e não em cada
indicador.
