# API RM Labore

API FastAPI para consultar rateios e eventos programados do RM Oracle e inserir eventos programados. A implantação usa Docker Compose, Oracle Linux 8 e `python-oracledb` em modo Thick com Oracle Instant Client.

## Porta e acesso

O Compose publica a porta `8766` apenas no IP interno `172.19.7.113`. A chave de API é obrigatória nas consultas.

```http
GET http://172.19.7.113:8766/api/v1/rateio-folha?codcoligada=1&codfilial=1&anocomp=2026&mes=12
X-API-Key: SUA_CHAVE
```

O proxy central Nginx encaminha `http://172.19.7.113:8800/api-rmlabore/` para o mesmo serviço. O Caddy também encaminha `https://automacao.andradedistribuidor.com.br/api-rmlabore/`; o certificado desse domínio precisa estar válido para uso normal por HTTPS. O acesso direto e o proxy Nginx usam HTTP na rede interna; use o proxy HTTPS quando o certificado for renovado. As regras estão em [`deployment/api-rmlabore.nginx`](deployment/api-rmlabore.nginx) e [`deployment/api-rmlabore.caddy`](deployment/api-rmlabore.caddy).

Documentação interativa: `http://172.19.7.113:8766/docs`. O esquema OpenAPI está em `http://172.19.7.113:8766/openapi.json`. Pelo proxy, use `/api-rmlabore/docs` e `/api-rmlabore/openapi.json`.

Para integrar outro projeto, consulte o [guia de consumo](docs/GUIA_CONSUMO_API_RM_LABORE.md).
Para uma referência única de todas as rotas, use [Acesso às APIs](docs/ACESSO_APIS.md).

## Configuração

Copie `.env.example` para `.env` no servidor e preencha `API_KEY`, `ORACLE_USER`, `ORACLE_PASSWORD` e `ORACLE_DSN`. O `.env` não é versionado nem incluído na imagem. `ORACLE_DSN` deve usar `HOST:PORT/SERVICE_NAME`.

O cliente Oracle é inicializado em modo Thick antes da conexão. O pacote Instant Client instalado na imagem fica no caminho de bibliotecas do sistema. A variável opcional `ORACLE_CLIENT_LIB_DIR` pode indicar um diretório concreto se a instalação for alterada; não use `*` nesse valor. A conta RM usada inicialmente exige modo Thick por ter um verificador de senha antigo.

## Implantação

No servidor, na pasta do projeto:

```bash
docker compose config
docker compose up -d --build
docker compose ps
docker compose logs --tail=100 api-rmlabore
```

O serviço reinicia automaticamente, tem healthcheck em `/health`, e grava logs da aplicação no volume `./logs`. Também é possível acompanhar os logs com `docker compose logs -f api-rmlabore`. O arquivo `.env` deve ficar legível apenas para a conta que executa o Compose. O exemplo de configuração usa `TZ=America/Maceio`.

## Endpoints

### `GET /health`

Retorna o estado do processo sem acessar o banco.

### `GET /api/v1/rateio-folha`

Filtros obrigatórios: `codcoligada`, `codfilial`, `anocomp` e `mes` (1 a 12). A consulta usa bind variables Oracle. A resposta contém `total` e `data`; as colunas retornadas são `CODCOLIGADA`, `CODFILIAL`, `FILIAL_WINTHOR`, `CODSECAO`, `CCUSTO`, `PROVENTOS`, `HORASX`, `AJ_CUSTO` e `COMISSAO`. Valores `NUMBER` são representados como strings para preservar a precisão.

Uma chave ausente ou incorreta retorna HTTP 401. Falha na consulta Oracle retorna HTTP 503 sem detalhes da conexão ao cliente. A documentação OpenAPI fica em `/openapi.json`; a interface `/docs` funciona no acesso direto e pelo prefixo do proxy.

### `GET /api/v1/rateio-quinzena`

Usa os mesmos filtros e a mesma chave de API. Consulta a view `VDTI_RATEIOQUINZENA` e retorna `CODCOLIGADA`, `CODFILIAL`, `FILIAL_WINTHOR`, `CODSECAO`, `CCUSTO`, `PROVENTOS` e `COMISSAO`.

```http
GET http://172.19.7.113:8766/api/v1/rateio-quinzena?codcoligada=1&codfilial=1&anocomp=2026&mes=12
X-API-Key: SUA_CHAVE
```

### Rateios de FGTS e IRRF

Os dois endpoints exigem `codcoligada`, `codfilial`, `anocomp` e `mes`, além do cabeçalho `X-API-Key`. Ambos retornam `CODCOLIGADA`, `CODFILIAL`, `FILIAL_WINTHOR`, `CODSECAO` e `CCUSTO`, mais o valor indicado abaixo:

| Endpoint | View Oracle | Coluna de valor |
| --- | --- | --- |
| `GET /api/v1/rateio-fgts` | `DTI_VW_RATEIO_FGTS` | `FGTS` |
| `GET /api/v1/rateio-irrf` | `DTI_VW_RATEIO_IRRF` | `IRRF` |

Exemplo:

