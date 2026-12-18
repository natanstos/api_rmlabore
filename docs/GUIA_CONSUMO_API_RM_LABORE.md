# Guia de consumo da API RM Labore

Este arquivo descreve o contrato HTTP para integrar outro projeto à API RM Labore. As consultas de rateio são somente de leitura e retornam dados do RM por coligada e filial, filtrados por competência ou período de férias. A API também consulta e insere eventos programados.

## Endereço e autenticação

Base interna direta: `http://172.19.7.113:8766`

Base pelo proxy central Nginx: `http://172.19.7.113:8800/api-rmlabore`

Envie `X-API-Key: <sua-chave>` em todas as consultas. Obtenha a chave com o responsável pela API e guarde-a como segredo no projeto consumidor; não a inclua no código ou no Git. O endpoint `/health` dispensa essa chave.

O acesso direto e o proxy Nginx usam HTTP na rede interna. Há também uma rota no Caddy em `https://automacao.andradedistribuidor.com.br/api-rmlabore`, que deve ser usada quando o certificado HTTPS estiver válido. O prefixo `/api-rmlabore` é necessário **somente** nas URLs dos proxies.

Documentação interativa: `http://172.19.7.113:8766/docs`. Esquema OpenAPI: `http://172.19.7.113:8766/openapi.json`.

## Parâmetros de entrada

Folha, quinzena, FGTS, IRRF e INSS usam o método `GET` e exigem os seguintes parâmetros na query string:

| Parâmetro HTTP | Tipo e faixa | Campo Oracle filtrado | Exemplo |
| --- | --- | --- | --- |
| `codcoligada` | inteiro ≥ 1 | `CODCOLIGADA` | `1` |
| `codfilial` | inteiro ≥ 1 | `CODFILIAL` | `2` |
| `anocomp` | inteiro de 1900 a 2100 | `ANOCOMP` | `2026` |
| `mes` | inteiro de 1 a 12 | `MESCOMP` | `12` |

O endpoint de férias usa `GET` com parâmetros diferentes:

| Parâmetro HTTP | Tipo e regra | Campo Oracle filtrado | Exemplo |
| --- | --- | --- | --- |
| `codcoligada` | inteiro ≥ 1 | `CODCOLIGADA` | `1` |
| `codfilial` | inteiro ≥ 1 | `CODFILIAL` | `2` |
| `datainicio` | data `AAAA-MM-DD` | início do intervalo solicitado | `2026-12-01` |
| `datafim` | data `AAAA-MM-DD`, igual ou posterior a `datainicio` | fim inclusivo do intervalo solicitado | `2026-12-31` |

Férias são incluídas quando o período `DATAINICIO`–`DATAFIM` da view se sobrepõe ao intervalo solicitado, incluindo as datas limite. Assim, férias que começaram antes de `datainicio` ou terminam depois de `datafim` também podem aparecer. Somente registros com `SEMBANCO = 0` entram no resultado, que soma `FERIAS` por combinação de coligada, filial, filial WinThor, seção e centro de custo. Os quatro parâmetros de cada endpoint são obrigatórios e são vinculados à consulta Oracle.

## Endpoints e campos de retorno

Cada item de `data` contém **somente** os campos listados para seu endpoint:

| Endpoint | View Oracle | Campos por registro |
| --- | --- | --- |
| `/api/v1/rateio-folha` | `VDTI_RATEIOFOLHA` | `CODCOLIGADA`, `CODFILIAL`, `FILIAL_WINTHOR`, `CODSECAO`, `CCUSTO`, `PROVENTOS`, `HORASX`, `AJ_CUSTO`, `COMISSAO` |
| `/api/v1/rateio-quinzena` | `VDTI_RATEIOQUINZENA` | `CODCOLIGADA`, `CODFILIAL`, `FILIAL_WINTHOR`, `CODSECAO`, `CCUSTO`, `PROVENTOS`, `COMISSAO` |
| `/api/v1/rateio-fgts` | `DTI_VW_RATEIO_FGTS` | `CODCOLIGADA`, `CODFILIAL`, `FILIAL_WINTHOR`, `CODSECAO`, `CCUSTO`, `FGTS` |
| `/api/v1/rateio-irrf` | `DTI_VW_RATEIO_IRRF` | `CODCOLIGADA`, `CODFILIAL`, `FILIAL_WINTHOR`, `CODSECAO`, `CCUSTO`, `IRRF` |
| `/api/v1/rateio-ferias` | `DTI_VW_RATEIO_FERIAS` (`SEMBANCO = 0`, agrupado por filial, seção e centro de custo) | `CODCOLIGADA`, `CODFILIAL`, `FILIAL_WINTHOR`, `CODSECAO`, `CCUSTO`, `FERIAS` (soma) |
| `/api/v1/rateio-inss` | `DTI_VW_RATEIO_INSS` | `CODCOLIGADA`, `CODFILIAL`, `FILIAL_WINTHOR`, `CODSECAO`, `OBRA`, `ANOCOMP`, `MESCOMP`, `CCUSTO`, `BASEINSS`, `EMPRESA`, `ACIDTRAB`, `SEGURADOS`, `SLFAMILIA`, `SLMATERNIDADE`, `TERCEIROS`, `VALOR_TOTAL` |

