import time
import unittest
from unittest.mock import patch

from backend.app import chuva


class TestChuva(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        chuva.chuva_prevista.cache.clear()

    def tearDown(self):
        chuva.chuva_prevista.cache.clear()

    async def test_dimensoes_grade_e_lotes(self):
        self.assertEqual((chuva.NX, chuva.NY), (19, 13))

        t0 = int(time.time())
        tempos = [t0 - 3600] + [t0 + 3600 * k for k in range(1, 51)]
        lotes = []

        async def fake_get_json(_url, params=None, **_kw):
            lats = params["latitude"].split(",")
            lons = params["longitude"].split(",")
            self.assertEqual(len(lats), len(lons))
            lotes.append(len(lats))
            n_t = len(tempos)
            ponto = {
                "hourly": {
                    "time": tempos,
                    "precipitation_ecmwf_ifs025": [3.0] * n_t,
                    "precipitation_gfs_seamless": [6.0] * n_t,
                    "precipitation_icon_seamless": [None] * n_t,
                    "cloud_cover_ecmwf_ifs025": [40] * n_t,
                    "cloud_cover_gfs_seamless": [60] * n_t,
                    "cloud_cover_icon_seamless": [80] * n_t,
                }
            }
            return [ponto] * len(lats)

        with patch.object(chuva, "get_json", side_effect=fake_get_json):
            res = await chuva.chuva_prevista(-29.75, -52.5)

        self.assertEqual(lotes, [150, 97])
        self.assertEqual(sum(lotes), 247)
        self.assertEqual(res["nx"], 19)
        self.assertEqual(res["ny"], 13)
        self.assertEqual(res["modelos"], ["ECMWF", "GFS", "ICON"])
        self.assertEqual(len(res["tempos"]), 48)
        self.assertTrue(all(t > t0 for t in res["tempos"]))
        self.assertEqual(len(res["quadros"]), 48)
        self.assertEqual(len(res["quadros"][0]), 247)
        self.assertEqual(len(res["nuvens"]), 48)
        self.assertEqual(len(res["nuvens"][0]), 247)
        self.assertEqual(res["quadros"][0][0], 4.5)
        self.assertEqual(res["nuvens"][0][0], 60)
