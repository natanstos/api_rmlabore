import os
import unittest
from datetime import datetime
from decimal import Decimal
from unittest.mock import patch

import oracledb
from fastapi.testclient import TestClient

from app.main import SQL, SQL_ACESSOS_POR_COLABORADOR, SQL_EVENTOS_PROGRAMADOS, SQL_FERIAS, SQL_FGTS, SQL_INSS, SQL_INSERIR_EVENTO_PROGRAMADO, SQL_IRRF, SQL_QUINZENA, app


class FakeCursor:
    description = [(name,) for name in (
        "CODCOLIGADA", "CODFILIAL", "FILIAL_WINTHOR", "CODSECAO",
        "CCUSTO", "PROVENTOS", "HORASX", "AJ_CUSTO", "COMISSAO",
    )]

    def __init__(self):
        self.statement = None
        self.parameters = None
        self.fetch_decimals = None

    def execute(self, statement, parameters, **kwargs):
        self.statement = statement
        self.parameters = parameters
        self.fetch_decimals = kwargs.get("fetch_decimals")

    def fetchall(self):
        return [(1, 2, 3, "S1", "C1", Decimal("10.25"),
                 Decimal("8"), Decimal("0"), Decimal("1.50"))]


class FakeConnection:
    def __init__(self, cursor=None):
        self.cursor_obj = cursor or FakeCursor()
        self.closed = False
        self.commits = 0
        self.rollbacks = 0

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.closed = True

    def cursor(self):
        return self.cursor_obj

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


