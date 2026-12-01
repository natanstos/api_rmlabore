# API RM Labore

Serviço HTTP somente de leitura para a view `VDTI_RATEIOFOLHA` do RM Oracle, com filtros obrigatórios de coligada, filial, ano e mês.

## Requisitos

- Python 3.10 ou superior
- Acesso de rede ao Oracle e Oracle Instant Client Basic instalado no caminho de bibliotecas do Linux
- Usuário de banco com permissão `SELECT` na view `VDTI_RATEIOFOLHA`

## Configuração

Crie um ambiente Python, instale `requirements.txt` e defina as variáveis de `.env.example` no processo. O arquivo `.env` é apenas um modelo de configuração e não é carregado automaticamente.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
export API_KEY='uma-chave-longa-e-aleatoria'
export ORACLE_USER='usuario-leitura'
export ORACLE_PASSWORD='senha'
export ORACLE_DSN='host:1521/servico'
.venv/bin/uvicorn app.main:app --host 172.19.7.113 --port 8766 --root-path /api-rmlabore
```

A conta RM fornecida usa um verificador de senha antigo, incompatível com o modo Thin do `python-oracledb`. Por isso, a API inicializa o modo Thick e exige Oracle Instant Client. A unit systemd configura `LD_LIBRARY_PATH` para a instalação em `/opt/oracle/instantclient_19_33`. Mantenha o acesso HTTP atrás de um proxy com HTTPS.

## Consulta 01

```http
GET /api/v1/rateio-folha?codcoligada=1&codfilial=1&anocomp=2026&mes=12
X-API-Key: sua-chave
```

Os quatro filtros são obrigatórios. `mes` aceita 1 a 12. A consulta usa bind variables Oracle, sem concatenar valores na SQL. Os nomes das colunas no retorno seguem a view; valores `NUMBER` são strings para preservar a precisão.

```json
{
  "total": 1,
  "data": [
    {
      "CODCOLIGADA": 1,
      "CODFILIAL": 1,
      "FILIAL_WINTHOR": 10,
      "CODSECAO": "01.01",
      "CCUSTO": "100.00",
      "PROVENTOS": "1000.00",
      "HORASX": "220.00",
      "AJ_CUSTO": "0.00",
      "COMISSAO": "50.00"
    }
  ]
}
```

`GET /health` retorna a saúde do processo sem acessar o banco. A documentação interativa fica em `/docs`. Falhas de acesso ao RM retornam HTTP 503, sem expor a conexão ao cliente. No servidor, o Caddy publica o serviço no prefixo `https://automacao.andradedistribuidor.com.br/api-rmlabore/`.

Exemplo pelo proxy:

```bash
curl --header 'X-API-Key: SUA_CHAVE' 'https://automacao.andradedistribuidor.com.br/api-rmlabore/api/v1/rateio-folha?codcoligada=1&codfilial=1&anocomp=2026&mes=12'
```

Enquanto o certificado HTTPS do proxy não é renovado, também é possível consultar diretamente pela rede interna, sem túnel SSH:

```bash
curl --header 'X-API-Key: SUA_CHAVE' 'http://172.19.7.113:8766/api/v1/rateio-folha?codcoligada=1&codfilial=1&anocomp=2026&mes=12'
```

Esse acesso direto usa HTTP na rede interna. A chave continua obrigatória. Use o proxy HTTPS quando o certificado estiver válido.

## Implantação com systemd

O arquivo [`deployment/api-rmlabore.service`](deployment/api-rmlabore.service) é um modelo para instalação em `/opt/api-rmlabore`. Crie um usuário de serviço `api-rmlabore`, instale as dependências no ambiente virtual e salve as variáveis reais em `/etc/api-rmlabore.env` com permissão de leitura apenas para o administrador e o usuário de serviço. Instale a unit em `/etc/systemd/system/`, execute `systemctl daemon-reload` e `systemctl enable --now api-rmlabore`.

O serviço escuta em `172.19.7.113:8766` para acesso direto pela rede interna; o Caddy existente encaminha o prefixo `/api-rmlabore/` e remove esse prefixo antes de repassar a requisição. A regra usada está em [`deployment/api-rmlabore.caddy`](deployment/api-rmlabore.caddy). Antes da publicação, valide a conexão com o RM, a resposta para um período conhecido e as permissões do usuário de leitura.
