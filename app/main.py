"""Read-only HTTP access to RM payroll allocation data."""

import hmac
import logging
import os
from contextlib import asynccontextmanager
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Annotated

import oracledb
from fastapi import Depends, FastAPI, Header, HTTPException, Query, status
from fastapi.openapi.docs import get_swagger_ui_html

from app.db import db_connection, required_env
from app.utils.logger_config import configure_logging


configure_logging()
LOG = logging.getLogger(__name__)

SQL = """
SELECT
    CODCOLIGADA,
    CODFILIAL,
    FILIAL_WINTHOR,
    CODSECAO,
    CCUSTO,
    PROVENTOS,
    HORASX,
    AJ_CUSTO,
    COMISSAO
FROM VDTI_RATEIOFOLHA
WHERE CODCOLIGADA = :CODCOLIGADA
  AND CODFILIAL = :CODFILIAL
  AND ANOCOMP = :ANOCOMP
  AND MESCOMP = :MES
"""

SQL_QUINZENA = """
SELECT
    CODCOLIGADA,
    CODFILIAL,
    FILIAL_WINTHOR,
    CODSECAO,
    CCUSTO,
    PROVENTOS,
    COMISSAO
FROM VDTI_RATEIOQUINZENA
WHERE CODCOLIGADA = :CODCOLIGADA
  AND CODFILIAL = :CODFILIAL
  AND ANOCOMP = :ANOCOMP
  AND MESCOMP = :MES
"""

SQL_FGTS = """
SELECT CODCOLIGADA, CODFILIAL, FILIAL_WINTHOR, CODSECAO, CCUSTO, FGTS
FROM DTI_VW_RATEIO_FGTS
WHERE CODCOLIGADA = :CODCOLIGADA
  AND CODFILIAL = :CODFILIAL
  AND ANOCOMP = :ANOCOMP
  AND MESCOMP = :MES
"""

SQL_IRRF = """
SELECT CODCOLIGADA, CODFILIAL, FILIAL_WINTHOR, CODSECAO, CCUSTO, IRRF
FROM DTI_VW_RATEIO_IRRF
WHERE CODCOLIGADA = :CODCOLIGADA
  AND CODFILIAL = :CODFILIAL
  AND ANOCOMP = :ANOCOMP
  AND MESCOMP = :MES
"""

SQL_INSS = """
SELECT
    CODCOLIGADA,
    CODFILIAL,
    FILIAL_WINTHOR,
    CODSECAO,
    OBRA,
    ANOCOMP,
    MESCOMP,
    CCUSTO,
    BASEINSS,
    EMPRESA,
    ACIDTRAB,
    SEGURADOS,
    SLFAMILIA,
    SLMATERNIDADE,
    TERCEIROS,
    VALOR_TOTAL
FROM DTI_VW_RATEIO_INSS
WHERE CODCOLIGADA = :CODCOLIGADA
  AND CODFILIAL = :CODFILIAL
  AND ANOCOMP = :ANOCOMP
  AND MESCOMP = :MES
"""

FILTROS_ACESSOS_REFEITORIO = """
FROM DTI_VW_ACESSOS_REFEITORIO
WHERE CODCOLIGADA = :CODCOLIGADA
  AND CODIFILI = :CODFILIAL
  AND DATAACES >= :DATAINICIO
  AND DATAACES < :DATAFIM_EXCLUSIVE
"""

SQL_ACESSOS_REFEITORIO = f"""
SELECT CODCOLIGADA, CODIFILI, ESTADOFILIAL, RAZASOCI, CENTROCUSTO,
       NOMECENTCUST, CHAPA, NOMEPESS, DATAACES, EQUIPAMENTO, REFEICAO, HORA_ACESSO
{FILTROS_ACESSOS_REFEITORIO}
ORDER BY DATAACES, CHAPA, HORA_ACESSO
"""

SQL_QUANTIDADE_POR_REFEICAO = f"""
SELECT REFEICAO, COUNT(*) AS QUANTIDADE
{FILTROS_ACESSOS_REFEITORIO}
GROUP BY REFEICAO
ORDER BY REFEICAO
"""