Em todos eles, a resposta HTTP 200 tem esta estrutura:

```json
{
  "total": 1,
  "data": [
    {
      "CODCOLIGADA": "1",
      "CODFILIAL": "2",
      "FILIAL_WINTHOR": "10",
      "CODSECAO": "01.01",
      "CCUSTO": "100",
      "FGTS": "25.50"
    }
  ]
}
```

O exemplo acima representa `/api/v1/rateio-fgts`; os valores são ilustrativos. Quando não há registros, a resposta é `{"total": 0, "data": []}`. Campos Oracle `NUMBER` são serializados como **strings decimais** para preservar a precisão. Outros tipos seguem o valor retornado pelo driver Oracle, e valores nulos são retornados como `null`. O consumidor deve tratar campos numéricos conforme o tipo efetivo no JSON, sem presumir que todo identificador será um número JSON.

## Exemplo de requisição

```http
GET /api/v1/rateio-fgts?codcoligada=1&codfilial=2&anocomp=2026&mes=12 HTTP/1.1
Host: 172.19.7.113:8766
X-API-Key: SUA_CHAVE
```

Para férias:

```http
GET /api/v1/rateio-ferias?codcoligada=1&codfilial=2&datainicio=2026-12-01&datafim=2026-12-31 HTTP/1.1
Host: 172.19.7.113:8766
X-API-Key: SUA_CHAVE
```

Exemplo em Python, usando apenas a biblioteca padrão:

```python
import json
import os
from urllib.parse import urlencode
from urllib.request import Request, urlopen

base_url = os.environ.get("RM_LABORE_API_URL", "http://172.19.7.113:8766").rstrip("/")
api_key = os.environ["RM_LABORE_API_KEY"]
params = {"codcoligada": 1, "codfilial": 2, "anocomp": 2026, "mes": 12}
url = f"{base_url}/api/v1/rateio-fgts?{urlencode(params)}"

request = Request(url, headers={"X-API-Key": api_key})
with urlopen(request, timeout=30) as response:
    result = json.load(response)

for registro in result["data"]:
    print(registro["CODSECAO"], registro["FGTS"])
```

Para consultar folha, quinzena, IRRF ou INSS, troque o caminho e leia os campos correspondentes na tabela acima. Para férias, troque também `anocomp` e `mes` por `datainicio` e `datafim`. No INSS, `EMPRESA` representa a contribuição patronal, não o nome da empresa. Configure `RM_LABORE_API_URL` e `RM_LABORE_API_KEY` como variáveis de ambiente do projeto consumidor. A chave não deve ser registrada em logs.

## Códigos de resposta

| Código | Significado para o consumidor |
| --- | --- |
| `200` | Consulta concluída; `data` pode estar vazia. |
| `401` | Chave ausente ou incorreta; corpo `{"detail": "Invalid API key"}`. |
| `422` | Parâmetro ausente, fora da faixa, com tipo inválido ou intervalo de férias invertido; o corpo `detail` descreve o erro. |
| `503` | Falha no acesso ao RM; corpo `{"detail": "RM database unavailable"}`. |

`GET /health` retorna `{"status": "ok"}` quando o processo HTTP está ativo. Esse endpoint não verifica a conexão com o Oracle.

## Rateio do décimo terceiro

