"""Clima SCS — API FastAPI + frontend estático."""
import re
from pathlib import Path

from fastapi import FastAPI, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import alertas, chuva, geo, noticias, previsao
from .common import cached, get_json, get_text

FRONT = Path(__file__).resolve().parent.parent.parent / "frontend"

app = FastAPI(title="Clima SCS")


@app.on_event("startup")
async def aquecer():
    import asyncio
    asyncio.get_event_loop().create_task(satelite())


@app.middleware("http")
async def sem_cache_estatico(request, call_next):
    resp = await call_next(request)
    if not request.url.path.startswith("/api/"):
        resp.headers["Cache-Control"] = "no-cache"  # sempre revalida o frontend após mudanças
    return resp

Lat = Query(..., ge=-90, le=90)
Lon = Query(..., ge=-180, le=180)


def _r(x):
    return round(x, 3)  # ~100 m: agrupa pedidos vizinhos no mesmo cache


@app.get("/api/buscar")
async def buscar(q: str):
    return await geo.buscar(q)


@app.get("/api/local")
async def local(lat: float = Lat, lon: float = Lon):
    info = await geo.descrever(_r(lat), _r(lon))
    cidades = await geo.no_raio(_r(lat), _r(lon))
    return {**info, "raio_km": geo.RAIO_KM, "n_cidades": len(cidades),
            "cidades": [{"nome": c["nome"], "dist": c["dist"], "pop": c["pop"]} for c in cidades]}


@app.get("/api/previsao")
async def api_previsao(lat: float = Lat, lon: float = Lon):
    info = await geo.descrever(_r(lat), _r(lon))
    return await previsao.previsao(_r(lat), _r(lon), info["ibge"])


@app.get("/api/alertas")
async def api_alertas(lat: float = Lat, lon: float = Lon):
    return await alertas.alertas(_r(lat), _r(lon))


@app.get("/api/noticias")
async def api_noticias(lat: float = Lat, lon: float = Lon):
    return await noticias.regionais(_r(lat), _r(lon))


@app.get("/api/imprensa")
async def api_imprensa(lat: float = Lat, lon: float = Lon):
    return await noticias.imprensa(_r(lat), _r(lon))


GIBS_CAMADAS = ["GOES-East_ABI_GeoColor", "GOES-East_ABI_Band13_Clean_Infrared", "GOES-East_ABI_Air_Mass"]


@app.get("/api/satelite")
@cached(600)
async def satelite():
    """Último horário disponível de cada camada GOES-East no NASA GIBS."""
    xml = await get_text("https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/wmts.cgi",
                         params={"SERVICE": "WMTS", "REQUEST": "GetCapabilities"}, timeout=60)
    out = {}
    for c in GIBS_CAMADAS:
        i = xml.find(f"<ows:Identifier>{c}<")
        bloco = xml[i:xml.find("</Layer>", i)]
        padrao = re.search(r"<Default>([^<]+)", bloco)
        nivel = re.search(r"GoogleMapsCompatible_Level(\d+)", bloco)
        out[c] = {"ultimo": padrao.group(1) if padrao else None, "nivel": int(nivel.group(1)) if nivel else 6}
    return out


@app.get("/api/chuva-prevista")
async def api_chuva_prevista(lat: float = Lat, lon: float = Lon):
    # arredonda mais (~10 km): a grade tem passo de 50 km, cidades vizinhas compartilham o cache
    return await chuva.chuva_prevista(round(lat, 1), round(lon, 1))


@app.get("/api/saude")
async def saude():
    return {"ok": True}


@app.get("/api/radar")
@cached(300)
async def radar():
    return await get_json("https://api.rainviewer.com/public/weather-maps.json")


@app.get("/")
async def index():
    return FileResponse(FRONT / "index.html")


app.mount("/", StaticFiles(directory=FRONT), name="front")
