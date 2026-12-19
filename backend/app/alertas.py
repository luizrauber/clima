"""Alertas oficiais: avisos meteorológicos do INMET (com polígono) e Defesa Civil.

- INMET /avisos/ativos traz cada aviso com polígono GeoJSON e a lista de
  municípios (geocódigos IBGE). Um aviso entra se o polígono passar a até
  150 km da cidade; marca-se se a própria cidade está dentro.
- Defesa Civil RS publica seus alertas oficiais por RSS. Cobertura na imprensa
  (Google Notícias) fica apenas na aba Notícias.
"""
import ast
import asyncio
import json
import math
from datetime import datetime, timedelta, UTC

from .common import UA_NAVEGADOR, cached, get_json, norm
from . import geo
from .noticias import contexto, feed, tags

FEEDS_DC = {
    "RS": ("Defesa Civil RS", "https://www.defesacivil.rs.gov.br/rss", "https://www.defesacivil.rs.gov.br/avisos-e-alertas"),
}
SITES_DC = {
    "RS": "https://www.defesacivil.rs.gov.br/avisos-e-alertas",
    "SC": "https://www.defesacivil.sc.gov.br/",
    "PR": "https://www.defesacivil.pr.gov.br/",
    "SP": "https://www.defesacivil.sp.gov.br/",
    "MG": "https://www.defesacivil.mg.gov.br/",
    "RJ": "https://www.defesacivil.rj.gov.br/",
}


def _km(lat0, lon0, lat, lon):
    """Projeção equiretangular local (km) — precisa o bastante para 150 km."""
    return ((lon - lon0) * 111.32 * math.cos(math.radians(lat0)), (lat - lat0) * 110.57)


def _dist_seg(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    t = 0 if dx == dy == 0 else max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)


def dist_poligono(lat, lon, geom) -> float:
    polys = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
    melhor = float("inf")
    for poly in polys:
        for anel in poly:
            pts = [_km(lat, lon, la, lo) for lo, la, *_ in anel]
            dentro = False
            for (ax, ay), (bx, by) in zip(pts, pts[1:] + pts[:1], strict=True):
                if (ay > 0) != (by > 0) and 0 < (bx - ax) * (0 - ay) / (by - ay) + ax:
                    dentro = not dentro
                melhor = min(melhor, _dist_seg(0, 0, ax, ay, bx, by))
            if dentro and anel is poly[0]:
                return 0.0
    return melhor


def _lista(s):
    try:
        v = ast.literal_eval(s)
        return [x.strip() for x in v if x and x.strip()] if isinstance(v, list) else [str(v)]
    except Exception:
        return [s] if s else []


@cached(600, maxsize=2)
async def _inmet_ativos():
    return await get_json("https://apiprevmet3.inmet.gov.br/avisos/ativos", headers={"User-Agent": UA_NAVEGADOR}, timeout=12.0)


async def inmet(lat, lon, ibge, cidades):
    d = await _inmet_ativos()
    raio = {c["ibge"]: c for c in cidades}
    out, vistos = [], set()
    for grupo in ("hoje", "futuro"):
        for a in d.get(grupo) or []:
            if a["id"] in vistos or a.get("encerrado") == "True":
                continue
            vistos.add(a["id"])
            try:
                geom = json.loads(a["poligono"])
            except Exception:
                continue
            geos = set((a.get("geocodes") or "").replace(" ", "").split(","))
            dist = 0.0 if ibge and ibge in geos else dist_poligono(lat, lon, geom)
            if dist > geo.RAIO_KM:
                continue
            afetadas = sorted((raio[g] for g in geos if g in raio), key=lambda c: c["dist"])
            out.append({
                "id": a["id"], "evento": a["descricao"], "severidade": a["severidade"], "cor": a["aviso_cor"],
                "inicio": a["inicio"], "fim": a["fim"], "periodo": grupo,
                "atinge_cidade": bool(ibge and ibge in geos) or dist == 0,
                "dist_km": round(dist), "riscos": _lista(a.get("riscos")), "instrucoes": _lista(a.get("instrucoes")),
                "cidades_raio": [c["nome"] for c in afetadas], "estados": a.get("estados"),
                "link": f"https://avisos.inmet.gov.br/{a['id']}", "poligono": geom,
            })
    ordem = {"Grande Perigo": 0, "Perigo": 1, "Perigo Potencial": 2}
    out.sort(key=lambda x: (not x["atinge_cidade"], ordem.get(x["severidade"], 3), x["inicio"]))
    return out


async def defesa_civil(lat, lon):
    info, _cidades, loc = await contexto(lat, lon)
    if info["uf"] not in FEEDS_DC:
        return [], []
    nome, url, _ = FEEDS_DC[info["uf"]]
    try:
        r = await feed(url, nome)
    except Exception as e:
        return [], [{"fonte": nome, "ok": False, "erro": type(e).__name__}]

    itens = []
    for i in r:
        cs = loc.achar(f'{i["titulo"]} {i["resumo"]}')
        itens.append({**i, "cidades": cs[:6], "no_raio": bool(cs), "oficial": True,
                      "tags": tags(norm(i["titulo"] + " " + i["resumo"]))})
    limite = (datetime.now(UTC) - timedelta(days=30)).isoformat()
    vistos, out = set(), []
    for i in sorted(itens, key=lambda x: x["data"] or "", reverse=True):
        k = norm(i["titulo"])[:80]
        if k in vistos or (i["data"] and i["data"] < limite):
            continue
        vistos.add(k)
        out.append(i)
    return out, [{"fonte": nome, "ok": True}]


@cached(600)
async def alertas(lat: float, lon: float):
    info = await geo.descrever(lat, lon)
    cidades = await geo.no_raio(lat, lon)
    inmet_res, dc_res = await asyncio.gather(
        inmet(lat, lon, info["ibge"], cidades),
        defesa_civil(lat, lon),
        return_exceptions=True,
    )
    status = []
    if isinstance(inmet_res, Exception):
        avisos = []
        status.append({"fonte": "INMET – avisos meteorológicos", "ok": False, "erro": type(inmet_res).__name__})
    else:
        avisos = inmet_res
        status.append({"fonte": "INMET – avisos meteorológicos", "ok": True, "itens": len(avisos)})
    if isinstance(dc_res, Exception):
        dc, st = [], [{"fonte": "Defesa Civil", "ok": False, "erro": type(dc_res).__name__}]
    else:
        dc, st = dc_res
    status += st
    return {
        "cidade": info, "raio_km": geo.RAIO_KM, "inmet": avisos, "defesa_civil": dc, "fontes": status,
        "site_defesa_civil": SITES_DC.get(info["uf"]),
        "gerado": datetime.now(UTC).isoformat(timespec="seconds"),
    }