SQL_REFEICAO_CENTRO_EQUIPAMENTO = f"""
SELECT CODCOLIGADA, CODIFILI, ESTADOFILIAL, RAZASOCI, CENTROCUSTO,
       NOMECENTCUST, EQUIPAMENTO, REFEICAO, COUNT(*) AS QUANTIDADE
{FILTROS_ACESSOS_REFEITORIO}
GROUP BY CODCOLIGADA, CODIFILI, ESTADOFILIAL, RAZASOCI, CENTROCUSTO,
         NOMECENTCUST, EQUIPAMENTO, REFEICAO
ORDER BY REFEICAO, CENTROCUSTO, EQUIPAMENTO
"""

SQL_ACESSOS_POR_COLABORADOR = f"""
SELECT CODCOLIGADA, CODIFILI AS FILIAL, CHAPA, NOMEPESS AS NOME, COUNT(*) AS QUANTIDADE
{FILTROS_ACESSOS_REFEITORIO}
GROUP BY CODCOLIGADA, CODIFILI, CHAPA, NOMEPESS
ORDER BY CHAPA, NOMEPESS
"""

SQL_FERIAS = """
SELECT CODCOLIGADA, CODFILIAL, FILIAL_WINTHOR, CODSECAO, CCUSTO,
       SUM(FERIAS) AS FERIAS
FROM DTI_VW_RATEIO_FERIAS
WHERE CODCOLIGADA = :CODCOLIGADA
  AND CODFILIAL = :CODFILIAL
  AND DATAINICIO < :DATAFIM_EXCLUSIVE
  AND DATAFIM >= :DATAINICIO
  AND SEMBANCO = 0
GROUP BY CODCOLIGADA, CODFILIAL, FILIAL_WINTHOR, CODSECAO, CCUSTO
"""

SQL_EVENTOS_PROGRAMADOS = """
SELECT CODCOLIGADA, CHAPA, CODEVENTO, ID, MESINIC, ANOINIC, MESFIM,
       ANOFIM, SEMPREVALIDO, TIPO, COMPLEMENTO1, COMPLEMENTO2, CODCCUSTO,
       VALOR, RECCREATEDBY, RECCREATEDON, RECMODIFIEDBY, RECMODIFIEDON
FROM RM.PFEVENTOSPROG
WHERE CODCOLIGADA = :CODCOLIGADA
  AND ANOINIC * 100 + MESINIC <= :COMPETENCIA
  AND (SEMPREVALIDO = 1 OR ANOFIM * 100 + MESFIM >= :COMPETENCIA)
  AND (:CHAPA IS NULL OR CHAPA = :CHAPA)
  AND (:CODEVENTO IS NULL OR CODEVENTO = :CODEVENTO)
ORDER BY CHAPA, CODEVENTO, ID
"""

@asynccontextmanager
async def lifespan(_app: FastAPI):
    LOG.info("Starting API RM Labore (environment=%s)", os.getenv("APP_ENV", "unspecified"))
    yield
    LOG.info("Stopping API RM Labore")


app = FastAPI(title="API RM Labore", version="1.0.0", lifespan=lifespan,
              docs_url=None)


@app.get("/docs", include_in_schema=False)
def docs():
    # A URL relativa funciona no acesso direto e sob o prefixo do Caddy.
    return get_swagger_ui_html(openapi_url="openapi.json", title="API RM Labore - Swagger UI")


def authorize(x_api_key: Annotated[str | None, Header()] = None) -> None:
    expected = required_env("API_KEY")
    if x_api_key is None or not hmac.compare_digest(x_api_key, expected):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                            detail="Invalid API key")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/v1/decimo", dependencies=[Depends(authorize)])
def decimo() -> dict[str, object]:
    """Retorna o rateio do décimo terceiro disponível na view do RM."""
    return query_rows("SELECT * FROM DTI_VW_RATEIO_DECIMO", {})