class ApiTest(unittest.TestCase):
    def setUp(self):
        self.environment = patch.dict(os.environ, {"API_KEY": "test-secret"})
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.client = TestClient(app)
        self.url = "/api/v1/rateio-folha?codcoligada=1&codfilial=2&anocomp=2026&mes=12"

    def test_query_binds_all_filters_and_preserves_decimal_precision(self):
        connection = FakeConnection()
        with patch("app.main.db_connection", return_value=connection):
            response = self.client.get(self.url, headers={"X-API-Key": "test-secret"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 1)
        self.assertEqual(response.json()["data"][0]["PROVENTOS"], "10.25")
        self.assertIs(connection.cursor_obj.statement, SQL)
        self.assertEqual(connection.cursor_obj.parameters, {
            "CODCOLIGADA": 1, "CODFILIAL": 2, "ANOCOMP": 2026, "MES": 12,
        })
        self.assertTrue(connection.cursor_obj.fetch_decimals)
        self.assertTrue(connection.closed)

    def test_refeitorio_uses_suricato_and_inclusive_access_dates(self):
        url = ("/api/v1/acessos-refeitorio?codcoligada=1&codfilial=2"
               "&datainicio=2026-12-01&datafim=2026-12-01")
        headers = {"X-API-Key": "test-secret"}
        connection = FakeConnection()
        with patch("app.main.db_connection", return_value=connection) as connect:
            self.assertEqual(self.client.get(url).status_code, 401)
            self.assertEqual(self.client.get(url.replace("datafim=2026-12-01", "datafim=2026-11-30"),
                                             headers=headers).status_code, 422)
            connect.assert_not_called()
            response = self.client.get(url, headers=headers)
            connect.assert_called_once_with("SURICATO")
        self.assertEqual(response.status_code, 200)
        self.assertIn("FROM DTI_VW_ACESSOS_REFEITORIO", connection.cursor_obj.statement)
        self.assertEqual(connection.cursor_obj.parameters, {
            "CODCOLIGADA": 1, "CODFILIAL": 2, "DATAINICIO": datetime(2026, 12, 1),
            "DATAFIM_EXCLUSIVE": datetime(2026, 12, 2),
        })

    def test_refeitorio_por_colaborador_returns_counts_by_meal_without_prices(self):
        class MealsCursor(FakeCursor):
            description = [(name,) for name in (
                "CODCOLIGADA", "FILIAL", "CHAPA", "NOME", "REFEICAO", "QUANTIDADE",
            )]

            def fetchall(self):
                return [
                    (1, 2, "0001", "Ana", "Almoço", 2),
                    (1, 2, "0001", "Ana", "Cafe", 1),
                    (1, 2, "0002", "Bia", "fora_horario", 1),
                ]

        connection = FakeConnection(MealsCursor())
        url = ("/api/v1/acessos-refeitorio/por-colaborador?codcoligada=1"
               "&codfilial=2&datainicio=2026-12-01&datafim=2026-12-31")
        with patch("app.main.db_connection", return_value=connection):
            response = self.client.get(url, headers={"X-API-Key": "test-secret"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 2)
        self.assertEqual(response.json()["data"][0], {
            "CODCOLIGADA": 1, "FILIAL": 2, "CHAPA": "0001", "NOME": "Ana",
            "QUANTIDADE": 3,
            "REFEICOES": [
                {"REFEICAO": "Almoço", "QUANTIDADE": 2},
                {"REFEICAO": "Cafe", "QUANTIDADE": 1},
            ],
        })
        self.assertEqual(response.json()["data"][1]["REFEICOES"], [
            {"REFEICAO": "fora_horario", "QUANTIDADE": 1},
        ])
        self.assertIs(connection.cursor_obj.statement, SQL_ACESSOS_POR_COLABORADOR)
        self.assertTrue(connection.closed)

        all_filials_url = url.replace("&codfilial=2", "")
        all_filials_connection = FakeConnection(MealsCursor())
        with patch("app.main.db_connection", return_value=all_filials_connection) as connect:
            all_filials = self.client.get(all_filials_url,
                                          headers={"X-API-Key": "test-secret"})
            self.assertEqual(self.client.get(all_filials_url.replace("codcoligada=1&", ""),
                                             headers={"X-API-Key": "test-secret"}).status_code, 422)
            self.assertEqual(self.client.get(all_filials_url + "&codfilial=0",
                                             headers={"X-API-Key": "test-secret"}).status_code, 422)
            connect.assert_called_once_with("SURICATO")
        self.assertEqual(all_filials.status_code, 200)
        self.assertIsNone(all_filials_connection.cursor_obj.parameters["CODFILIAL"])
        self.assertEqual(all_filials_connection.cursor_obj.parameters["CODCOLIGADA"], 1)
        self.assertIn(":CODFILIAL IS NULL", SQL_ACESSOS_POR_COLABORADOR)

        other_route = all_filials_url.replace("/por-colaborador", "/por-refeicao")
        self.assertEqual(self.client.get(other_route,
                                         headers={"X-API-Key": "test-secret"}).status_code, 422)

    def test_rejects_missing_key_and_invalid_month(self):
        self.assertEqual(self.client.get(self.url).status_code, 401)
        invalid = self.client.get(self.url.replace("mes=12", "mes=13"),
                                  headers={"X-API-Key": "test-secret"})
        self.assertEqual(invalid.status_code, 422)

    def test_quinzena_uses_its_view_columns_and_binds(self):
        class QuinzenaCursor(FakeCursor):
            description = [(name,) for name in (
                "CODCOLIGADA", "CODFILIAL", "FILIAL_WINTHOR", "CODSECAO",
                "CCUSTO", "PROVENTOS", "COMISSAO",
            )]

            def fetchall(self):
                return [(1, 2, 3, "S1", "C1", Decimal("10.25"), Decimal("1.50"))]

        connection = FakeConnection(QuinzenaCursor())
        url = self.url.replace("rateio-folha", "rateio-quinzena")
        with patch("app.main.db_connection", return_value=connection):
            response = self.client.get(url, headers={"X-API-Key": "test-secret"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 1)
        self.assertEqual(list(response.json()["data"][0]), [
            "CODCOLIGADA", "CODFILIAL", "FILIAL_WINTHOR", "CODSECAO",
            "CCUSTO", "PROVENTOS", "COMISSAO",
        ])
        self.assertEqual(response.json()["data"][0]["COMISSAO"], "1.50")
        self.assertIs(connection.cursor_obj.statement, SQL_QUINZENA)
        self.assertEqual(connection.cursor_obj.parameters, {
            "CODCOLIGADA": 1, "CODFILIAL": 2, "ANOCOMP": 2026, "MES": 12,
        })
        self.assertTrue(connection.closed)
        self.assertEqual(self.client.get(url).status_code, 401)

    def test_fgts_and_irrf_keep_competence_filters_and_exact_columns(self):
        class RateioCursor(FakeCursor):
            def __init__(self, value_column):
                super().__init__()
                self.description = [(name,) for name in (
                    "CODCOLIGADA", "CODFILIAL", "FILIAL_WINTHOR", "CODSECAO",
                    "CCUSTO", value_column,
                )]

            def fetchall(self):
                return [(1, 2, 3, "S1", "C1", Decimal("10.25"))]

        for route, statement, value_column in (
            ("rateio-fgts", SQL_FGTS, "FGTS"),
            ("rateio-irrf", SQL_IRRF, "IRRF"),
        ):
            with self.subTest(route=route):
                connection = FakeConnection(RateioCursor(value_column))
                url = self.url.replace("rateio-folha", route)
                with patch("app.main.db_connection", return_value=connection):
                    response = self.client.get(url, headers={"X-API-Key": "test-secret"})

                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["total"], 1)
                self.assertEqual(list(response.json()["data"][0]), [
                    "CODCOLIGADA", "CODFILIAL", "FILIAL_WINTHOR",
                    "CODSECAO", "CCUSTO", value_column,
                ])
                self.assertEqual(response.json()["data"][0][value_column], "10.25")
                self.assertIs(connection.cursor_obj.statement, statement)
                self.assertEqual(connection.cursor_obj.parameters, {
                    "CODCOLIGADA": 1, "CODFILIAL": 2, "ANOCOMP": 2026, "MES": 12,
                })
                self.assertTrue(connection.cursor_obj.fetch_decimals)
                self.assertTrue(connection.closed)
                self.assertEqual(self.client.get(url).status_code, 401)
                invalid = self.client.get(
                    url.replace("mes=12", "mes=13"),
                    headers={"X-API-Key": "test-secret"},
                )
                self.assertEqual(invalid.status_code, 422)

    def test_ferias_filters_inclusive_overlapping_period(self):
        class FeriasCursor(FakeCursor):
            description = [(name,) for name in (
                "CODCOLIGADA", "CODFILIAL", "FILIAL_WINTHOR", "CODSECAO",
                "CCUSTO", "FERIAS",
            )]

            def fetchall(self):
                return [(1, 2, 3, "S1", "C1", Decimal("10.25"))]

        connection = FakeConnection(FeriasCursor())
        url = (
            "/api/v1/rateio-ferias?codcoligada=1&codfilial=2"
            "&datainicio=2026-12-01&datafim=2026-12-31"
        )
        with patch("app.main.db_connection", return_value=connection):
            response = self.client.get(url, headers={"X-API-Key": "test-secret"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["data"][0]["FERIAS"], "10.25")
        self.assertIs(connection.cursor_obj.statement, SQL_FERIAS)
        self.assertEqual(connection.cursor_obj.parameters, {
            "CODCOLIGADA": 1,
            "CODFILIAL": 2,
            "DATAINICIO": datetime(2026, 12, 1),
            "DATAFIM_EXCLUSIVE": datetime(2027, 1, 1),
        })
        self.assertIn("DATAINICIO < :DATAFIM_EXCLUSIVE", SQL_FERIAS)
        self.assertIn("DATAFIM >= :DATAINICIO", SQL_FERIAS)
        self.assertIn("SEMBANCO = 0", SQL_FERIAS)
        self.assertIn("SUM(FERIAS) AS FERIAS", SQL_FERIAS)
        self.assertIn(
            "GROUP BY CODCOLIGADA, CODFILIAL, FILIAL_WINTHOR, CODSECAO, CCUSTO",
            SQL_FERIAS,
        )
        self.assertTrue(connection.closed)
        self.assertEqual(self.client.get(url).status_code, 401)
        self.assertEqual(self.client.get(
            url.replace("datafim=2026-12-31", "datafim=2026-11-30"),
            headers={"X-API-Key": "test-secret"},
        ).status_code, 422)
        self.assertEqual(self.client.get(
            "/api/v1/rateio-ferias?codcoligada=1&codfilial=2&anocomp=2026&mes=12",
            headers={"X-API-Key": "test-secret"},
        ).status_code, 422)

    def test_inss_returns_all_components_with_competence_filters(self):
        fields = (
            "CODCOLIGADA", "CODFILIAL", "FILIAL_WINTHOR", "CODSECAO",
            "OBRA", "ANOCOMP", "MESCOMP", "CCUSTO", "BASEINSS",
            "EMPRESA", "ACIDTRAB", "SEGURADOS", "SLFAMILIA",
            "SLMATERNIDADE", "TERCEIROS", "VALOR_TOTAL",
        )

        class InssCursor(FakeCursor):
            description = [(name,) for name in fields]

            def fetchall(self):
                return [(
                    1, 2, "5", "100", "N", 2026, 12, "Centro",
                    Decimal("100.00"), Decimal("20.00"), Decimal("2.00"),
                    Decimal("8.00"), Decimal("1.00"), Decimal("0.00"),
                    Decimal("5.00"), Decimal("34.00"),
                )]

        connection = FakeConnection(InssCursor())
        url = self.url.replace("rateio-folha", "rateio-inss")
        with patch("app.main.db_connection", return_value=connection):
            response = self.client.get(url, headers={"X-API-Key": "test-secret"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 1)
        self.assertEqual(list(response.json()["data"][0]), list(fields))
        self.assertEqual(response.json()["data"][0]["VALOR_TOTAL"], "34.00")
        self.assertIs(connection.cursor_obj.statement, SQL_INSS)
        self.assertEqual(connection.cursor_obj.parameters, {
            "CODCOLIGADA": 1, "CODFILIAL": 2, "ANOCOMP": 2026, "MES": 12,
        })
        self.assertTrue(connection.cursor_obj.fetch_decimals)
        self.assertTrue(connection.closed)
        self.assertEqual(self.client.get(url).status_code, 401)
        self.assertEqual(self.client.get(
            url.replace("mes=12", "mes=13"),
            headers={"X-API-Key": "test-secret"},
        ).status_code, 422)

    def test_swagger_uses_relative_openapi_url(self):
        response = self.client.get("/docs")
        self.assertEqual(response.status_code, 200)
        self.assertIn("url: 'openapi.json'", response.text)
        self.assertEqual(self.client.get("/openapi.json").status_code, 200)

    def test_eventos_programados_filters_valid_competence_and_optional_fields(self):
        class EventosCursor(FakeCursor):
            description = [(name,) for name in (
                "CODCOLIGADA", "CHAPA", "CODEVENTO", "ID", "MESINIC", "ANOINIC",
                "MESFIM", "ANOFIM", "SEMPREVALIDO", "TIPO", "COMPLEMENTO1",
                "COMPLEMENTO2", "CODCCUSTO", "VALOR", "RECCREATEDBY",
                "RECCREATEDON", "RECMODIFIEDBY", "RECMODIFIEDON",
            )]

            def fetchall(self):
                return [(1, "0001", "100", 2, 1, 2026, None, None, 1, 3,
                         None, None, "10", Decimal("123.45"), "RM", None, None, None)]

        connection = FakeConnection(EventosCursor())
        url = ("/api/v1/eventos-programados?codcoligada=1&anocomp=2026&mes=12"
               "&chapa=0001&codevento=100")
        headers = {"X-API-Key": "test-secret"}
        with patch("app.main.db_connection", return_value=connection):
            response = self.client.get(url, headers=headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 1)
        self.assertEqual(response.json()["data"][0]["VALOR"], "123.45")
        self.assertEqual(list(response.json()["data"][0]), [name for name, in EventosCursor.description])
        self.assertIs(connection.cursor_obj.statement, SQL_EVENTOS_PROGRAMADOS)
        self.assertEqual(connection.cursor_obj.parameters, {
            "CODCOLIGADA": 1, "COMPETENCIA": 202612,
            "CHAPA": "0001", "CODEVENTO": "100",
        })
        self.assertIn("SEMPREVALIDO = 1 OR", SQL_EVENTOS_PROGRAMADOS)
        self.assertTrue(connection.closed)
        self.assertEqual(self.client.get(url).status_code, 401)
        self.assertEqual(self.client.get(url.replace("mes=12", "mes=13"),
                                         headers=headers).status_code, 422)

    def test_insert_scheduled_event_commits_bound_values(self):
        payload = {
            "CODCOLIGADA": 1, "CHAPA": "0001", "CODEVENTO": "100",
            "ID": 2, "MESINIC": 12, "ANOINIC": 2026, "SEMPREVALIDO": 1,
            "TIPO": 3, "VALOR": "123.45",
        }
        connection = FakeConnection()
        url = "/api/v1/eventos-programados"
        headers = {"X-API-Key": "test-secret"}
        with patch("app.main.db_connection", return_value=connection) as connect:
            self.assertEqual(self.client.post(url, json=payload).status_code, 401)
            self.assertEqual(self.client.post(url, json={**payload, "MESINIC": 13},
                                              headers=headers).status_code, 422)
            self.assertEqual(self.client.post(url, json={**payload, "SEMPREVALIDO": 0},
                                              headers=headers).status_code, 422)
            connect.assert_not_called()
            response = self.client.post(url, json=payload, headers=headers)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json(), {
            "CODCOLIGADA": 1, "CHAPA": "0001", "CODEVENTO": "100", "ID": 2,
        })
        self.assertIs(connection.cursor_obj.statement, SQL_INSERIR_EVENTO_PROGRAMADO)
        self.assertEqual(connection.cursor_obj.parameters["VALOR"], Decimal("123.45"))
        self.assertEqual(connection.cursor_obj.parameters["CHAPA"], "0001")
        self.assertEqual(connection.commits, 1)
        self.assertEqual(connection.rollbacks, 0)
        self.assertTrue(connection.closed)

    def test_insert_scheduled_event_duplicate_rolls_back(self):
        class DuplicateCursor(FakeCursor):
            def execute(self, statement, parameters, **kwargs):
                raise oracledb.IntegrityError(type("OracleError", (), {"code": 1})())

        payload = {
            "CODCOLIGADA": 1, "CHAPA": "0001", "CODEVENTO": "100",
            "ID": 2, "MESINIC": 12, "ANOINIC": 2026, "SEMPREVALIDO": 1,
            "TIPO": 3,
        }
        connection = FakeConnection(DuplicateCursor())
        with patch("app.main.db_connection", return_value=connection):
            response = self.client.post("/api/v1/eventos-programados", json=payload,
                                        headers={"X-API-Key": "test-secret"})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(connection.commits, 0)
        self.assertEqual(connection.rollbacks, 1)

    def test_database_error_returns_no_internal_details(self):
        with patch("app.main.db_connection", side_effect=oracledb.DatabaseError("secret")):
            response = self.client.get(self.url, headers={"X-API-Key": "test-secret"})
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("secret", response.text)


if __name__ == "__main__":
    unittest.main()
