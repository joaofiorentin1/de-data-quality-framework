# dq-framework

Um **framework de validação e observabilidade de qualidade de dados** leve e com poucas
dependências para pipelines de dados — construído do zero para mostrar como detectar dados ruins
*antes* que se propaguem, bloquear um pipeline com base nisso e gerar um relatório que uma pessoa
(ou quem estiver de plantão) consiga de fato ler.

Ele valida um dataset sintético de e-commerce (`customers` / `orders`) com **problemas de
qualidade injetados de propósito**: nulos em campos obrigatórios, chaves primárias duplicadas,
valores fora do intervalo, integridade referencial quebrada, valores categóricos inválidos, dados
desatualizados e schema drift (uma coluna renomeada + uma coluna nova não anunciada em um lote
posterior). O framework detecta tudo isso, de ponta a ponta.

## Arquitetura

```
                 ┌─────────────────────┐
                 │   Fonte(s) de dados │   CSV hoje; troque data_loader.py por
                 │  (data/raw/*.csv)   │   Parquet / uma query no warehouse depois
                 └──────────┬──────────┘
                            │
                            ▼
                 ┌─────────────────────┐
                 │  Contrato de dados   │   contracts/*.yaml -> Pydantic models
                 │  (conform. de schema)│   detecta drift: colunas ausentes/extras/
                 └──────────┬──────────┘   renomeadas, tipos divergentes
                            │
                            ▼
                 ┌─────────────────────┐
                 │  Motor de checks     │   not_null, unique, in_range,
                 │  (configs/*.yaml)    │   referential_integrity, freshness,
                 │                      │   row_count_within_bounds
                 └──────────┬──────────┘
                            │
                            ▼
                 ┌─────────────────────┐
                 │  Relatório / Gate    │   relatório JSON + Markdown + HTML
                 │  (dq_framework.cli)  │   exit code 0/1/2 para gate no CI
                 └──────────┬──────────┘   "alerta" via log em falha crítica
                            │
                 ┌──────────┴──────────┐
                 ▼                     ▼
           CI / Airflow          Relatório     
           gate do pipeline      legível (md/html)
```

Os dados fluem em uma única direção, de cima para baixo: **fonte → validação do contrato → motor
de checks → relatório/gate**. Cada etapa produz uma saída estruturada que a próxima etapa (ou uma
pessoa) consegue consumir; nada é um simples booleano.

## O que vem no pacote

| Componente | Arquivo(s) | Responsabilidade |
|---|---|---|
| Abstração `DataQualityCheck` | `src/dq_framework/checks.py` | Classe base + 7 checks prontos, cada um retornando um `CheckResult` estruturado (passou/falhou, severidade, número de linhas afetadas, exemplos — nunca só um bool) |
| Contratos de dados | `src/dq_framework/contracts.py`, `contracts/*.yaml` | Definições de schema por dataset com Pydantic; detecção explícita de schema drift |
| Motor orientado a configuração | `src/dq_framework/config.py`, `src/dq_framework/engine.py` | Carrega um YAML de configuração, conecta o contrato + os checks declarados, executa e agrega um `DatasetReport` |
| Relatórios | `src/dq_framework/report.py` | Gera relatórios JSON / Markdown / HTML; emite uma mensagem de "alerta" via log |
| CLI | `src/dq_framework/cli.py`, `__main__.py` | `python -m dq_framework validate --config ...` — o ponto de entrada do gate do pipeline |
| Dados de exemplo + injeções | `scripts/generate_sample_data.py` | Gerador determinístico de dados sintéticos (Faker, seed fixa) com problemas realistas de DQ embutidos |
| Testes | `tests/` | Testes unitários por tipo de check (incl. casos de borda de dataset vazio / tudo nulo) + um teste de integração com as fixtures reais de dados ruins injetados |
| CI | `.github/workflows/ci.yml` | ruff + pytest; depois executa a própria CLI nos dados de exemplo e verifica que ela falha exatamente onde esperado |

## Checks implementados