@app.get("/api/v1/rateio-folha", dependencies=[Depends(authorize)])
def rateio_folha(
    codcoligada: Annotated[int, Query(ge=1)],
    codfilial: Annotated[int, Query(ge=1)],
    anocomp: Annotated[int, Query(ge=1900, le=2100)],
    mes: Annotated[int, Query(ge=1, le=12)],
) -> dict[str, object]:
    return query_rows(SQL, competence_binds(codcoligada, codfilial, anocomp, mes))


@app.get("/api/v1/rateio-quinzena", dependencies=[Depends(authorize)])
def rateio_quinzena(
    codcoligada: Annotated[int, Query(ge=1)],
    codfilial: Annotated[int, Query(ge=1)],
    anocomp: Annotated[int, Query(ge=1900, le=2100)],
    mes: Annotated[int, Query(ge=1, le=12)],
) -> dict[str, object]:
    return query_rows(SQL_QUINZENA, competence_binds(codcoligada, codfilial, anocomp, mes))


@app.get("/api/v1/rateio-fgts", dependencies=[Depends(authorize)])
def rateio_fgts(
    codcoligada: Annotated[int, Query(ge=1)],
    codfilial: Annotated[int, Query(ge=1)],
    anocomp: Annotated[int, Query(ge=1900, le=2100)],
    mes: Annotated[int, Query(ge=1, le=12)],
) -> dict[str, object]:
    return query_rows(SQL_FGTS, competence_binds(codcoligada, codfilial, anocomp, mes))


@app.get("/api/v1/rateio-irrf", dependencies=[Depends(authorize)])
def rateio_irrf(
    codcoligada: Annotated[int, Query(ge=1)],
    codfilial: Annotated[int, Query(ge=1)],
    anocomp: Annotated[int, Query(ge=1900, le=2100)],
    mes: Annotated[int, Query(ge=1, le=12)],
) -> dict[str, object]:
    return query_rows(SQL_IRRF, competence_binds(codcoligada, codfilial, anocomp, mes))


@app.get("/api/v1/rateio-ferias", dependencies=[Depends(authorize)])
def rateio_ferias(
    codcoligada: Annotated[int, Query(ge=1)],
    codfilial: Annotated[int, Query(ge=1)],
    datainicio: date,
    datafim: date,
) -> dict[str, object]:
    """Return vacations whose periods overlap the inclusive requested dates."""
    return query_rows(SQL_FERIAS, period_binds(codcoligada, codfilial, datainicio, datafim))


@app.get("/api/v1/acessos-refeitorio", dependencies=[Depends(authorize)])
def acessos_refeitorio(
    codcoligada: Annotated[int, Query(ge=1)],
    codfilial: Annotated[int, Query(ge=1)],
    datainicio: date,
    datafim: date,
) -> dict[str, object]:
    """Consulta os acessos do Suricato pela data da marcação, incluindo o dia final."""
    return query_rows(SQL_ACESSOS_REFEITORIO,
                      period_binds(codcoligada, codfilial, datainicio, datafim),
                      prefix="SURICATO")


@app.get("/api/v1/acessos-refeitorio/por-refeicao", dependencies=[Depends(authorize)])
def quantidade_por_refeicao(
    codcoligada: Annotated[int, Query(ge=1)],
    codfilial: Annotated[int, Query(ge=1)],
    datainicio: date,
    datafim: date,
) -> dict[str, object]:
    """Conta os acessos do período por refeição, incluindo as marcações fora de horário."""
    return query_rows(SQL_QUANTIDADE_POR_REFEICAO,
                      period_binds(codcoligada, codfilial, datainicio, datafim),
                      prefix="SURICATO", fetch_decimals=False)


