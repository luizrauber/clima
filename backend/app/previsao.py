"""Previsão do tempo: coleta várias referências e calcula a média (consenso).

Fontes:
- Open-Meteo, que expõe separadamente os modelos numéricos dos principais
  centros meteorológicos do mundo (ECMWF, NOAA/GFS, DWD/ICON, Canadá, Japão,
  França, Reino Unido, China, Austrália) — cada modelo conta como uma referência;
- MET Norway (yr.no), serviço meteorológico norueguês;
- wttr.in (dados World Weather Online);
- 7Timer! (modelo GFS processado pelo Observatório Astronômico da China);
- INMET, Instituto Nacional de Meteorologia (só para municípios brasileiros).

Toda fonte é normalizada para registros diários com tmax, tmin, chuva (mm),
probabilidade de chuva (%), vento máximo (km/h) e código de tempo WMO.
"""
import asyncio
import re
from collections import Counter
from datetime import datetime, timedelta, timezone, UTC

from .common import UA_NAVEGADOR, cached, desvio, get_json, media, norm

DIAS = 16

MODELOS = {
    "ecmwf_ifs025":         ("ECMWF IFS", "Centro Europeu (UE)"),
    "gfs_seamless":         ("GFS", "NOAA (EUA)"),
    "icon_seamless":        ("ICON", "DWD (Alemanha)"),
    "gem_seamless":         ("GEM", "Environment Canada"),
    "jma_seamless":         ("JMA", "Agência Meteorológica do Japão"),
    "meteofrance_seamless": ("ARPEGE", "Météo-France"),
    "ukmo_seamless":        ("UKMO", "Met Office (Reino Unido)"),
    "cma_grapes_global":    ("GRAPES", "CMA (China)"),
    "bom_access_global":    ("ACCESS-G", "BoM (Austrália)"),
}

# ---------- códigos de tempo ----------

DESCR = {
    0: "Céu limpo", 1: "Poucas nuvens", 2: "Parcialmente nublado", 3: "Nublado",
    45: "Nevoeiro", 48: "Nevoeiro com geada", 51: "Garoa fraca", 53: "Garoa", 55: "Garoa forte",
    56: "Garoa congelante", 57: "Garoa congelante", 61: "Chuva fraca", 63: "Chuva", 65: "Chuva forte",
    66: "Chuva congelante", 67: "Chuva congelante", 71: "Neve fraca", 73: "Neve", 75: "Neve forte",
    77: "Grãos de neve", 80: "Pancadas de chuva", 81: "Pancadas de chuva", 82: "Pancadas fortes",
    85: "Pancadas de neve", 86: "Pancadas de neve", 95: "Tempestade", 96: "Tempestade com granizo",
    99: "Tempestade com granizo",
}


def severidade(c):
    if c is None:
        return None
    if c <= 3:
        return c
    if c in (45, 48):
        return 3
    if 51 <= c <= 57:
        return 4
    if 61 <= c <= 67 or 80 <= c <= 82:
        return 5 if c not in (65, 82) else 6
    if 71 <= c <= 77 or c in (85, 86):
        return 6
    return 7  # 95-99


