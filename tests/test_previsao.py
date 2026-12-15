import unittest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

from backend.app import previsao


class TestPrevisaoUnit(unittest.TestCase):
    def test_severidade_consenso_e_chuvoso(self):
        self.assertEqual(previsao.consenso_codigo([0, 61]), 61)
        self.assertEqual(previsao.consenso_codigo([0, 2, 2, 95]), 2)
        self.assertIsNone(previsao.consenso_codigo([]))
        self.assertFalse(previsao.chuvoso(0))
        self.assertTrue(previsao.chuvoso(51))
        self.assertTrue(previsao.chuvoso(95))

    def test_codigos_met_e_texto(self):
        self.assertEqual(previsao.met_codigo("heavyrain_day"), 65)
        self.assertEqual(previsao.met_codigo("lightrainshowersandthunder_night"), 95)
        self.assertIsNone(previsao.met_codigo(None))
        self.assertEqual(previsao.texto_codigo("Pancadas de chuva"), 80)
        self.assertEqual(previsao.texto_codigo("Tempestade isolada"), 95)
        self.assertEqual(previsao.texto_codigo("Céu claro"), 0)

    def test_agregar_dias_respeita_fuso_utc_vs_brasil(self):
        class FakeDateTime(datetime):
            @classmethod
            def now(cls, tz=None):
                # 2026-12-16 01:00 UTC = 2026-12-15 22:00 BRT (-03:00)
                base = datetime(2026, 12, 16, 1, 0, 0, tzinfo=timezone.utc)
                return base.astimezone(tz) if tz else base.replace(tzinfo=None)

        fontes = [{
            "id": "m1",
            "dias": {
                "2026-12-14": previsao.dia(20, 10, 0, 0, 10, 0),
                "2026-12-15": previsao.dia(25, 15, 2, 50, 15, 61),
                "2026-12-16": previsao.dia(27, 17, 0, 10, 12, 1),
            },
        }]
        with patch.object(previsao, "datetime", FakeDateTime):
            br = previsao.agregar_dias(fontes, offset=-10800)
            utc = previsao.agregar_dias(fontes, offset=0)

        self.assertEqual([d["data"] for d in br], ["2026-12-15", "2026-12-16"])
        self.assertEqual([d["data"] for d in utc], ["2026-12-16"])

    def test_agregar_dias_estatisticas_e_confianca(self):
        fontes_alta = [
            {"id": f"f{i}", "dias": {"2099-01-01": previsao.dia(t, 15, 3.0, 80, 20, 61)}}
            for i, t in enumerate([25.0, 25.5, 25.2, 24.8])
        ]
        res_alta = previsao.agregar_dias(fontes_alta, offset=-10800)
        self.assertEqual(len(res_alta), 1)
        d = res_alta[0]
        self.assertEqual(d["n_fontes"], 4)
        self.assertEqual(d["confianca"], "alta")
        self.assertEqual(d["concordancia_chuva"], 100)
        self.assertEqual(d["prob_chuva"], 90)

        fontes_baixa = [
            {"id": f"f{i}", "dias": {"2099-01-01": previsao.dia(t, 15, 0, 10, 10, 0)}}
            for i, t in enumerate([20, 28, 32, 18])
        ]
        res_baixa = previsao.agregar_dias(fontes_baixa, offset=-10800)
        self.assertEqual(res_baixa[0]["confianca"], "baixa")

    def test_agregar_horas(self):
        series = {
            "m1": {"2099-01-01T12:00": {"temp": 20.0, "chuva": 1.0, "prob": 40}},
            "m2": {"2099-01-01T12:00": {"temp": 22.0, "chuva": 3.0, "prob": 60}},
        }
        horas = previsao.agregar_horas(series)
        self.assertEqual(len(horas), 1)
        self.assertEqual(horas[0]["temp"], 21.0)
        self.assertEqual(horas[0]["temp_min"], 20.0)
        self.assertEqual(horas[0]["temp_max"], 22.0)
        self.assertEqual(horas[0]["chuva"], 2.0)
        self.assertEqual(horas[0]["prob"], 50)
        self.assertEqual(horas[0]["n"], 2)


class TestPrevisaoAsync(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        previsao.previsao.cache.clear()

    def tearDown(self):
        previsao.previsao.cache.clear()

    async def test_previsao_paralela_e_tolerancia_a_falhas(self):
        fake_om = (
            [{"id": "ecmwf_ifs025", "nome": "ECMWF IFS", "org": "UE", "tipo": "Modelo",
              "url": "https://open-meteo.com", "dias": {"2099-01-01": previsao.dia(26, 16, 2, 60, 20, 61)}}],
            {"ecmwf_ifs025": {"2099-01-01T12:00": {"temp": 23.0, "chuva": 0.5, "prob": 40}}},
            -10800,
            "America/Sao_Paulo",
        )
        fake_atual = {
            "temp": 22.0, "sensacao": 22.5, "umidade": 70, "vento": 12.0, "rajada": 20.0,
            "dir_vento": 90, "pressao": 1013.0, "nuvens": 40, "chuva": 0.0,
            "codigo": 2, "dia": True, "hora": "2099-01-01T12:00", "nascer": "06:00", "ocaso": "19:00", "uv": 7.0,
        }
        fake_met_raw = {
            "properties": {
                "timeseries": [
                    {
                        "time": f"2099-01-01T{h:02d}:00:00Z",
                        "data": {
                            "instant": {"details": {
                                "air_temperature": 24.0, "relative_humidity": 65, "wind_speed": 3.0,
                                "air_pressure_at_sea_level": 1014.0, "cloud_area_fraction": 30, "wind_from_direction": 100,
                            }},
                            "next_1_hours": {"summary": {"symbol_code": "partlycloudy_day"},
                                             "details": {"precipitation_amount": 0.0, "probability_of_precipitation": 20}},
                            "next_6_hours": {"summary": {"symbol_code": "partlycloudy_day"},
                                             "details": {"precipitation_amount": 0.0, "probability_of_precipitation": 20}},
                        },
                    }
                    for h in (9, 12, 15, 18)
                ]
            }
        }
        fake_inmet = {
            "id": "inmet", "nome": "INMET", "org": "INMET", "tipo": "Nacional",
            "url": "https://portal.inmet.gov.br/",
            "dias": {"2099-01-01": previsao.dia(25, 15, None, None, None, 2, "Parcialmente nublado")},
        }

        with patch.object(previsao, "f_openmeteo", AsyncMock(return_value=fake_om)), \
             patch.object(previsao, "f_openmeteo_atual", AsyncMock(return_value=fake_atual)), \
             patch.object(previsao, "_fetch_metno", AsyncMock(return_value=fake_met_raw)), \
             patch.object(previsao, "f_wttr", AsyncMock(side_effect=TimeoutError("timeout"))), \
             patch.object(previsao, "f_7timer", AsyncMock(side_effect=RuntimeError("erro"))), \
             patch.object(previsao, "f_inmet", AsyncMock(return_value=fake_inmet)):
            res = await previsao.previsao(-29.7175, -52.4258, "4316808")

        ids_fontes = {f["id"] for f in res["fontes"]}
        self.assertEqual(ids_fontes, {"ecmwf_ifs025", "metno", "inmet"})
        self.assertIn("wttr", res["erros"])
        self.assertIn("7timer", res["erros"])
        self.assertEqual(res["timezone"], "America/Sao_Paulo")
        self.assertTrue(res["gerado"].endswith("+00:00"))
        self.assertTrue(res["dias"])
        self.assertTrue(res["horas"])
