# Acesso às APIs RM Labore e Refeitório

Este documento descreve as rotas HTTP disponíveis para integração. Os exemplos usam a rede interna e valores ilustrativos.

## Endereços

| Acesso | URL base |
| --- | --- |
| Proxy interno | `http://172.19.7.113:8800/api-rmlabore` |
| Direto ao container | `http://172.19.7.113:8766` |
| Proxy HTTPS | `https://automacao.andradedistribuidor.com.br/api-rmlabore` |

Use uma URL base e acrescente o caminho da rota. Nos dois proxies, mantenha o prefixo `/api-rmlabore`; no acesso direto, não o acrescente. Para HTTPS, confirme que o certificado do domínio está válido no ambiente consumidor.

- Swagger: `{URL_BASE}/docs`
- OpenAPI JSON: `{URL_BASE}/openapi.json`
- Saúde do processo: `GET {URL_BASE}/health`, sem autenticação. A resposta `{"status":"ok"}` não verifica a conexão com o banco.

## Autenticação e formato

Todas as rotas de negócio exigem o cabeçalho `X-API-Key: SUA_CHAVE`. Solicite a chave ao responsável pela API e armazene-a como segredo no projeto consumidor. Não a coloque no código, na URL ou em logs.

As consultas `GET` retornam HTTP 200 com `{"total": número, "data": [...]}`. Se não houver registros, retornam `{"total":0,"data":[]}`. Valores Oracle `NUMBER` nas consultas RM são serializados como strings decimais para preservar a precisão. Campos nulos aparecem como `null`.

## Catálogo de rotas

| Método e rota | Parâmetros | Dados retornados |
| --- | --- | --- |
| `GET /api/v1/decimo` | Nenhum | Todas as colunas da view de rateio do décimo terceiro |
| `GET /api/v1/rateio-folha` | Competência e filial | `CODCOLIGADA`, `CODFILIAL`, `FILIAL_WINTHOR`, `CODSECAO`, `CCUSTO`, `PROVENTOS`, `HORASX`, `AJ_CUSTO`, `COMISSAO` |
| `GET /api/v1/rateio-quinzena` | Competência e filial | `CODCOLIGADA`, `CODFILIAL`, `FILIAL_WINTHOR`, `CODSECAO`, `CCUSTO`, `PROVENTOS`, `COMISSAO` |
| `GET /api/v1/rateio-fgts` | Competência e filial | `CODCOLIGADA`, `CODFILIAL`, `FILIAL_WINTHOR`, `CODSECAO`, `CCUSTO`, `FGTS` |
| `GET /api/v1/rateio-irrf` | Competência e filial | `CODCOLIGADA`, `CODFILIAL`, `FILIAL_WINTHOR`, `CODSECAO`, `CCUSTO`, `IRRF` |
| `GET /api/v1/rateio-inss` | Competência e filial | `CODCOLIGADA`, `CODFILIAL`, `FILIAL_WINTHOR`, `CODSECAO`, `OBRA`, `ANOCOMP`, `MESCOMP`, `CCUSTO`, `BASEINSS`, `EMPRESA`, `ACIDTRAB`, `SEGURADOS`, `SLFAMILIA`, `SLMATERNIDADE`, `TERCEIROS`, `VALOR_TOTAL` |
| `GET /api/v1/rateio-ferias` | Período e filial | `CODCOLIGADA`, `CODFILIAL`, `FILIAL_WINTHOR`, `CODSECAO`, `CCUSTO`, `FERIAS` |
| `GET /api/v1/eventos-programados` | Competência e coligada; `chapa` e `codevento` opcionais | As 18 colunas da tabela `RM.PFEVENTOSPROG` |
| `POST /api/v1/eventos-programados` | JSON do evento | Chave do registro inserido |
| `GET /api/v1/acessos-refeitorio` | Período e filial | Cada acesso, com colaborador, data, hora, refeição, equipamento e centro de custo |
| `GET /api/v1/acessos-refeitorio/por-refeicao` | Período e filial | `REFEICAO`, `QUANTIDADE` |
| `GET /api/v1/acessos-refeitorio/por-refeicao-centro-equipamento` | Período e filial | Filial, centro de custo, equipamento, refeição e quantidade por grupo |
| `GET /api/v1/acessos-refeitorio/por-colaborador` | Período e filial | `CODCOLIGADA`, `FILIAL`, `CHAPA`, `NOME`, `QUANTIDADE` |
| `POST /api/v1/acessos-refeitorio/por-colaborador/valores` | JSON com período, filial e preços | Quantidade, valor total e composição das refeições por colaborador |

**Competência e filial:** `codcoligada` e `codfilial` são inteiros ≥ 1; `anocomp` vai de 1900 a 2100; `mes` vai de 1 a 12. Todos são parâmetros obrigatórios na URL das rotas de rateio, exceto décimo terceiro.

