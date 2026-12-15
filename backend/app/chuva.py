"""Previsão de chuva e nuvens em mapa: grade de pontos ao redor da cidade, média de 3 modelos.

O mosaico de radar (RainViewer) só mostra o passado — o nowcast deles foi
descontinuado. Para o "futuro" do radar, consulta-se o Open-Meteo numa grade
retangular 19×13 (passo ~75 km, ~700 km para leste/oeste e ~450 km para norte/sul —
mais larga que alta, como o mapa numa tela de computador) e tira-se a média horária
de ECMWF, GFS e ICON. O frontend interpola a grade e pinta com a mesma escala
de cores do radar. A nebulosidade (cloud_cover) prevista faz o papel do
"satélite do futuro", desenhada como nuvens sob a chuva.
"""
import asyncio
import math
import time

from .common import cached, get_json

NX, NY = 19, 13           # pontos oeste→leste, sul→norte (247 pts = 2 lotes)
MEIO_X_KM, MEIO_Y_KM = 700, 450
HORAS = 48
MODELOS = ["ecmwf_ifs025", "gfs_seamless", "icon_seamless"]


@cached(7200, maxsize=24)  # os modelos rodam a cada 6 h; 2 h de cache poupa a cota gratuita do Open-Meteo
async def chuva_prevista(lat: float, lon: float):
    dlat = MEIO_Y_KM / 110.57
    dlon = MEIO_X_KM / (111.32 * math.cos(math.radians(lat)))
    lats = [lat - dlat + 2 * dlat * i / (NY - 1) for i in range(NY)]   # sul → norte
    lons = [lon - dlon + 2 * dlon * j / (NX - 1) for j in range(NX)]   # oeste → leste
    pts = [(la, lo) for la in lats for lo in lons]
    async def lote(parte):
        r = await get_json("https://api.open-meteo.com/v1/forecast", params={
            "latitude": ",".join(f"{la:.2f}" for la, _ in parte),
            "longitude": ",".join(f"{lo:.2f}" for _, lo in parte),
            "hourly": "precipitation,cloud_cover", "models": ",".join(MODELOS),
            "forecast_hours": HORAS + 1, "timeformat": "unixtime",
        }, timeout=60)
        return r if isinstance(r, list) else [r]

    # a lista de coordenadas vai na URL, que tem limite de tamanho: até 150 pontos por consulta
    partes = [pts[i:i + 150] for i in range(0, len(pts), 150)]
    d = [p for r in await asyncio.gather(*map(lote, partes)) for p in r]
    tempos = d[0]["hourly"]["time"]
    def media_grade(var, casas):
        # out[t][k] = média dos modelos no ponto k (linha a linha, do sul para o norte)
        out = []
        for t in range(len(tempos)):
            q = []
            for p in d:
                h = p["hourly"]
                vals = [h[f"{var}_{m}"][t] for m in MODELOS if h.get(f"{var}_{m}")]
                vals = [v for v in vals if v is not None]
                q.append(round(sum(vals) / len(vals), casas) if vals else 0)
            out.append(q)
        return out

    quadros, nuvens = media_grade("precipitation", 1), media_grade("cloud_cover", 0)
    agora = time.time()
    # cada valor horário é a chuva acumulada na hora que TERMINA em `tempo`
    idx = [i for i, t in enumerate(tempos) if t > agora][:HORAS]
    return {
        "nx": NX, "ny": NY,
        "limites": [[lats[0], lons[0]], [lats[-1], lons[-1]]],
        "tempos": [tempos[i] for i in idx],
        "quadros": [quadros[i] for i in idx],
        "nuvens": [[int(v) for v in nuvens[i]] for i in idx],
        "modelos": ["ECMWF", "GFS", "ICON"],
    }