| Check | Chave do tipo | O que detecta |
|---|---|---|
| Não nulo | `not_null` | Campos obrigatórios com valores nulos/ausentes |
| Único | `unique` | Chaves primárias/únicas duplicadas |
| Dentro do intervalo | `in_range` | Valores numéricos fora de um `[min, max]` válido |
| Integridade referencial | `referential_integrity` | Chaves estrangeiras órfãs (também reutilizado para validar "valores permitidos" categóricos — veja Decisões de design) |
| Atualidade | `freshness` | Dados desatualizados / atrasados (timestamp mais recente mais antigo que um SLA) |
| Contagem de linhas dentro dos limites | `row_count_within_bounds` | Lotes inesperadamente pequenos/grandes (cargas parciais silenciosas, lotes carregados em duplicidade) |
| Conformidade de schema | `schema_conformance` | Schema drift: colunas ausentes, colunas inesperadas/renomeadas, tipos divergentes do contrato |

Todo check retorna um `CheckResult` com: `passed`, `severity` (`critical` / `warning` / `info`),
`total_rows`, `failed_rows`, `failure_rate`, uma `message` legível e até 5 `examples` concretos de
linhas com falha — o suficiente para depurar a falha só com o relatório.

## Instalação e uso

```bash
# 1. Cria um venv e instala (modo editável + deps de dev)
make install                 # ou: python -m venv .venv && .venv/bin/pip install -e ".[dev]"

# 2. Gera os dados sintéticos de exemplo (determinístico, com seed)
make data                    # ou: .venv/bin/python scripts/generate_sample_data.py

# 3. Lint e testes
make lint
make test

# 4. Executa o gate de DQ em um dataset
make validate-customers      # grava reports/customers/{report.json,report.md,report.html}
make validate-orders
make validate-batch2         # demonstra a detecção de schema drift

# Chamada equivalente direto na CLI:
.venv/bin/python -m dq_framework validate \
    --config configs/orders_checks.yaml \
    --output reports/orders \
    --fail-on critical         # ou: warning | none
```

Exit codes (o que um job de CI / `PythonOperator` do Airflow / post-hook do dbt verificaria):

| Exit code | Significado |
|---|---|
| `0` | Todos os checks passaram |
| `1` | Apenas falhas de nível warning/info (não bloqueiam, mas ficam visíveis) |
| `2` | Pelo menos uma falha **critical** — o pipeline deve ser bloqueado |

### Exemplo de relatório (resumido, de `make validate-customers`)

```
# Data Quality Report: `customers`

- Row count: 505  |  Column count: 6
- Overall status: FAILED (critical issues present)
- Checks: 6 total, 3 passed, 3 failed
- Failures by severity: 2 critical, 1 warning, 0 info

| Status | Check                | Column       | Severity | Failed/Total | Failure % |
|--------|----------------------|--------------|----------|---------------|-----------|
| PASS   | schema_conformance    | -            | critical | 0/505         | 0.00%     |
| PASS   | not_null:customer_id  | customer_id  | critical | 0/505         | 0.00%     |
| FAIL   | unique:customer_id    | customer_id  | critical | 10/505        | 1.98%     |
| FAIL   | not_null:email        | email        | warning  | 11/505        | 2.18%     |
| FAIL   | in_range:age          | age          | critical | 6/505         | 1.19%     |
```

...além de uma seção "Sample Failing Rows" com as linhas problemáticas em JSON, e um
`report.json` / `report.html` com os mesmos dados, legíveis por máquina e por pessoas,
respectivamente. A execução também emite um alerta via log, por exemplo:

```
ERROR dq_framework: DQ ALERT [customers]: 2 CRITICAL check(s) failed out of 6 ...
ERROR dq_framework:   - CRITICAL unique:customer_id: Column 'customer_id' has 10 row(s) ...
```

## Decisões de design e trade-offs (Design Decisions)

**Por que construir um framework leve em vez de usar Great Expectations / testes do dbt?**
Great Expectations é a escolha certa para uma organização grande que padroniza DQ entre muitos
times — traz uma biblioteca enorme de expectations, um site de Data Docs e integrações prontas.
Para um projeto de portfólio, porém, esse escopo esconde a engenharia interessante (a abstração de
checks, o tratamento de contratos, a lógica de gate) debaixo de configuração e cerimônia de
framework. Um motor de ~600 linhas feito à mão demonstra o *design* de um sistema de DQ — a
abstração `DataQualityCheck`, resultados estruturados, gate por severidade, contratos explícitos —
com mais clareza do que conectar a DSL de outra pessoa. Os testes do dbt (`unique`, `not_null`,
`accepted_values`, testes de relacionamento) resolvem o mesmo problema, mas só para dados que já
estão no warehouse e modelados no dbt; este framework foi feito para rodar *antes* dessa fronteira,
por exemplo validando um extrato bruto de CSV/API antes mesmo da carga.

