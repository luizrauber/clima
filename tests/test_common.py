import asyncio
import unittest

from backend.app import common


class TestCommonSync(unittest.TestCase):
    def test_haversine(self):
        self.assertEqual(common.haversine(-29.7175, -52.4258, -29.7175, -52.4258), 0.0)
        dist = common.haversine(-29.7175, -52.4258, -30.0346, -51.2177)
        self.assertGreaterEqual(dist, 115.0)
        self.assertLessEqual(dist, 130.0)

    def test_sem_acento_e_norm(self):
        self.assertEqual(common.sem_acento("São José do Guaíba"), "Sao Jose do Guaiba")
        self.assertEqual(common.norm("  São José do Guaíba  "), "sao jose do guaiba")
        self.assertEqual(common.norm(None), "")

    def test_media_e_desvio(self):
        self.assertIsNone(common.media([]))
        self.assertIsNone(common.media([None, None]))
        self.assertEqual(common.media([10, None, 20]), 15.0)

        self.assertIsNone(common.desvio([]))
        self.assertIsNone(common.desvio([42]))
        self.assertIsNone(common.desvio([42, None]))
        self.assertAlmostEqual(common.desvio([10, 20, 30]), 10.0)


class TestCommonAsync(unittest.IsolatedAsyncioTestCase):
    async def test_cached_singleflight_e_erro(self):
        chamadas = 0

        @common.cached(ttl=60, maxsize=4)
        async def fn(x):
            nonlocal chamadas
            chamadas += 1
            await asyncio.sleep(0.01)
            if x == "erro":
                raise ValueError("falha simulada")
            return x * 10

        r1, r2 = await asyncio.gather(fn(2), fn(2))
        self.assertEqual(r1, 20)
        self.assertEqual(r2, 20)
        self.assertEqual(chamadas, 1)

        with self.assertRaises(ValueError):
            await fn("erro")
        self.assertNotIn((("erro",), ()), fn.cache)

        # Deve permitir nova tentativa após erro ter limpado a chave
        with self.assertRaises(ValueError):
            await fn("erro")
        self.assertEqual(chamadas, 3)

    async def test_cached_lru(self):
        chamadas = 0

        @common.cached(ttl=60, maxsize=2)
        async def fn(x):
            nonlocal chamadas
            chamadas += 1
            return x

        await fn(1)
        await fn(2)
        await fn(1)  # move 1 para mais recente; 2 passa a ser o LRU
        await fn(3)  # deve remover 2

        self.assertEqual(len(fn.cache), 2)
        self.assertIn(((1,), ()), fn.cache)
        self.assertIn(((3,), ()), fn.cache)
        self.assertNotIn(((2,), ()), fn.cache)
        self.assertEqual(chamadas, 3)

    async def test_cached_ttl_expiracao(self):
        chamadas = 0

        @common.cached(ttl=0.05, maxsize=4)
        async def fn(x):
            nonlocal chamadas
            chamadas += 1
            return x + chamadas

        v1 = await fn(10)
        await asyncio.sleep(0.06)
        v2 = await fn(10)
        self.assertEqual(chamadas, 2)
        self.assertNotEqual(v1, v2)

    async def test_close_client(self):
        await common.close_client()
        cli = common.client()
        self.assertIsNotNone(cli)
        await common.close_client()
        self.assertIsNone(common._client)
        await common.close_client()  # idempotente
        self.assertIsNone(common._client)