`GET /api/v1/decimo` exige o cabeçalho `X-API-Key` e dispensa parâmetros. A resposta traz a quantidade de registros em `total` e todas as linhas e colunas da view `DTI_VW_RATEIO_DECIMO` em `data`.

## Eventos programados

`GET /api/v1/eventos-programados` consulta `RM.PFEVENTOSPROG`. Exige `codcoligada` (inteiro ≥ 1), `anocomp` (1900 a 2100), `mes` (1 a 12) e `X-API-Key`. Os filtros opcionais são `chapa` (até 16 caracteres) e `codevento` (até 4 caracteres). A tabela não contém `CODFILIAL`; portanto, a rota não recebe `codfilial`.

A competência solicitada deve ser igual ou posterior a `ANOINIC`/`MESINIC`. O evento é incluído quando `SEMPREVALIDO = 1` ou quando `ANOFIM`/`MESFIM` é igual ou posterior à competência. Um evento sem data de fim e com `SEMPREVALIDO = 0` não é incluído. O início e o fim são inclusivos.

```http
GET /api/v1/eventos-programados?codcoligada=1&anocomp=2026&mes=12&chapa=0001&codevento=100 HTTP/1.1
X-API-Key: SUA_CHAVE
```

Cada item de `data` contém `CODCOLIGADA`, `CHAPA`, `CODEVENTO`, `ID`, `MESINIC`, `ANOINIC`, `MESFIM`, `ANOFIM`, `SEMPREVALIDO`, `TIPO`, `COMPLEMENTO1`, `COMPLEMENTO2`, `CODCCUSTO`, `VALOR`, `RECCREATEDBY`, `RECCREATEDON`, `RECMODIFIEDBY` e `RECMODIFIEDON`. `total` é a quantidade de registros retornados. Valores Oracle `NUMBER` são strings decimais; campos `DATE` são serializados como data e hora em ISO 8601 quando presentes.

### Inserir um evento programado

`POST /api/v1/eventos-programados` recebe JSON e a mesma chave `X-API-Key`. Campos obrigatórios: `CODCOLIGADA`, `CHAPA`, `CODEVENTO`, `ID`, `MESINIC`, `ANOINIC` e `TIPO`. A chave da tabela é composta por `CODCOLIGADA`, `CHAPA`, `CODEVENTO` e `ID`.

Campos opcionais: `MESFIM`, `ANOFIM`, `SEMPREVALIDO` (padrão `0`), `COMPLEMENTO1`, `COMPLEMENTO2`, `CODCCUSTO` e `VALOR`. Quando `SEMPREVALIDO = 0`, informe `MESFIM` e `ANOFIM`; as duas datas de fim devem ser fornecidas juntas e não podem anteceder o início. O valor deve ter até 15 dígitos e duas casas decimais. `CHAPA` aceita até 16 caracteres, `CODEVENTO` até 4, os complementos até 30 e o centro de custo até 25. A API preenche `RECCREATEDBY = API_RMLABORE` e `RECCREATEDON = SYSDATE`. Campos de auditoria não são aceitos no JSON.

```http
POST /api/v1/eventos-programados HTTP/1.1
X-API-Key: SUA_CHAVE
Content-Type: application/json

{"CODCOLIGADA":1,"CHAPA":"0001","CODEVENTO":"100","ID":1,"MESINIC":12,"ANOINIC":2026,"MESFIM":12,"ANOFIM":2027,"SEMPREVALIDO":0,"TIPO":3,"VALOR":"123.45"}
```

O sucesso retorna HTTP 201 e a chave criada, por exemplo `{"CODCOLIGADA":1,"CHAPA":"0001","CODEVENTO":"100","ID":1}`. Uma chave já existente retorna HTTP 409; referência ou valor recusado pelo Oracle retorna HTTP 422. Erros de conexão retornam HTTP 503. Nenhuma linha é inserida em caso de erro.

## Acessos ao refeitório

`GET /api/v1/acessos-refeitorio` consulta a view `SURICATO.DTI_VW_ACESSOS_REFEITORIO` com a mesma autenticação `X-API-Key` dos rateios. Informe `codcoligada`, `codfilial`, `datainicio` e `datafim`. O período inclui as duas datas e considera a data da marcação (`DATAACES`).

