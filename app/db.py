"""Oracle Thick connection using environment configuration."""

import os
import logging

import oracledb


LOG = logging.getLogger(__name__)


def required_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def init_oracle_client() -> None:
    if not oracledb.is_thin_mode():
        return
    lib_dir = os.getenv("ORACLE_CLIENT_LIB_DIR", "").strip()
    if lib_dir:
        oracledb.init_oracle_client(lib_dir=lib_dir)
    else:
        oracledb.init_oracle_client()


def db_connection(prefix: str = "ORACLE") -> oracledb.Connection:
    init_oracle_client()
    connection = oracledb.connect(
        user=required_env(f"{prefix}_USER"),
        password=required_env(f"{prefix}_PASSWORD"),
        dsn=required_env(f"{prefix}_DSN"),
        tcp_connect_timeout=10,
    )
    LOG.info("Oracle connection established")
    return connection
