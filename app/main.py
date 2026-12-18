"""HTTP access to RM payroll allocation and scheduled event data."""

import hmac
import logging
import os
from contextlib import asynccontextmanager
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Annotated, Literal

import oracledb
from fastapi import Depends, FastAPI, Header, HTTPException, Query, status
from fastapi.openapi.docs import get_swagger_ui_html
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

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

SQL_REFEICOES_POR_COLABORADOR = f"""
SELECT CODCOLIGADA, CODIFILI AS FILIAL, CHAPA, NOMEPESS AS NOME,
       REFEICAO, COUNT(*) AS QUANTIDADE
{FILTROS_ACESSOS_REFEITORIO}
GROUP BY CODCOLIGADA, CODIFILI, CHAPA, NOMEPESS, REFEICAO
ORDER BY CHAPA, REFEICAO
"""


class ConsultaRefeicoesValorizadas(BaseModel):
    model_config = ConfigDict(extra="forbid")

    codcoligada: int = Field(ge=1)
    codfilial: int = Field(ge=1)
    datainicio: date
    datafim: date
    precos: dict[str, Decimal] = Field(min_length=1)

    @field_validator("precos")
    @classmethod
    def validate_prices(cls, prices: dict[str, Decimal]) -> dict[str, Decimal]:
        for meal, price in prices.items():
            if not meal or not price.is_finite() or price < 0 or price.as_tuple().exponent < -2:
                raise ValueError("Meal prices must be nonnegative amounts with up to two decimal places")
        return prices

    @model_validator(mode="after")
    def validate_dates(self):
        if self.datafim < self.datainicio:
            raise ValueError("datafim must be on or after datainicio")
        return self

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

SQL_INSERIR_EVENTO_PROGRAMADO = """
INSERT INTO RM.PFEVENTOSPROG (
    CODCOLIGADA, CHAPA, CODEVENTO, ID, MESINIC, ANOINIC, MESFIM, ANOFIM,
    SEMPREVALIDO, TIPO, COMPLEMENTO1, COMPLEMENTO2, CODCCUSTO, VALOR,
    RECCREATEDBY, RECCREATEDON
) VALUES (
    :CODCOLIGADA, :CHAPA, :CODEVENTO, :ID, :MESINIC, :ANOINIC, :MESFIM,
    :ANOFIM, :SEMPREVALIDO, :TIPO, :COMPLEMENTO1, :COMPLEMENTO2,
    :CODCCUSTO, :VALOR, 'API_RMLABORE', SYSDATE
)
"""


class NovoEventoProgramado(BaseModel):
    model_config = ConfigDict(extra="forbid")

    CODCOLIGADA: int = Field(ge=1, le=99999)
    CHAPA: str = Field(min_length=1, max_length=16)
    CODEVENTO: str = Field(min_length=1, max_length=4)
    ID: int = Field(ge=0, le=99999)
    MESINIC: int = Field(ge=1, le=12)
    ANOINIC: int = Field(ge=1900, le=2100)
    MESFIM: int | None = Field(default=None, ge=1, le=12)
    ANOFIM: int | None = Field(default=None, ge=1900, le=2100)
    SEMPREVALIDO: Literal[0, 1] = 0
    TIPO: int = Field(ge=0, le=99999)
    COMPLEMENTO1: str | None = Field(default=None, max_length=30)
    COMPLEMENTO2: str | None = Field(default=None, max_length=30)
    CODCCUSTO: str | None = Field(default=None, max_length=25)
    VALOR: Decimal | None = Field(default=None, max_digits=15, decimal_places=2)

    @model_validator(mode="after")
    def validate_period(self):
        if (self.MESFIM is None) != (self.ANOFIM is None):
            raise ValueError("MESFIM and ANOFIM must be supplied together")
        if self.SEMPREVALIDO == 0 and self.MESFIM is None:
            raise ValueError("MESFIM and ANOFIM are required when SEMPREVALIDO is 0")
        if self.MESFIM is not None and self.ANOFIM * 100 + self.MESFIM < self.ANOINIC * 100 + self.MESINIC:
            raise ValueError("The end competence cannot precede the start competence")
        return self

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


@app.post("/api/v1/acessos-refeitorio/por-colaborador/valores",
          dependencies=[Depends(authorize)])
def valores_refeicoes_por_colaborador(
    consulta: ConsultaRefeicoesValorizadas,
) -> dict[str, object]:
    """Value each employee's meals using the prices supplied by the Lecom form."""
    binds = period_binds(
        consulta.codcoligada, consulta.codfilial,
        consulta.datainicio, consulta.datafim,
    )
    result = query_rows(SQL_REFEICOES_POR_COLABORADOR, binds,
                        prefix="SURICATO", fetch_decimals=False)
    missing = sorted({row["REFEICAO"] for row in result["data"]
                      if row["REFEICAO"] not in consulta.precos})
    if missing:
        raise HTTPException(status_code=422, detail={
            "message": "Missing prices for meal types found in the period",
            "refeicoes": missing,
        })

    employees: dict[tuple[object, object, object], dict[str, object]] = {}
    for row in result["data"]:
        key = (row["CODCOLIGADA"], row["FILIAL"], row["CHAPA"])
        employee = employees.setdefault(key, {
            "CODCOLIGADA": row["CODCOLIGADA"], "FILIAL": row["FILIAL"],
            "CHAPA": row["CHAPA"], "NOME": row["NOME"],
            "QUANTIDADE": 0, "VALOR_TOTAL": Decimal("0"), "REFEICOES": [],
        })
        quantity = int(row["QUANTIDADE"])
        price = consulta.precos[row["REFEICAO"]]
        subtotal = price * quantity
        employee["QUANTIDADE"] += quantity
        employee["VALOR_TOTAL"] += subtotal
        employee["REFEICOES"].append({
            "REFEICAO": row["REFEICAO"], "QUANTIDADE": quantity,
            "VALOR_UNITARIO": f"{price:.2f}", "SUBTOTAL": f"{subtotal:.2f}",
        })

    data = list(employees.values())
    for employee in data:
        employee["VALOR_TOTAL"] = f"{employee['VALOR_TOTAL']:.2f}"
    return {"total": len(data), "data": data}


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


@app.post("/api/v1/eventos-programados", status_code=status.HTTP_201_CREATED,
          dependencies=[Depends(authorize)])
def inserir_evento_programado(evento: NovoEventoProgramado) -> dict[str, object]:
    """Insert one scheduled payroll event into RM.PFEVENTOSPROG."""
    try:
        with db_connection() as connection:
            try:
                connection.cursor().execute(
                    SQL_INSERIR_EVENTO_PROGRAMADO, evento.model_dump()
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
    except oracledb.IntegrityError as exc:
        code = getattr(exc.args[0], "code", None)
        if code == 1:
            raise HTTPException(status_code=409, detail="Scheduled event already exists") from None
        if code in (2290, 2291, 1400):
            raise HTTPException(status_code=422, detail="Invalid scheduled event reference or value") from None
        LOG.exception("RM scheduled event insert failed")
        raise HTTPException(status_code=503, detail="RM database unavailable") from None
    except (oracledb.Error, RuntimeError, ValueError):
        LOG.exception("RM scheduled event insert failed")
        raise HTTPException(status_code=503, detail="RM database unavailable") from None
    return {
        "CODCOLIGADA": evento.CODCOLIGADA,
        "CHAPA": evento.CHAPA,
        "CODEVENTO": evento.CODEVENTO,
        "ID": evento.ID,
    }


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