**Por que pandas em vez de Polars/Spark?** Dados em escala de portfólio (de milhares a poucos
milhões de linhas) não precisam de computação distribuída, e o pandas mantém a implementação dos
checks legível. A fronteira do `data_loader.py` é fina de propósito — trocar por Polars, DuckDB ou
um `SELECT` em uma tabela do warehouse é uma mudança localizada, não uma reescrita.

**Por que reutilizar `ReferentialIntegrityCheck` para validar "valores permitidos" categóricos?**
"Este valor pertence a um conjunto permitido?" é a mesma operação, venha o conjunto da chave
primária de outra tabela ou de uma lista estática (`pending, shipped, delivered, ...`). Em vez de
adicionar um tipo de check `allowed_values` redundante, o check de `status` em
`orders_checks.yaml` passa `ref_values` diretamente em vez de `ref_source`/`ref_column`. Uma
abstração, dois casos de uso — embora um `AllowedValuesCheck` dedicado talvez fosse mais claro em
escala maior; é uma troca consciente de DRY por facilidade de descoberta, que um time real revisaria.

**Modelo de severidade.** Três níveis (`critical` / `warning` / `info`) correspondem diretamente aos
exit codes da CLI (`--fail-on critical|warning|none`). Isso reflete como a maioria dos times opera
um gate de DQ: bloqueio total para dados que corromperiam tabelas downstream (nulos em PKs, FKs
quebradas, schema drift), mas apenas *exibir* sinais mais leves (um lote um pouco atrasado, alguns
e-mails nulos) sem parar o pipeline.

**Como isso se encaixaria em um pipeline real de Airflow/dbt.** O exit code da CLI é o contrato
inteiro: uma task `BashOperator`/`PythonOperator` do Airflow executando
`dq_framework validate --config ... --fail-on critical` entre uma task de `extract` e uma de `load`
(ou entre as camadas `stg_` e `mart_` do dbt) faz a DAG falhar exatamente onde um `dbt test`
faria, com a diferença de que consegue validar os dados *antes* de chegarem ao warehouse —
detectando schema drift ou quebras referenciais de um extrato de API/CSV no ponto mais cedo
possível, e não depois de uma carga cara. O relatório JSON foi pensado para ser enviado a um
repositório de metadados (ou a um XCom do Airflow) para acompanhar tendências entre execuções;
essa camada de persistência está fora do escopo aqui (veja abaixo), mas o formato do relatório já
foi desenhado com isso em mente.

**Fora do escopo (de propósito).** Sem execução distribuída, sem histórico persistido de metadados
de execução/dashboards de tendência, sem integração real de alertas (Slack/PagerDuty/e-mail) — a
função `emit_alert_log` é o ponto onde isso se conectaria, mas ligar um provedor real adiciona uma
dependência externa de que este repositório não precisa para demonstrar a engenharia central. Sem
profiling estatístico por coluna (variação de nulos ao longo do tempo, mudança de distribuição) —
essa é uma direção natural para a v2 (`freshness` e `row_count_within_bounds` são os únicos checks
"sensíveis a tendência" aqui, e ambos comparam com limites estáticos de configuração, não com
baselines históricos).

## Estrutura do repositório

```
.
├── contracts/                 # Contratos de dados (YAML -> pydantic DatasetContract)
├── configs/                   # Configs de validação por dataset (fonte + contrato + checks)
├── data/
│   ├── raw/                   # customers.csv / orders.csv gerados (com problemas injetados)
│   └── batches/               # Um "lote" posterior com schema drift injetado
├── scripts/generate_sample_data.py
├── src/dq_framework/
│   ├── checks.py               # Abstração DataQualityCheck + checks prontos
│   ├── contracts.py             # Modelos de contrato + conformidade de schema
│   ├── config.py                 # Leitura da config YAML
│   ├── engine.py                  # Orquestra contrato + checks -> DatasetReport
│   ├── data_loader.py               # Carga de CSV (troque por Parquet/warehouse depois)
│   ├── models.py                     # CheckResult / DatasetReport / Severity
│   ├── report.py                      # Geração de JSON/Markdown/HTML + log de alerta
│   └── cli.py                          # `python -m dq_framework validate ...`
├── tests/                     # testes unitários + de integração com pytest
└── .github/workflows/ci.yml   # ruff + pytest + demo da CLI nos dados de exemplo
```

## Licença

MIT — veja [LICENSE](LICENSE).
