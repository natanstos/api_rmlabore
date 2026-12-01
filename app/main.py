"""Read-only HTTP access to RM payroll allocation data."""

import hmac
import logging
import os
from contextlib import asynccontextmanager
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


@app.get("/api/v1/rateio-folha", dependencies=[Depends(authorize)])
def rateio_folha(
    codcoligada: Annotated[int, Query(ge=1)],
    codfilial: Annotated[int, Query(ge=1)],
    anocomp: Annotated[int, Query(ge=1900, le=2100)],
    mes: Annotated[int, Query(ge=1, le=12)],
) -> dict[str, object]:
    try:
        with db_connection() as connection:
            cursor = connection.cursor()
            cursor.execute(SQL, {
                "CODCOLIGADA": codcoligada,
                "CODFILIAL": codfilial,
                "ANOCOMP": anocomp,
                "MES": mes,
            }, fetch_decimals=True)
            columns = [column[0] for column in cursor.description]
            rows = [
                {key: str(value) if isinstance(value, Decimal) else value
                 for key, value in zip(columns, row)}
                for row in cursor.fetchall()
            ]
    except (oracledb.Error, RuntimeError, ValueError):
        LOG.exception("RM query failed")
        raise HTTPException(status_code=503, detail="RM database unavailable") from None
    return {"total": len(rows), "data": rows}