**Período e filial:** `codcoligada`, `codfilial`, `datainicio` e `datafim` são obrigatórios. As datas usam `AAAA-MM-DD` e o fim é inclusivo. O fim não pode anteceder o início. Férias consideram sobreposição com o período solicitado; refeitório considera a data de acesso.

`GET /api/v1/eventos-programados` exige `codcoligada`, `anocomp` e `mes`. Aceita `chapa` (até 16 caracteres) e `codevento` (até 4) como filtros opcionais. A tabela de eventos não possui `CODFILIAL`. O resultado inclui eventos iniciados até a competência e ainda válidos nela, ou com `SEMPREVALIDO = 1`.

## Exemplos de consulta

```bash
export RM_LABORE_API_URL='http://172.19.7.113:8800/api-rmlabore'
export RM_LABORE_API_KEY='SUA_CHAVE'

curl -fsS -H "X-API-Key: $RM_LABORE_API_KEY" \
  "$RM_LABORE_API_URL/api/v1/rateio-folha?codcoligada=1&codfilial=2&anocomp=2026&mes=12"

curl -fsS -H "X-API-Key: $RM_LABORE_API_KEY" \
  "$RM_LABORE_API_URL/api/v1/acessos-refeitorio/por-colaborador?codcoligada=1&codfilial=2&datainicio=2026-12-01&datafim=2026-12-31"
```

## Inserir um evento programado

`POST /api/v1/eventos-programados` recebe JSON. Campos obrigatórios: `CODCOLIGADA`, `CHAPA`, `CODEVENTO`, `ID`, `MESINIC`, `ANOINIC` e `TIPO`. A chave única é `CODCOLIGADA` + `CHAPA` + `CODEVENTO` + `ID`.

`SEMPREVALIDO` vale `0` por padrão. Para esse valor, informe `MESFIM` e `ANOFIM`. Para um evento sem fim, use `SEMPREVALIDO: 1`. Também são aceitos `COMPLEMENTO1`, `COMPLEMENTO2`, `CODCCUSTO` e `VALOR`. O valor deve ter até duas casas decimais. A API preenche os campos de criação automaticamente.

```bash
curl -fsS -X POST "$RM_LABORE_API_URL/api/v1/eventos-programados" \
  -H "X-API-Key: $RM_LABORE_API_KEY" -H 'Content-Type: application/json' \
  -d '{"CODCOLIGADA":1,"CHAPA":"0001","CODEVENTO":"100","ID":1,"MESINIC":12,"ANOINIC":2026,"MESFIM":12,"ANOFIM":2027,"SEMPREVALIDO":0,"TIPO":3,"VALOR":"123.45"}'
```

Sucesso: HTTP 201 com `{"CODCOLIGADA":1,"CHAPA":"0001","CODEVENTO":"100","ID":1}`. O exemplo é ilustrativo; confirme os códigos e o `ID` antes de inserir.

## Total de refeições por colaborador com preços do Lecom

`POST /api/v1/acessos-refeitorio/por-colaborador/valores` recebe os preços no corpo JSON. Use os nomes de refeição exatamente como retornados pela API: `Cafe`, `Almoço`, `Jantar`, `Lanche`, `Lanche Tarde`, `Lanche Noite` e `fora_horario`. Informe preço para cada tipo que ocorrer no período. Se `fora_horario` não for cobrado, envie `"0.00"`.

```bash
curl -fsS -X POST "$RM_LABORE_API_URL/api/v1/acessos-refeitorio/por-colaborador/valores" \
  -H "X-API-Key: $RM_LABORE_API_KEY" -H 'Content-Type: application/json' \
  -d '{"codcoligada":1,"codfilial":2,"datainicio":"2026-12-01","datafim":"2026-12-31","precos":{"Cafe":"3.25","Almoço":"12.50","Jantar":"10.00","Lanche":"2.00","Lanche Tarde":"2.00","Lanche Noite":"2.00","fora_horario":"0.00"}}'
```

Cada colaborador em `data` contém `CODCOLIGADA`, `FILIAL`, `CHAPA`, `NOME`, `QUANTIDADE`, `VALOR_TOTAL` e `REFEICOES`. Em `REFEICOES`, cada item contém `REFEICAO`, `QUANTIDADE`, `VALOR_UNITARIO` e `SUBTOTAL`. Os valores monetários retornam como strings com duas casas decimais. O campo externo `total` conta colaboradores. Para a grid do Lecom, mostre `FILIAL`, `CHAPA`, `NOME`, `QUANTIDADE` e `VALOR_TOTAL`.

## Erros

| HTTP | Situação |
| --- | --- |
| `400` | Requisição HTTP malformada. |
| `401` | Chave ausente ou incorreta. |
| `409` | Chave de evento programado já existente no `POST`. |
| `422` | Parâmetro ou JSON inválido, referência Oracle recusada, ou preço ausente para tipo encontrado. |
| `503` | Falha de acesso ao RM ou ao Suricato. |

Os detalhes técnicos completos de cada rota estão em [GUIA_CONSUMO_API_RM_LABORE.md](GUIA_CONSUMO_API_RM_LABORE.md).
