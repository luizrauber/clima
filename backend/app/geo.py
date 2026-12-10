"""Geografia: busca de cidades e municípios brasileiros num raio.

A base de municípios (código IBGE + coordenadas) vem do dataset público
kelvins/municipios-brasileiros; a população, da API de agregados do IBGE.
Ambas são baixadas uma vez para backend/data/ e reaproveitadas.
"""
import csv
import io
import json
from pathlib import Path

from .common import cached, get_json, get_text, haversine, norm

DATA = Path(__file__).resolve().parent.parent / "data"
URL_MUN = "https://raw.githubusercontent.com/kelvins/municipios-brasileiros/main/csv/municipios.csv"
URL_UF = "https://raw.githubusercontent.com/kelvins/municipios-brasileiros/main/csv/estados.csv"
URL_POP = "https://servicodados.ibge.gov.br/api/v3/agregados/6579/periodos/2024/variaveis/9324?localidades=N6%5Ball%5D"

RAIO_KM = 150

_municipios: list[dict] | None = None


async def _baixar(nome: str, url: str) -> str:
    p = DATA / nome
    if p.exists() and p.stat().st_size > 1000:
        return p.read_text(encoding="utf-8-sig")
    txt = await get_text(url, timeout=90)
    DATA.mkdir(parents=True, exist_ok=True)
    p.write_text(txt, encoding="utf-8")
    return txt.lstrip("﻿")


async def municipios() -> list[dict]:
    global _municipios
    if _municipios is not None:
        return _municipios
    ufs = {r["codigo_uf"]: r for r in csv.DictReader(io.StringIO(await _baixar("estados.csv", URL_UF)))}
    pop = {}
    try:
        dados = json.loads(await _baixar("populacao.json", URL_POP))
        for s in dados[0]["resultados"][0]["series"]:
            pop[s["localidade"]["id"]] = int(next(iter(s["serie"].values())) or 0)
    except Exception:
        pass  # população é só para priorizar cidades maiores nas buscas de notícias
    out = []
    for r in csv.DictReader(io.StringIO(await _baixar("municipios.csv", URL_MUN))):
        uf = ufs.get(r["codigo_uf"], {})
        out.append({
            "ibge": r["codigo_ibge"],
            "nome": r["nome"],
            "uf": uf.get("uf", ""),
            "estado": uf.get("nome", ""),
            "lat": float(r["latitude"]),
            "lon": float(r["longitude"]),
            "pop": pop.get(r["codigo_ibge"], 0),
        })
    _municipios = out
    return out


async def no_raio(lat: float, lon: float, km: float = RAIO_KM) -> list[dict]:
    """Municípios brasileiros a até `km` do ponto, do mais próximo ao mais distante."""
    res = []
    for m in await municipios():
        if abs(m["lat"] - lat) > km / 100 or abs(m["lon"] - lon) > km / 80:
            continue
        d = haversine(lat, lon, m["lat"], m["lon"])
        if d <= km:
            res.append({**m, "dist": round(d, 1)})
    res.sort(key=lambda m: m["dist"])
    return res


async def mais_proximo(lat: float, lon: float) -> dict | None:
    """Município brasileiro mais próximo (até 40 km), ou None fora do Brasil."""
    perto = await no_raio(lat, lon, 40)
    return perto[0] if perto else None


@cached(3600)
async def buscar(q: str) -> list[dict]:
    q = q.strip()
    if len(q) < 2:
        return []
    out, vistos = [], set()
    # 1) municípios brasileiros (base local, sem acento)
    nq = norm(q)
    locais = [m for m in await municipios() if norm(m["nome"]).startswith(nq)]
    locais.sort(key=lambda m: (norm(m["nome"]) != nq, -m["pop"]))
    for m in locais[:6]:
        out.append({"nome": m["nome"], "regiao": f'{m["estado"]}, Brasil', "lat": m["lat"], "lon": m["lon"]})
        vistos.add((norm(m["nome"]), round(m["lat"], 1), round(m["lon"], 1)))
    # 2) geocoding mundial do Open-Meteo
    try:
        d = await get_json("https://geocoding-api.open-meteo.com/v1/search",
                           params={"name": q, "count": 8, "language": "pt"})
        for r in d.get("results", []):
            k = (norm(r["name"]), round(r["latitude"], 1), round(r["longitude"], 1))
            if k in vistos:
                continue
            vistos.add(k)
            reg = ", ".join(x for x in [r.get("admin1"), r.get("country")] if x)
            out.append({"nome": r["name"], "regiao": reg, "lat": r["latitude"], "lon": r["longitude"]})
    except Exception:
        pass
    return out[:10]


async def descrever(lat: float, lon: float) -> dict:
    m = await mais_proximo(lat, lon)
    if m:
        return {"nome": m["nome"], "uf": m["uf"], "estado": m["estado"], "ibge": m["ibge"], "brasil": True}
    return {"nome": f"{lat:.3f}, {lon:.3f}", "uf": "", "estado": "", "ibge": None, "brasil": False}
