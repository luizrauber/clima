import json
import unittest
from unittest.mock import AsyncMock, patch

from backend.app import alertas, noticias


class TestAlertasNoticiasUnit(unittest.TestCase):
    def test_dist_poligono_polygon_e_multipolygon(self):
        poly = {
            "type": "Polygon",
            "coordinates": [[
                [-52.6, -29.9], [-52.2, -29.9], [-52.2, -29.5], [-52.6, -29.5], [-52.6, -29.9]
            ]],
        }
        self.assertEqual(alertas.dist_poligono(-29.7, -52.4, poly), 0.0)

        dist_norte = alertas.dist_poligono(-28.5, -52.4, poly)
        self.assertGreaterEqual(dist_norte, 105.0)
        self.assertLessEqual(dist_norte, 116.0)

        mpoly = {
            "type": "MultiPolygon",
            "coordinates": [
                [[[-40.0, -10.0], [-39.0, -10.0], [-39.0, -9.0], [-40.0, -9.0], [-40.0, -10.0]]],
                [[[-52.6, -29.9], [-52.2, -29.9], [-52.2, -29.5], [-52.6, -29.5], [-52.6, -29.9]]],
            ],
        }
        self.assertEqual(alertas.dist_poligono(-29.7, -52.4, mpoly), 0.0)

    def test_lista_parser(self):
        self.assertEqual(alertas._lista("['Risco A', 'Risco B', '']"), ["Risco A", "Risco B"])
        self.assertEqual(alertas._lista("Texto simples"), ["Texto simples"])
        self.assertEqual(alertas._lista(None), [])

    def test_noticias_tags_e_ruido(self):
        tgs = noticias.tags(noticias.norm("Temporal com granizo e alagamento"))
        self.assertIn("Temporal", tgs)
        self.assertIn("Granizo", tgs)
        self.assertIn("Alagamento", tgs)

        self.assertEqual(noticias.tags(noticias.norm("Tony Tornado faz show na cidade")), [])
        self.assertEqual(noticias.tags(noticias.norm("Chuva de gols no clássico gaúcho")), [])
        self.assertEqual(noticias.tags(noticias.norm("Clima de festa na região")), [])

    def test_localizador_comuns_e_hidronimos(self):
        cidades = [
            {"nome": "Santa Cruz do Sul", "dist": 0.0},
            {"nome": "Estrela", "dist": 45.0},
            {"nome": "Guaíba", "dist": 120.0},
            {"nome": "Lajeado", "dist": 40.0},
        ]
        todos = cidades + [{"nome": "Estrela"}]
        loc = noticias.Localizador(cidades, "RS", "Rio Grande do Sul", todos)

        self.assertEqual(loc.achar("Temporal atinge Estrela"), [])
        ach_est = [c["nome"] for c in loc.achar("Temporal atinge Estrela no RS")]
        self.assertIn("Estrela", ach_est)

        self.assertEqual(loc.achar("Nivel do Guaiba sobe 2 metros"), [])
        ach_gua = [c["nome"] for c in loc.achar("Alagamento em Guaiba assusta moradores")]
        self.assertIn("Guaíba", ach_gua)

        ach_scs = [c["nome"] for c in loc.achar("Chuva forte em Santa Cruz do Sul")]
        self.assertEqual(ach_scs, ["Santa Cruz do Sul"])

    def test_parse_rss(self):
        xml = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0">
          <channel>
            <item>
              <title>Temporal atinge o Vale do Rio Pardo - Portal Sul</title>
              <link>https://exemplo.com/noticia</link>
              <pubDate>Tue, 15 Dec 2026 12:00:00 GMT</pubDate>
              <description>&lt;p&gt;Chuva &amp;amp; vento forte.&lt;/p&gt;</description>
              <source url="https://exemplo.com">Portal Sul</source>
              <enclosure url="https://exemplo.com/foto.jpg" type="image/jpeg"/>
            </item>
          </channel>
        </rss>"""
        itens = noticias.parse_rss(xml, "RSS Teste")
        self.assertEqual(len(itens), 1)
        it = itens[0]
        self.assertEqual(it["titulo"], "Temporal atinge o Vale do Rio Pardo")
        self.assertEqual(it["fonte"], "Portal Sul")
        self.assertEqual(it["imagem"], "https://exemplo.com/foto.jpg")
        self.assertEqual(it["resumo"], "Chuva & vento forte.")
        self.assertTrue(it["data"].endswith("+00:00"))


class TestAlertasAsync(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        alertas.alertas.cache.clear()
        alertas._inmet_ativos.cache.clear()
        noticias.feed.cache.clear()
        noticias.google_news.cache.clear()

    def tearDown(self):
        alertas.alertas.cache.clear()
        alertas._inmet_ativos.cache.clear()
        noticias.feed.cache.clear()
        noticias.google_news.cache.clear()

    async def test_inmet_filtra_e_ordena(self):
        poly_local = json.dumps({
            "type": "Polygon",
            "coordinates": [[[-52.6, -29.9], [-52.2, -29.9], [-52.2, -29.5], [-52.6, -29.5], [-52.6, -29.9]]],
        })
        poly_raio = json.dumps({
            "type": "Polygon",
            "coordinates": [[[-51.5, -30.2], [-51.0, -30.2], [-51.0, -29.8], [-51.5, -29.8], [-51.5, -30.2]]],
        })
        poly_longe = json.dumps({
            "type": "Polygon",
            "coordinates": [[[-40.0, -10.0], [-39.5, -10.0], [-39.5, -9.5], [-40.0, -9.5], [-40.0, -10.0]]],
        })
        fake_ativos = {
            "hoje": [
                {
                    "id": "a_local", "descricao": "Tempestade", "severidade": "Perigo", "aviso_cor": "#ff9900",
                    "inicio": "2026-12-15 12:00", "fim": "2026-12-16 12:00", "encerrado": "False",
                    "geocodes": "4316808", "poligono": poly_local, "riscos": "['Queda de galhos']",
                    "instrucoes": "['Evite áreas abertas']", "estados": "RS",
                },
                {
                    "id": "a_encerrado", "descricao": "Vento", "severidade": "Perigo", "aviso_cor": "#ff9900",
                    "inicio": "2026-12-15 00:00", "fim": "2026-12-15 10:00", "encerrado": "True",
                    "geocodes": "4316808", "poligono": poly_local, "riscos": "[]", "instrucoes": "[]", "estados": "RS",
                },
                {
                    "id": "a_longe", "descricao": "Chuvas", "severidade": "Grande Perigo", "aviso_cor": "#ff0000",
                    "inicio": "2026-12-15 12:00", "fim": "2026-12-16 12:00", "encerrado": "False",
                    "geocodes": "2927408", "poligono": poly_longe, "riscos": "[]", "instrucoes": "[]", "estados": "BA",
                },
            ],
            "futuro": [
                {
                    "id": "a_futuro_raio", "descricao": "Acumulado de Chuva", "severidade": "Grande Perigo", "aviso_cor": "#ff0000",
                    "inicio": "2026-12-16 00:00", "fim": "2026-12-17 00:00", "encerrado": "False",
                    "geocodes": "4314902", "poligono": poly_raio, "riscos": "['Alagamentos']",
                    "instrucoes": "[]", "estados": "RS",
                },
            ],
        }
        cidades = [
            {"ibge": "4316808", "nome": "Santa Cruz do Sul", "dist": 0.0},
            {"ibge": "4314902", "nome": "Porto Alegre", "dist": 122.0},
        ]
        with patch.object(alertas, "_inmet_ativos", AsyncMock(return_value=fake_ativos)):
            res = await alertas.inmet(-29.7175, -52.4258, "4316808", cidades)

        self.assertEqual([x["id"] for x in res], ["a_local", "a_futuro_raio"])
        self.assertTrue(res[0]["atinge_cidade"])
        self.assertFalse(res[1]["atinge_cidade"])

    async def test_alertas_tolerancia_a_falha_e_utc(self):
        with patch.object(alertas, "inmet", AsyncMock(side_effect=RuntimeError("INMET offline"))), \
             patch.object(alertas, "defesa_civil", AsyncMock(return_value=([], [{"fonte": "Defesa Civil RS", "ok": True}]))):
            res = await alertas.alertas(-29.7175, -52.4258)

        self.assertEqual(res["inmet"], [])
        self.assertTrue(res["gerado"].endswith("+00:00"))
        inmet_st = next(f for f in res["fontes"] if "INMET" in f["fonte"])
        self.assertFalse(inmet_st["ok"])

    async def test_defesa_civil_apenas_fonte_oficial(self):
        fake_cidades = [{"nome": "Santa Cruz do Sul", "dist": 0.0, "pop": 133000}]
        fake_info = {"nome": "Santa Cruz do Sul", "uf": "RS", "estado": "Rio Grande do Sul"}
        loc = noticias.Localizador(fake_cidades, "RS", "Rio Grande do Sul", fake_cidades)
        rss_item = [{
            "titulo": "Alerta de temporal para Santa Cruz do Sul",
            "link": "https://www.defesacivil.rs.gov.br/aviso-1",
            "fonte": "Defesa Civil RS",
            "data": "2026-12-19T10:00:00+00:00",
            "resumo": "Chuva forte e ventos.",
            "imagem": None,
        }]
        with patch.object(alertas, "contexto", AsyncMock(return_value=(fake_info, fake_cidades, loc))), \
             patch.object(alertas, "feed", AsyncMock(return_value=rss_item)) as mock_feed, \
             patch.object(noticias, "google_news", AsyncMock(return_value=[])) as mock_gn:
            itens, status = await alertas.defesa_civil(-29.7175, -52.4258)

        mock_feed.assert_awaited_once()
        mock_gn.assert_not_awaited()
        self.assertEqual(len(itens), 1)
        self.assertTrue(itens[0]["oficial"])
        self.assertEqual(itens[0]["fonte"], "Defesa Civil RS")
        self.assertEqual(status, [{"fonte": "Defesa Civil RS", "ok": True}])

    async def test_regionais_inclui_imprensa_e_defesa_civil(self):
        fake_cidades = [{"nome": "Santa Cruz do Sul", "dist": 0.0, "pop": 133000}]
        fake_info = {"nome": "Santa Cruz do Sul", "uf": "RS", "estado": "Rio Grande do Sul"}
        loc = noticias.Localizador(fake_cidades, "RS", "Rio Grande do Sul", fake_cidades)
        with patch.object(noticias, "contexto", AsyncMock(return_value=(fake_info, fake_cidades, loc))), \
             patch.object(noticias, "feed", AsyncMock(return_value=[])), \
             patch.object(noticias, "google_news", AsyncMock(return_value=[])) as mock_gn:
            res = await noticias.regionais(-29.7175, -52.4258)

        queries = [call.args[0] for call in mock_gn.await_args_list]
        self.assertTrue(any('"previsão do tempo"' in q for q in queries), f"Busca previsão ausente em {queries}")
        self.assertTrue(any("site:climatempo.com.br" in q for q in queries), f"Busca Climatempo ausente em {queries}")
        self.assertTrue(any("meteorologia" in q for q in queries), f"Busca meteorologia ausente em {queries}")
        self.assertTrue(any('"Defesa Civil"' in q for q in queries), f"Busca Defesa Civil ausente em {queries}")
        self.assertTrue(any(f["fonte"] == "Google Notícias (Defesa Civil)" for f in res["fontes"]))
        self.assertIn("portais", res)