def consenso_codigo(codigos):
    """Código de tempo 'médio': severidade mediana e, dentro dela, o código mais citado."""
    cs = [c for c in codigos if c is not None]
    if not cs:
        return None
    sev = sorted(severidade(c) for c in cs)
    alvo = sev[len(sev) // 2]  # com número par de fontes, a mediana superior (lado da cautela)
    candidatos = [c for c in cs if severidade(c) == alvo] or cs
    return Counter(candidatos).most_common(1)[0][0]


def chuvoso(c):
    return c is not None and severidade(c) >= 4


_MET = {"clearsky": 0, "fair": 1, "partlycloudy": 2, "cloudy": 3, "fog": 45,
        "lightrainshowers": 80, "rainshowers": 81, "heavyrainshowers": 82,
        "lightrain": 61, "rain": 63, "heavyrain": 65, "lightsleet": 66, "sleet": 66, "heavysleet": 67,
        "lightsleetshowers": 66, "sleetshowers": 66, "heavysleetshowers": 67,
        "lightsnow": 71, "snow": 73, "heavysnow": 75, "lightsnowshowers": 85, "snowshowers": 85,
        "heavysnowshowers": 86}


def met_codigo(sym):
    if not sym:
        return None
    base = sym.split("_")[0]
    if "thunder" in base:
        return 95
    return _MET.get(base)


_WWO = {113: 0, 116: 2, 119: 3, 122: 3, 143: 45, 248: 45, 260: 48, 176: 80, 263: 51, 266: 53,
        281: 56, 284: 57, 293: 61, 296: 61, 299: 63, 302: 63, 305: 65, 308: 65, 311: 66, 314: 67,
        317: 66, 320: 66, 323: 71, 326: 71, 329: 73, 332: 73, 335: 75, 338: 75, 350: 77, 353: 80,
        356: 81, 359: 82, 362: 66, 365: 67, 368: 85, 371: 86, 374: 77, 377: 77, 179: 71, 182: 66,
        185: 56, 227: 73, 230: 75, 200: 95, 386: 95, 389: 95, 392: 95, 395: 95}

_7T = {"clear": 0, "pcloudy": 2, "mcloudy": 3, "cloudy": 3, "humid": 3, "lightrain": 61,
       "oshower": 80, "ishower": 80, "lightsnow": 71, "rain": 63, "snow": 73, "rainsnow": 66,
       "ts": 95, "tsrain": 95}
_7T_VENTO = {1: 0, 2: 7, 3: 21, 4: 34, 5: 50, 6: 75, 7: 103, 8: 120}


def texto_codigo(t):
    t = norm(t)
    if not t:
        return None
    if re.search(r"tempestade|trovoada|temporal", t):
        return 95
    if "pancada" in t or "isolada" in t:
        return 80
    if "chuva forte" in t:
        return 65
    if "chuva" in t:
        return 61
    if "garoa" in t or "chuvisco" in t:
        return 51
    if "nevoeiro" in t or "neblina" in t:
        return 45
    if "encoberto" in t or "muitas nuvens" in t or t.startswith("nublado"):
        return 3
    if "parcial" in t or "algumas nuvens" in t or "variacao de nebulosidade" in t:
        return 2
    if "poucas nuvens" in t:
        return 1
    if "claro" in t or "limpo" in t or "sol" in t:
        return 0
    return None


def r1(x):
    return None if x is None else round(x, 1)


def dia(tmax=None, tmin=None, chuva=None, prob=None, vento=None, codigo=None, texto=None):
    return {"tmax": r1(tmax), "tmin": r1(tmin), "chuva": r1(chuva), "prob": None if prob is None else round(prob),
            "vento": r1(vento), "codigo": codigo, "texto": texto}


# ---------- fontes ----------

async def f_openmeteo(lat, lon):
    params = {
        "latitude": lat, "longitude": lon, "timezone": "auto", "forecast_days": DIAS,
        "models": ",".join(MODELOS),
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,"
                 "precipitation_probability_max,wind_speed_10m_max,wind_gusts_10m_max",
        "hourly": "temperature_2m,precipitation,precipitation_probability",
        "forecast_hours": 48,
    }
    d = await get_json("https://api.open-meteo.com/v1/forecast", params=params, timeout=15.0)
    dl, hr = d["daily"], d["hourly"]
    fontes, horas = [], {}
    for mid, (nome, org) in MODELOS.items():
        def g(v, i, model_id=mid):
            return (dl.get(f"{v}_{model_id}") or [None] * len(dl["time"]))[i]
        dias = {}
        for i, t in enumerate(dl["time"]):
            tx, tn = g("temperature_2m_max", i), g("temperature_2m_min", i)
            if tx is None and tn is None:
                continue
            dias[t] = dia(tx, tn, g("precipitation_sum", i), g("precipitation_probability_max", i),
                          g("wind_speed_10m_max", i), g("weather_code", i))
        fontes.append({"id": mid, "nome": nome, "org": org, "tipo": "Modelo numérico (via Open-Meteo)",
                       "url": "https://open-meteo.com/en/docs", "dias": dias})
        horas[mid] = {t: {"temp": (hr.get(f"temperature_2m_{mid}") or [None] * 99)[i],
                          "chuva": (hr.get(f"precipitation_{mid}") or [None] * 99)[i],
                          "prob": (hr.get(f"precipitation_probability_{mid}") or [None] * 99)[i]}
                      for i, t in enumerate(hr["time"])}
    return fontes, horas, d.get("utc_offset_seconds", 0), d.get("timezone")


async def f_openmeteo_atual(lat, lon):
    d = await get_json("https://api.open-meteo.com/v1/forecast", params={
        "latitude": lat, "longitude": lon, "timezone": "auto",
        "current": "temperature_2m,relative_humidity_2m,apparent_temperature,precipitation,weather_code,"
                   "cloud_cover,pressure_msl,wind_speed_10m,wind_direction_10m,wind_gusts_10m,is_day",
        "daily": "sunrise,sunset,uv_index_max", "forecast_days": 1}, timeout=10.0)
    c = d["current"]
    return {"temp": c["temperature_2m"], "sensacao": c["apparent_temperature"], "umidade": c["relative_humidity_2m"],
            "vento": c["wind_speed_10m"], "rajada": c["wind_gusts_10m"], "dir_vento": c["wind_direction_10m"],
            "pressao": c["pressure_msl"], "nuvens": c["cloud_cover"], "chuva": c["precipitation"],
            "codigo": c["weather_code"], "dia": bool(c["is_day"]), "hora": c["time"],
            "nascer": d["daily"]["sunrise"][0][-5:], "ocaso": d["daily"]["sunset"][0][-5:],
            "uv": d["daily"]["uv_index_max"][0]}


async def _fetch_metno(lat, lon):
    return await get_json("https://api.met.no/weatherapi/locationforecast/2.0/complete",
                          params={"lat": round(lat, 4), "lon": round(lon, 4)}, timeout=10.0)


def _parse_metno(d, offset):
    ts = d["properties"]["timeseries"]
    tz = timezone(timedelta(seconds=offset))
    acc, horas = {}, {}
    for i, e in enumerate(ts):
        t = datetime.fromisoformat(e["time"].replace("Z", "+00:00")).astimezone(tz)
        k = t.strftime("%Y-%m-%d")
        det = e["data"]["instant"]["details"]
        a = acc.setdefault(k, {"temps": [], "chuva": 0.0, "prob": [], "vento": [], "cods": [], "cod12": None})
        a["temps"].append(det.get("air_temperature"))
        a["vento"].append((det.get("wind_speed") or 0) * 3.6)
        n1, n6 = e["data"].get("next_1_hours"), e["data"].get("next_6_hours")
        # passos horários usam next_1_hours; depois que a série vira 6-horária, next_6_hours
        nxt = ts[i + 1]["time"] if i + 1 < len(ts) else None
        passo_h = nxt and (datetime.fromisoformat(nxt.replace("Z", "+00:00")) - datetime.fromisoformat(e["time"].replace("Z", "+00:00"))).total_seconds() / 3600
        bloco = n1 if (n1 and passo_h and passo_h <= 1) else n6
        if bloco:
            a["chuva"] += bloco["details"].get("precipitation_amount") or 0
            if bloco["details"].get("probability_of_precipitation") is not None:
                a["prob"].append(bloco["details"]["probability_of_precipitation"])
        if n6:
            c = met_codigo(n6["summary"]["symbol_code"])
            if 6 <= t.hour <= 18:
                a["cods"].append(c)
            if 9 <= t.hour <= 12 and a["cod12"] is None:
                a["cod12"] = c
        if n1 and len(horas) < 48:
            horas[t.strftime("%Y-%m-%dT%H:00")] = {"temp": det.get("air_temperature"),
                                                   "chuva": n1["details"].get("precipitation_amount"),
                                                   "prob": n1["details"].get("probability_of_precipitation")}
    dias = {}
    for k, a in acc.items():
        if len(a["temps"]) < 3:
            continue
        cods = [c for c in a["cods"] if c is not None]
        cod = a["cod12"] if a["cod12"] is not None else (max(cods, key=severidade) if cods else None)
        if a["chuva"] >= 5 and cods:
            cod = max(cods, key=severidade)
        dias[k] = dia(max(a["temps"]), min(a["temps"]), a["chuva"], max(a["prob"]) if a["prob"] else None,
                      max(a["vento"]), cod)
    det0 = ts[0]["data"]["instant"]["details"]
    s1 = (ts[0]["data"].get("next_1_hours") or {}).get("summary", {}).get("symbol_code")
    atual = {"temp": det0.get("air_temperature"), "umidade": det0.get("relative_humidity"),
             "vento": (det0.get("wind_speed") or 0) * 3.6, "pressao": det0.get("air_pressure_at_sea_level"),
             "nuvens": det0.get("cloud_area_fraction"), "dir_vento": det0.get("wind_from_direction"),
             "codigo": met_codigo(s1)}
    return {"id": "metno", "nome": "MET Norway", "org": "Instituto Meteorológico da Noruega (yr.no)",
            "tipo": "Serviço meteorológico nacional", "url": "https://www.yr.no", "dias": dias}, atual, horas


async def f_wttr(lat, lon):
    d = await get_json(f"https://wttr.in/{lat:.4f},{lon:.4f}", params={"format": "j1", "lang": "pt"},
                       headers={"User-Agent": "curl/8"}, timeout=8.0)
    dias = {}
    for w in d["weather"]:
        h = w.get("hourly", [])
        meio = next((x for x in h if x.get("time") == "1200"), h[len(h) // 2] if h else None)
        dias[w["date"]] = dia(float(w["maxtempC"]), float(w["mintempC"]),
                              sum(float(x.get("precipMM", 0)) for x in h) if h else None,
                              max(int(x.get("chanceofrain", 0)) for x in h) if h else None,
                              max(float(x.get("windspeedKmph", 0)) for x in h) if h else None,
                              _WWO.get(int(meio["weatherCode"])) if meio else None)
    c = d["current_condition"][0]
    atual = {"temp": float(c["temp_C"]), "sensacao": float(c["FeelsLikeC"]), "umidade": float(c["humidity"]),
             "vento": float(c["windspeedKmph"]), "pressao": float(c["pressure"]), "nuvens": float(c["cloudcover"]),
             "dir_vento": float(c["winddirDegree"]), "codigo": _WWO.get(int(c["weatherCode"]))}
    return {"id": "wttr", "nome": "wttr.in", "org": "World Weather Online", "tipo": "Serviço comercial",
            "url": "https://wttr.in", "dias": dias}, atual


async def f_7timer(lat, lon):
    d = await get_json("https://www.7timer.info/bin/civillight.php",
                       params={"lon": round(lon, 3), "lat": round(lat, 3), "output": "json"}, timeout=8.0)
    dias = {}
    for e in d["dataseries"]:
        s = str(e["date"])
        k = f"{s[:4]}-{s[4:6]}-{s[6:]}"
        dias[k] = dia(e["temp2m"]["max"], e["temp2m"]["min"], None, None,
                      _7T_VENTO.get(e.get("wind10m_max")), _7T.get(e.get("weather")))
    return {"id": "7timer", "nome": "7Timer!", "org": "GFS processado pelo NAOC (China)",
            "tipo": "Serviço acadêmico", "url": "https://www.7timer.info", "dias": dias}


async def f_inmet(ibge):
    d = await get_json(f"https://apiprevmet3.inmet.gov.br/previsao/{ibge}", headers={"User-Agent": UA_NAVEGADOR}, timeout=10.0)
    dados = d.get(str(ibge)) or {}
    dias = {}
    for data_br, v in dados.items():
        k = datetime.strptime(data_br, "%d/%m/%Y").strftime("%Y-%m-%d")
        periodos = [v[p] for p in ("manha", "tarde", "noite") if isinstance(v.get(p), dict)] or [v]
        tx = [p.get("temp_max") for p in periodos if isinstance(p.get("temp_max"), (int, float))]
        tn = [p.get("temp_min") for p in periodos if isinstance(p.get("temp_min"), (int, float))]
        cods = [texto_codigo(p.get("resumo")) for p in periodos]
        cods = [c for c in cods if c is not None]
        resumo = (v.get("tarde") or v).get("resumo") if isinstance(v.get("tarde") or v, dict) else None
        dias[k] = dia(max(tx) if tx else None, min(tn) if tn else None, None, None, None,
                      max(cods, key=severidade) if cods else None, resumo)
    return {"id": "inmet", "nome": "INMET", "org": "Instituto Nacional de Meteorologia (Brasil)",
            "tipo": "Serviço meteorológico nacional", "url": "https://portal.inmet.gov.br/", "dias": dias}


# ---------- agregação ----------

def _estat(vals):
    v = [x for x in vals if x is not None]
    if not v:
        return None
    return {"media": r1(media(v)), "min": r1(min(v)), "max": r1(max(v)), "desvio": r1(desvio(v)), "n": len(v)}


def agregar_dias(fontes, offset: int = -10800):
    datas = sorted({d for f in fontes for d in f["dias"]})
    hoje = datetime.now(timezone(timedelta(seconds=offset))).strftime("%Y-%m-%d")
    out = []
    for k in datas:
        if k < hoje:
            continue
        regs = {f["id"]: f["dias"][k] for f in fontes if k in f["dias"]}
        if not regs:
            continue
        R = list(regs.values())
        tx, tn = _estat([r["tmax"] for r in R]), _estat([r["tmin"] for r in R])
        chuva = _estat([r["chuva"] for r in R])
        probs = [r["prob"] for r in R if r["prob"] is not None]
        # concordância: fração das fontes que indicam chuva (>= 1 mm ou código chuvoso)
        votos = [(r["chuva"] is not None and r["chuva"] >= 1) or chuvoso(r["codigo"]) for r in R
                 if r["chuva"] is not None or r["codigo"] is not None]
        concord = round(100 * sum(votos) / len(votos)) if votos else None
        prob = round((media(probs) + concord) / 2) if probs and concord is not None else (
            round(media(probs)) if probs else concord)
        cod = consenso_codigo([r["codigo"] for r in R])
        tempest = sum(1 for r in R if r["codigo"] is not None and r["codigo"] >= 95)
        sd = tx["desvio"] if tx and tx["desvio"] is not None else 0
        confianca = "alta" if sd < 1.5 and len(R) >= 4 else ("média" if sd < 3 else "baixa")
        out.append({
            "data": k, "n_fontes": len(R), "tmax": tx, "tmin": tn, "chuva": chuva,
            "prob_chuva": prob, "concordancia_chuva": concord,
            "vento": _estat([r["vento"] for r in R]),
            "codigo": cod, "descricao": DESCR.get(cod, "—"),
            "fontes_tempestade": tempest, "confianca": confianca, "fontes": regs,
        })
    return out[:DIAS]


def agregar_horas(series: dict):
    horas = sorted({h for s in series.values() for h in s})[:48]
    out = []
    for h in horas:
        temps = [s[h]["temp"] for s in series.values() if h in s and s[h]["temp"] is not None]
        if not temps:
            continue
        out.append({"hora": h, "temp": r1(media(temps)), "temp_min": r1(min(temps)), "temp_max": r1(max(temps)),
                    "chuva": r1(media([s[h]["chuva"] for s in series.values() if h in s])),
                    "prob": (lambda p: None if p is None else round(p))(media([s[h]["prob"] for s in series.values() if h in s])),
                    "n": len(temps)})
    return out


@cached(900)
async def previsao(lat: float, lon: float, ibge: str | None):
    erros = {}

    async def seguro(nome, coro):
        try:
            return await coro
        except Exception as e:  # uma fonte fora do ar não derruba as demais
            erros[nome] = f"{type(e).__name__}: {e}"[:200]
            return None

    om, om_atual, met_raw, w, t7, inm = await asyncio.gather(
        seguro("open-meteo", f_openmeteo(lat, lon)),
        seguro("open-meteo-atual", f_openmeteo_atual(lat, lon)),
        seguro("metno", _fetch_metno(lat, lon)),
        seguro("wttr", f_wttr(lat, lon)),
        seguro("7timer", f_7timer(lat, lon)),
        seguro("inmet", f_inmet(ibge)) if ibge else asyncio.sleep(0, None),
    )
    offset = om[2] if om else -10800
    met = None
    if met_raw:
        try:
            met = _parse_metno(met_raw, offset)
        except Exception as e:
            erros["metno"] = f"{type(e).__name__}: {e}"[:200]

    fontes, series, atuais = [], {}, {}
    if om:
        fontes += [f for f in om[0] if f["dias"]]
        series.update({k: v for k, v in om[1].items() if any(x["temp"] is not None for x in v.values())})
    if om_atual:
        atuais["open-meteo"] = om_atual
    if met:
        fontes.append(met[0])
        atuais["metno"] = met[1]
        series["metno"] = met[2]
    if w:
        fontes.append(w[0])
        atuais["wttr"] = w[1]
    if t7:
        fontes.append(t7)
    if inm and inm["dias"]:
        fontes.append(inm)

    A = list(atuais.values())
    atual = {k: r1(media([a.get(k) for a in A])) for k in ("temp", "sensacao", "umidade", "vento", "pressao", "nuvens")}
    atual["codigo"] = consenso_codigo([a.get("codigo") for a in A])
    atual["descricao"] = DESCR.get(atual["codigo"], "—")
    if om_atual:
        atual.update({k: om_atual[k] for k in ("rajada", "dir_vento", "dia", "hora", "nascer", "ocaso", "uv", "chuva")})
    atual["fontes"] = atuais

    for f in fontes:
        f["alcance"] = len(f["dias"])
    return {
        "atual": atual,
        "dias": agregar_dias(fontes, offset),
        "horas": agregar_horas(series),
        "fontes": [{k: v for k, v in f.items() if k != "dias"} for f in fontes],
        "erros": erros,
        "timezone": om[3] if om else None,
        "gerado": datetime.now(UTC).isoformat(timespec="seconds"),
    }