```http
GET /api/v1/acessos-refeitorio?codcoligada=1&codfilial=2&datainicio=2026-12-01&datafim=2026-12-01
```

A resposta contém `total` e `data`. Cada registro traz `CODCOLIGADA`, `CODIFILI`, `ESTADOFILIAL`, `RAZASOCI`, `CENTROCUSTO`, `NOMECENTCUST`, `CHAPA`, `NOMEPESS`, `DATAACES`, `EQUIPAMENTO`, `REFEICAO` e `HORA_ACESSO`.

### Quantidade de acessos por refeição

`GET /api/v1/acessos-refeitorio/por-refeicao` recebe os mesmos quatro filtros e a mesma chave da consulta detalhada. Cada item de `data` contém `REFEICAO` e `QUANTIDADE` (inteiro). A contagem considera as marcações de todo o período, inclusive o último dia. Quando há marcações classificadas como `fora_horario`, elas aparecem em um grupo próprio.

`total` indica quantos grupos foram retornados. A soma das quantidades corresponde ao total da consulta detalhada com os mesmos filtros. Um período sem marcações retorna `{"total":0,"data":[]}`.

### Quantidades por centro de custo e equipamento ou por colaborador

As duas rotas abaixo usam a mesma chave e os filtros `codcoligada`, `codfilial`, `datainicio` e `datafim`. Cada grupo acumula todo o intervalo, inclusive as marcações fora de horário. O campo `total` informa a quantidade de grupos, e cada item de `data` traz sua `QUANTIDADE` de acessos.

| Rota GET | Campos retornados por grupo |
|---|---|
| `/api/v1/acessos-refeitorio/por-refeicao-centro-equipamento` | `CODCOLIGADA`, `CODIFILI`, `ESTADOFILIAL`, `RAZASOCI`, `CENTROCUSTO`, `NOMECENTCUST`, `EQUIPAMENTO`, `REFEICAO`, `QUANTIDADE` |
| `/api/v1/acessos-refeitorio/por-colaborador` | `CODCOLIGADA`, `FILIAL`, `CHAPA`, `NOME`, `QUANTIDADE` |

### Valor das refeições por colaborador

`POST /api/v1/acessos-refeitorio/por-colaborador/valores` recebe `codcoligada`, `codfilial`, `datainicio`, `datafim` e `precos` no corpo JSON, além de `X-API-Key`. O Lecom fornece os preços em `precos`, usando exatamente os nomes retornados em `REFEICAO` pela view: `Cafe`, `Almoço`, `Jantar`, `Lanche`, `Lanche Tarde`, `Lanche Noite` e `fora_horario`. Os valores são decimais não negativos com até duas casas, enviados como strings. Informe `"fora_horario": "0.00"` quando essas marcações não forem cobradas.

```http
POST /api/v1/acessos-refeitorio/por-colaborador/valores HTTP/1.1
X-API-Key: SUA_CHAVE
Content-Type: application/json

{"codcoligada":1,"codfilial":2,"datainicio":"2026-12-01","datafim":"2026-12-31","precos":{"Cafe":"3.25","Almoço":"12.50","Jantar":"10.00","Lanche":"2.00","Lanche Tarde":"2.00","Lanche Noite":"2.00","fora_horario":"0.00"}}
```

Cada item de `data` representa um colaborador e traz `CODCOLIGADA`, `FILIAL`, `CHAPA`, `NOME`, `QUANTIDADE`, `VALOR_TOTAL` e `REFEICOES`. Em `REFEICOES`, cada tipo traz `REFEICAO`, `QUANTIDADE`, `VALOR_UNITARIO` e `SUBTOTAL`. `VALOR_TOTAL` é a soma dos subtotais, sempre em string com duas casas decimais. O campo externo `total` conta os colaboradores. Se algum tipo encontrado no período não tiver preço, a API retorna HTTP 422 e lista os nomes ausentes em `detail.refeicoes`; nenhum total parcial é retornado.

Para a grid do Lecom, use `FILIAL`, `CHAPA`, `NOME`, `QUANTIDADE` e `VALOR_TOTAL` como colunas visíveis. Guarde `CODCOLIGADA` e `REFEICOES` para conferência ou detalhamento. Os valores enviados pelo formulário são aplicados a todas as ocorrências do tipo no período informado.