```http
GET http://172.19.7.113:8766/api/v1/rateio-fgts?codcoligada=1&codfilial=1&anocomp=2026&mes=12
X-API-Key: SUA_CHAVE
```

### `GET /api/v1/rateio-ferias`

Exige `codcoligada`, `codfilial`, `datainicio` e `datafim` (datas no formato `AAAA-MM-DD`). Consulta a view `DTI_VW_RATEIO_FERIAS` e inclui períodos de férias que se sobrepõem, inclusive nas datas limite, ao intervalo solicitado. Considera somente registros com `SEMBANCO = 0`. Agrupa por `CODCOLIGADA`, `CODFILIAL`, `FILIAL_WINTHOR`, `CODSECAO` e `CCUSTO`, retornando a soma de `FERIAS` por grupo. `datafim` deve ser igual ou posterior a `datainicio`.

```http
GET http://172.19.7.113:8766/api/v1/rateio-ferias?codcoligada=1&codfilial=1&datainicio=2026-12-01&datafim=2026-12-31
X-API-Key: SUA_CHAVE
```

### `GET /api/v1/rateio-inss`

Exige `codcoligada`, `codfilial`, `anocomp` e `mes`, além do cabeçalho `X-API-Key`. Consulta `DTI_VW_RATEIO_INSS` e retorna todas as 16 colunas da view: `CODCOLIGADA`, `CODFILIAL`, `FILIAL_WINTHOR`, `CODSECAO`, `OBRA`, `ANOCOMP`, `MESCOMP`, `CCUSTO`, `BASEINSS`, `EMPRESA`, `ACIDTRAB`, `SEGURADOS`, `SLFAMILIA`, `SLMATERNIDADE`, `TERCEIROS` e `VALOR_TOTAL`. Aqui, `EMPRESA` é a contribuição patronal do INSS.

```http
GET http://172.19.7.113:8766/api/v1/rateio-inss?codcoligada=1&codfilial=1&anocomp=2026&mes=12
X-API-Key: SUA_CHAVE
```

### `GET /api/v1/eventos-programados`

Consulta `RM.PFEVENTOSPROG` por `codcoligada`, `anocomp` e `mes`. Retorna os eventos cujo início é igual ou anterior à competência e cujo fim é igual ou posterior a ela, ou que tenham `SEMPREVALIDO = 1`. `chapa` e `codevento` são filtros opcionais. A tabela não tem `CODFILIAL`.

```http
GET http://172.19.7.113:8766/api/v1/eventos-programados?codcoligada=1&anocomp=2026&mes=12&chapa=0001
X-API-Key: SUA_CHAVE
```

A resposta segue o formato `{"total": n, "data": [...]}` e inclui as 18 colunas da tabela. Consulte o [guia de consumo](docs/GUIA_CONSUMO_API_RM_LABORE.md) para os campos e regras.

### `POST /api/v1/eventos-programados`

Insere um evento na mesma tabela. Exige `X-API-Key` e um corpo JSON com `CODCOLIGADA`, `CHAPA`, `CODEVENTO`, `ID`, `MESINIC`, `ANOINIC` e `TIPO`. Informe `SEMPREVALIDO: 1` para evento sem fim, ou `SEMPREVALIDO: 0` com `MESFIM` e `ANOFIM`. A API registra `RECCREATEDBY` e `RECCREATEDON` automaticamente. Retorna HTTP 201 com a chave composta, 409 se ela já existir e 422 para dados ou referências inválidos.

## Histórico

- 01/12/2026: API inicial instalada com systemd e consulta Oracle validada.
- 01/12/2026: implantação migrada para Docker Compose conforme o padrão interno de containers Python e Oracle.
- 01/12/2026: adicionada a consulta de rateio da quinzena.
- 03/12/2026: adicionados os rateios de FGTS, IRRF e férias.
- 15/12/2026: o rateio de férias passou a filtrar pela sobreposição do período `datainicio`–`datafim`.
- 15/12/2026: adicionada a consulta de rateio do INSS.
- 17/12/2026: adicionada a consulta de eventos programados do RM.
- 17/12/2026: adicionada a inserção de eventos programados do RM.

## Acessos ao refeitório do Suricato

Para habilitar `GET /api/v1/acessos-refeitorio`, aplique `VW_DTI_ACESSOS_REFEITORIO.sql` no schema `SURICATO` e configure `SURICATO_DSN`, `SURICATO_USER` e `SURICATO_PASSWORD` no `.env` do serviço conforme o `.env.example`. Recrie o contêiner com `docker compose up -d --build` para carregar a nova configuração. Os rateios continuam usando a conexão `ORACLE_*`.

Para obter o valor total das refeições por colaborador, o Lecom envia os preços por tipo em `POST /api/v1/acessos-refeitorio/por-colaborador/valores`. A resposta inclui `QUANTIDADE`, `VALOR_TOTAL` e a composição em `REFEICOES`. Todo tipo encontrado, inclusive `fora_horario`, precisa ter preço informado; use `"0.00"` quando não houver cobrança. Veja o [guia de consumo](docs/GUIA_CONSUMO_API_RM_LABORE.md).
