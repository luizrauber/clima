import unittest
from unittest.mock import AsyncMock, patch

try:
    from fastapi.testclient import TestClient
    from backend.app import chuva, geo, main
    HAS_FASTAPI = True
except ImportError:
    HAS_FASTAPI = False


@unittest.skipUnless(HAS_FASTAPI, "fastapi não instalado neste interpretador")
class TestAPI(unittest.TestCase):
    def setUp(self):
        main.satelite.cache.clear()
        main.radar.cache.clear()
        geo.buscar.cache.clear()
        chuva.chuva_prevista.cache.clear()

    def tearDown(self):
        main.satelite.cache.clear()
        main.radar.cache.clear()
        geo.buscar.cache.clear()
        chuva.chuva_prevista.cache.clear()

    def test_saude_e_index(self):
        with TestClient(main.app) as c:
            r = c.get("/api/saude")
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.json(), {"ok": True})

            idx = c.get("/")
            self.assertEqual(idx.status_code, 200)
            self.assertEqual(idx.headers.get("cache-control"), "no-cache")
            self.assertIn("HubClima", idx.text)
            self.assertIn('id="tela-local"', idx.text)
            self.assertIn('id="btn-tema"', idx.text)

    def test_local_validacao_e_gzip(self):
        with TestClient(main.app) as c:
            r = c.get("/api/local", params={"lat": -29.7175, "lon": -52.4258},
                      headers={"Accept-Encoding": "gzip"})
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.headers.get("content-encoding"), "gzip")
            d = r.json()
            self.assertEqual(d["nome"], "Santa Cruz do Sul")
            self.assertEqual(d["uf"], "RS")
            self.assertGreater(d["n_cidades"], 0)

            bad = c.get("/api/local", params={"lat": 999, "lon": 0})
            self.assertEqual(bad.status_code, 422)

    def test_buscar(self):
        with TestClient(main.app) as c, \
             patch.object(geo, "get_json", AsyncMock(return_value={})):
            r = c.get("/api/buscar", params={"q": "santa cruz do sul"})
        self.assertEqual(r.status_code, 200)
        nomes = [x["nome"] for x in r.json()]
        self.assertIn("Santa Cruz do Sul", nomes)

    def test_satelite_tolera_camada_ausente(self):
        xml = """<Capabilities>
          <Layer>
            <ows:Identifier>GOES-East_ABI_GeoColor</ows:Identifier>
            <Dimension><Default>2026-12-15T15:00:00Z</Default></Dimension>
            <TileMatrixSetLink><TileMatrixSet>GoogleMapsCompatible_Level7</TileMatrixSet></TileMatrixSetLink>
          </Layer>
          <Layer>
            <ows:Identifier>GOES-East_ABI_Band13_Clean_Infrared</ows:Identifier>
            <Dimension><Default>2026-12-15T15:10:00Z</Default></Dimension>
            <TileMatrixSetLink><TileMatrixSet>GoogleMapsCompatible_Level6</TileMatrixSet></TileMatrixSetLink>
          </Layer>
        </Capabilities>"""
        with TestClient(main.app) as c, \
             patch.object(main, "get_text", AsyncMock(return_value=xml)):
            r = c.get("/api/satelite")
        self.assertEqual(r.status_code, 200)
        d = r.json()
        self.assertEqual(d["GOES-East_ABI_GeoColor"], {"ultimo": "2026-12-15T15:00:00Z", "nivel": 7})
        self.assertEqual(d["GOES-East_ABI_Band13_Clean_Infrared"], {"ultimo": "2026-12-15T15:10:00Z", "nivel": 6})
        self.assertEqual(d["GOES-East_ABI_Air_Mass"], {"ultimo": None, "nivel": 6})

    def test_chuva_prevista_arredonda_025(self):
        mock_chuva = AsyncMock(return_value={"nx": 19, "ny": 13, "tempos": [], "quadros": [], "nuvens": []})
        with TestClient(main.app) as c, \
             patch.object(chuva, "chuva_prevista", mock_chuva):
            r = c.get("/api/chuva-prevista", params={"lat": -29.7175, "lon": -52.4258})
        self.assertEqual(r.status_code, 200)
        mock_chuva.assert_awaited_once_with(-29.75, -52.5)