def period_binds(
    codcoligada: Annotated[int, Query(ge=1)],
    codfilial: Annotated[int, Query(ge=1)],
    datainicio: date,
    datafim: date,
) -> dict[str, int | datetime]:
    if datafim < datainicio:
        raise HTTPException(status_code=422, detail="datafim must be on or after datainicio")
    try:
        exclusive_end = datafim + timedelta(days=1)
    except OverflowError:
        raise HTTPException(status_code=422, detail="datafim exceeds the supported range") from None
    return {
        "CODCOLIGADA": codcoligada,
        "CODFILIAL": codfilial,
        "DATAINICIO": datetime.combine(datainicio, time.min),
        "DATAFIM_EXCLUSIVE": datetime.combine(exclusive_end, time.min),
    }


@app.get("/api/v1/acessos-refeitorio/por-refeicao-centro-equipamento", dependencies=[Depends(authorize)])
def acessos_por_refeicao_centro_equipamento(
    binds: Annotated[dict[str, int | datetime], Depends(period_binds)],
) -> dict[str, object]:
    """Conta os acessos por refeição, centro de custo e equipamento no período inteiro."""
    return query_rows(SQL_REFEICAO_CENTRO_EQUIPAMENTO, binds, prefix="SURICATO", fetch_decimals=False)


@app.get("/api/v1/acessos-refeitorio/por-colaborador", dependencies=[Depends(authorize)])
def acessos_por_colaborador(
    binds: Annotated[dict[str, int | datetime], Depends(period_binds)],
) -> dict[str, object]:
    """Soma os acessos de cada colaborador no período inteiro, incluindo fora de horário."""
    return query_rows(SQL_ACESSOS_POR_COLABORADOR, binds, prefix="SURICATO", fetch_decimals=False)


@app.get("/api/v1/rateio-inss", dependencies=[Depends(authorize)])
def rateio_inss(
    codcoligada: Annotated[int, Query(ge=1)],
    codfilial: Annotated[int, Query(ge=1)],
    anocomp: Annotated[int, Query(ge=1900, le=2100)],
    mes: Annotated[int, Query(ge=1, le=12)],
) -> dict[str, object]:
    """Return all INSS allocation components for the requested competence."""
    return query_rows(SQL_INSS, competence_binds(codcoligada, codfilial, anocomp, mes))


@app.get("/api/v1/eventos-programados", dependencies=[Depends(authorize)])
def eventos_programados(
    codcoligada: Annotated[int, Query(ge=1)],
    anocomp: Annotated[int, Query(ge=1900, le=2100)],
    mes: Annotated[int, Query(ge=1, le=12)],
    chapa: Annotated[str | None, Query(min_length=1, max_length=16)] = None,
    codevento: Annotated[str | None, Query(min_length=1, max_length=4)] = None,
) -> dict[str, object]:
    """Return events valid in the requested competence, optionally filtered by employee or event."""
    return query_rows(SQL_EVENTOS_PROGRAMADOS, {
        "CODCOLIGADA": codcoligada,
        "COMPETENCIA": anocomp * 100 + mes,
        "CHAPA": chapa,
        "CODEVENTO": codevento,
    })


def competence_binds(
    codcoligada: int, codfilial: int, anocomp: int, mes: int
) -> dict[str, int]:
    return {
        "CODCOLIGADA": codcoligada,
        "CODFILIAL": codfilial,
        "ANOCOMP": anocomp,
        "MES": mes,
    }


def query_rows(
    sql: str, binds: dict[str, int | str | datetime | None], *, prefix: str = "ORACLE",
    fetch_decimals: bool = True,
) -> dict[str, object]:
    try:
        with db_connection(prefix) as connection:
            cursor = connection.cursor()
            cursor.execute(sql, binds, fetch_decimals=fetch_decimals)
            columns = [column[0] for column in cursor.description]
            rows = [
                {key: str(value) if isinstance(value, Decimal) else value
                 for key, value in zip(columns, row)}
                for row in cursor.fetchall()
            ]
    except (oracledb.Error, RuntimeError, ValueError):
        database = "RM" if prefix == "ORACLE" else "Suricato"
        LOG.exception("%s query failed", database)
        raise HTTPException(status_code=503, detail=f"{database} database unavailable") from None
    return {"total": len(rows), "data": rows}
