import unittest
from unittest.mock import AsyncMock, patch

from backend.app import geo


class TestGeo(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        geo.buscar.cache.clear()

    def tearDown(self):
        geo.buscar.cache.clear()

    async def test_municipios_carrega_local_sem_rede(self):
        geo._municipios = None
        with patch.object(geo, "get_text", side_effect=AssertionError("rede não permitida")):
            muns = await geo.municipios()
        self.assertGreaterEqual(len(muns), 5500)
        amostra = muns[0]
        for campo in ("ibge", "nome", "uf", "estado", "lat", "lon", "pop"):
            self.assertIn(campo, amostra)

    async def test_descrever_brasil_e_exterior(self):
        scs = await geo.descrever(-29.7175, -52.4258)
        self.assertEqual(scs["nome"], "Santa Cruz do Sul")
        self.assertEqual(scs["uf"], "RS")
        self.assertTrue(scs["brasil"])
        self.assertTrue(scs["ibge"])

        ny = await geo.descrever(40.7128, -74.0060)
        self.assertFalse(ny["brasil"])
        self.assertIsNone(ny["ibge"])

    async def test_no_raio_ordenado_e_limite(self):
        perto = await geo.no_raio(-29.7175, -52.4258, 150)
        self.assertTrue(perto)
        self.assertEqual(perto[0]["nome"], "Santa Cruz do Sul")
        self.assertLess(perto[0]["dist"], 2.0)
        dists = [c["dist"] for c in perto]
        self.assertEqual(dists, sorted(dists))
        self.assertTrue(all(d <= 150 for d in dists))

    async def test_buscar_base_local_e_dedup_openmeteo(self):
        self.assertEqual(await geo.buscar("a"), [])

        fake_om = {
            "results": [
                {"name": "Santa Cruz do Sul", "latitude": -29.72, "longitude": -52.43,
                 "admin1": "Rio Grande do Sul", "country": "Brasil"},
                {"name": "Santa Cruz de Tenerife", "latitude": 28.46, "longitude": -16.25,
                 "admin1": "Canárias", "country": "Espanha"},
            ]
        }
        with patch.object(geo, "get_json", AsyncMock(return_value=fake_om)):
            res = await geo.buscar("Santa Cruz")

        nomes = [r["nome"] for r in res]
        self.assertEqual(nomes.count("Santa Cruz do Sul"), 1)
        self.assertIn("Santa Cruz de Tenerife", nomes)
