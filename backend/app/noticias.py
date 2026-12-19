"""Notícias: matérias sobre clima e desastres num raio de 150 km e imprensa meteorológica.

Junta o Google Notícias (buscas por palavras-chave + nomes das cidades do raio)
com feeds RSS de veículos regionais e de meteorologia. Cada matéria só entra na
aba regional se citar uma cidade do raio E um termo de clima/desastre.
"""
import asyncio
import re
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timedelta, UTC
from email.utils import parsedate_to_datetime
from html import unescape
from urllib.parse import quote_plus

from .common import UA_NAVEGADOR, cached, get_text, norm, sem_acento
from . import geo

# veículos com RSS testado; "uf" restringe o feed a um estado, None = nacional
FEEDS = [
    {"id": "metsul", "nome": "MetSul Meteorologia", "url": "https://metsul.com/feed/", "uf": None, "meteo": True},
    {"id": "gaz", "nome": "Gazeta do Sul", "url": "https://www.gaz.com.br/feed/", "uf": "RS"},
    {"id": "g1rs", "nome": "g1 RS", "url": "https://g1.globo.com/rss/g1/rs/", "uf": "RS"},
    {"id": "osul", "nome": "O Sul", "url": "https://www.osul.com.br/feed/", "uf": "RS"},
    {"id": "g1nat", "nome": "g1 Meio Ambiente", "url": "https://g1.globo.com/rss/g1/natureza/", "uf": None},
    {"id": "abr", "nome": "Agência Brasil", "url": "https://agenciabrasil.ebc.com.br/rss/geral/feed.xml", "uf": None},
    {"id": "cnn", "nome": "CNN Brasil", "url": "https://www.cnnbrasil.com.br/feed/", "uf": None},
    {"id": "metropoles", "nome": "Metrópoles", "url": "https://www.metropoles.com/feed", "uf": None},
]

# termos de clima/desastre, já sem acento e em minúsculas
TAGS = [
    ("Enchente", r"enchente|inundac|cheia d|cheia no|transbord|nivel d[oa] rio|cota de inunda"),
    ("Alagamento", r"alagament|alagad"),
    ("Temporal", r"temporal|tempestade|vendaval|ventania|rajada|tornado|ciclone|microexplos|destelhad"),
    ("Granizo", r"granizo|chuva de pedra"),
    ("Deslizamento", r"deslizament|desliza|desmoronament|queda de barreira|movimento de massa"),
    ("Estiagem", r"estiagem|\bseca\b|falta de chuva|racionamento de agua"),
    ("Frio", r"geada|frente fria|onda de frio|massa de ar (polar|frio)|\bneve\b|frio intenso"),
    ("Calor", r"onda de calor|calor extremo|temperatura recorde|calorao"),
    ("Incêndio", r"queimada|incendio florestal|incendio em vegetac|focos de calor|fumaca"),
    ("Raios", r"descarga eletrica|\braios?\b atinge|atingid[oa] por raio"),
    ("Defesa Civil", r"defesa civil|desabrigad|desalojad|situacao de emergencia|calamidade"),
    ("Chuva", r"\bchuvas?\b|chuvoso|precipitac|acumulado de chuva|milimetros"),
    ("Previsão", r"previsao do tempo|meteorolog|frente fria|el nino|la nina|clima\b|climatic"),
]
_TAGS_RE = [(n, re.compile(p)) for n, p in TAGS]
_RUIDO = re.compile(r"tony tornado|chuva de (gols|criticas|elogios|pontos|cesta)|frio na barriga|clima (de|entre) (festa|tensao|guerra|eleitoral)")

PALAVRAS_GN = '(chuva OR temporal OR enchente OR alagamento OR granizo OR vendaval OR inundação OR deslizamento OR estiagem OR "Defesa Civil")'

# nomes de município que também são palavras comuns: só contam com o estado citado junto
COMUNS = {"Estrela", "Progresso", "Triunfo", "Encantado", "Esperança", "Glória", "Vitória", "Colorado",
          "Imigrante", "Harmonia", "Liberdade", "Alegria", "Paraíso", "Feliz", "Esteio", "Garibaldi",
          "Dois Irmãos", "Coqueiros", "Bom Jesus", "Montenegro", "Taquari", "Vale Verde", "Sertão",
          "Salvador do Sul", "Arroio do Meio"}

# municípios homônimos de rios/lagos ("Guaíba sobe" é o lago, "em Guaíba" é a cidade):
# só contam precedidos de uma palavra que indique o município
HIDRO = {"Guaiba", "Taquari", "Cai", "Jacui", "Uruguai", "Ibicui", "Camaqua", "Gravatai"}
_ANTES_CIDADE = {"em", "de", "para", "prefeitura", "cidade", "municipio", "moradores", "bairro"}


def tags(texto_norm):
    if _RUIDO.search(texto_norm):
        return []
    return [n for n, rx in _TAGS_RE if rx.search(texto_norm)]


def _limpo(html):
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", html or ""))).strip()


def _data(s):
    if not s:
        return None
    try:
        d = parsedate_to_datetime(s)
    except Exception:
        try:
            d = datetime.fromisoformat(s.strip().replace("Z", "+00:00"))
        except Exception:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=UTC)
    return d


def parse_rss(xml: str, fonte: str):
    xml = xml.lstrip("﻿").strip()
    root = ET.fromstring(xml)
    out = []
    for it in root.iter("item"):
        def g(tag, item=it):
            return (item.findtext(tag) or "").strip()
        dc = it.findtext("{http://purl.org/dc/elements/1.1/}date")
        src = it.find("source")
        titulo = _limpo(g("title"))
        veic = src.text.strip() if src is not None and src.text else fonte
        if src is not None and titulo.endswith(" - " + veic):
            titulo = titulo[: -len(veic) - 3]
        img = None
        enc = it.find("enclosure")
        if enc is not None and (enc.get("type") or "").startswith("image"):
            img = enc.get("url")
        mc = it.find("{http://search.yahoo.com/mrss/}content")
        if img is None and mc is not None:
            img = mc.get("url")
        d = _data(g("pubDate") or dc)
        out.append({"titulo": titulo, "link": g("link"), "fonte": veic, "data": d.isoformat() if d else None,
                    "resumo": _limpo(g("description"))[:400] if fonte != "Google Notícias" else "",
                    "imagem": img})
    return out


@cached(1800)
async def feed(url: str, nome: str):
    xml = await get_text(url, headers={"User-Agent": UA_NAVEGADOR})
    return parse_rss(xml, nome)


@cached(1800)
async def google_news(q: str, dias: int = 30):
    url = (f"https://news.google.com/rss/search?q={quote_plus(q + f' when:{dias}d')}"
           "&hl=pt-BR&gl=BR&ceid=BR:pt-419")
    xml = await get_text(url, headers={"User-Agent": UA_NAVEGADOR})
    return parse_rss(xml, "Google Notícias")


class Localizador:
    """Acha, num texto, menções a municípios do raio (com distância)."""

    def __init__(self, cidades, uf, estado, todos):
        homon = Counter(m["nome"] for m in todos)
        self.cid = {sem_acento(c["nome"]): c for c in cidades}
        nomes = sorted(self.cid, key=len, reverse=True)
        self.rx = re.compile(r"\b(" + "|".join(re.escape(n) for n in nomes) + r")\b") if nomes else None
        self.exige_uf = {sem_acento(c["nome"]) for c in cidades if homon[c["nome"]] > 1 or c["nome"] in COMUNS}
        ctx = [re.escape(uf), re.escape(sem_acento(estado))] if uf else []
        if uf == "RS":
            ctx += ["gauch", "Vale do Rio Pardo", "Vale do Taquari", "Serra Gaucha", "Regiao Central", "Grande Porto Alegre"]
        self.ctx = re.compile(r"\b(" + "|".join(ctx) + r")", re.I) if ctx else None

    def achar(self, texto):
        if not self.rx:
            return []
        t = sem_acento(texto)
        tem_ctx = bool(self.ctx and self.ctx.search(t))
        achados = {}
        for m in self.rx.finditer(t):
            n = m.group(1)
            if n in self.exige_uf and not tem_ctx:
                continue
            if n in HIDRO:
                antes = t[:m.start()].split()[-1:]
                if not antes or antes[0].lower().strip(",;:") not in _ANTES_CIDADE:
                    continue
            c = self.cid[n]
            achados[c["nome"]] = {"nome": c["nome"], "dist": c["dist"]}
        return sorted(achados.values(), key=lambda c: c["dist"])


async def contexto(lat, lon):
    info = await geo.descrever(lat, lon)
    cidades = await geo.no_raio(lat, lon)
    loc = Localizador(cidades, info["uf"], info["estado"], await geo.municipios())
    return info, cidades, loc


def _dedup(itens):
    vistos, out = set(), []
    for i in sorted(itens, key=lambda x: x["data"] or "", reverse=True):
        k = norm(i["titulo"])[:80]
        if k in vistos:
            continue
        vistos.add(k)
        out.append(i)
    return out


async def _coletar(tarefas):
    res = await asyncio.gather(*[t for _, t in tarefas], return_exceptions=True)
    itens, status = [], []
    for (nome, _), r in zip(tarefas, res, strict=True):
        if isinstance(r, Exception):
            status.append({"fonte": nome, "ok": False, "erro": type(r).__name__})
        else:
            status.append({"fonte": nome, "ok": True, "itens": len(r)})
            itens += r
    return itens, status


@cached(1200)
async def regionais(lat: float, lon: float):
    info, cidades, loc = await contexto(lat, lon)
    maiores = sorted(cidades, key=lambda c: -c["pop"])[:30]
    tarefas = [(f"Google Notícias: {info['nome']}", google_news(f'"{info["nome"]}" {PALAVRAS_GN}'))]
    for i in range(0, len(maiores), 6):
        bloco = " OR ".join(f'"{c["nome"]}"' for c in maiores[i:i + 6])
        tarefas.append((f"Google Notícias: {', '.join(c['nome'] for c in maiores[i:i + 3])}…",
                        google_news(f"({bloco}) {PALAVRAS_GN}")))
    if info["estado"]:
        tarefas.append((f"Google Notícias: {info['estado']}", google_news(f'"{info["estado"]}" {PALAVRAS_GN}', 15)))
    for f in FEEDS:
        if f["uf"] in (None, info["uf"]):
            tarefas.append((f["nome"], feed(f["url"], f["nome"])))
    itens, status = await _coletar(tarefas)

    limite = (datetime.now(UTC) - timedelta(days=45)).isoformat()
    out = []
    for i in itens:
        if i["data"] and i["data"] < limite:
            continue
        texto = f'{i["titulo"]} {i["resumo"]}'
        tg = tags(norm(texto))
        if not tg or tg == ["Previsão"]:
            continue
        cs = loc.achar(texto)
        if not cs:
            continue
        out.append({**i, "tags": tg, "cidades": cs[:6], "dist": cs[0]["dist"]})
    out = _dedup(out)
    contagem = Counter(t for i in out for t in i["tags"])
    return {"cidade": info, "raio_km": geo.RAIO_KM, "n_cidades": len(cidades), "itens": out[:150],
            "tags": contagem.most_common(), "fontes": status}


PORTAIS = [
    ("INMET", "https://portal.inmet.gov.br/", "Instituto Nacional de Meteorologia"),
    ("CPTEC/INPE", "https://www.cptec.inpe.br/", "Previsão e satélite do INPE"),
    ("MetSul", "https://metsul.com/", "Meteorologia do Sul do Brasil"),
    ("Climatempo", "https://www.climatempo.com.br/", "Previsão e notícias"),
    ("Windy", "https://www.windy.com/?{lat},{lon},8", "Mapas de modelos em tempo real"),
    ("Ventusky", "https://www.ventusky.com/?p={lat};{lon};8", "Mapas animados de vento, chuva e temperatura"),
    ("Meteoblue", "https://www.meteoblue.com/pt/tempo/semana/{lat}N{lon}E", "Meteogramas e multimodelos"),
    ("Zoom Earth", "https://zoom.earth/maps/satellite/#view={lat},{lon},8z", "Satélite em tempo quase real"),
    ("REDEMET", "https://redemet.decea.mil.br/", "Radares meteorológicos (DECEA)"),
    ("Cemaden", "https://www.gov.br/cemaden/", "Monitoramento de desastres naturais"),
    ("SGB/CPRM – SACE", "https://www.sgb.gov.br/sace/", "Alertas de cheias e níveis de rios"),
    ("Tempo.com", "https://www.tempo.com/", "Previsão e notícias"),
]


@cached(1800)
async def imprensa(lat: float, lon: float):
    info, cidades, _loc = await contexto(lat, lon)
    est = info["estado"] or info["nome"]
    tarefas = [(f["nome"], feed(f["url"], f["nome"])) for f in FEEDS if f["uf"] in (None, info["uf"])]
    tarefas += [
        (f"Google Notícias: previsão {est}", google_news(f'"previsão do tempo" "{est}"', 7)),
        ("Google Notícias: Climatempo", google_news(f"site:climatempo.com.br {est}", 10)),
        ("Google Notícias: meteorologia", google_news(f'meteorologia (frente fria OR temporal OR chuva) "{est}"', 7)),
    ]
    maiores = sorted(cidades, key=lambda c: -c["pop"])[:12]
    for i in range(0, len(maiores), 6):
        bloco = " OR ".join(f'"{c["nome"]}"' for c in maiores[i:i + 6])
        q = f'"Defesa Civil" (alerta OR aviso OR emergência OR evacuação OR desabrigados) ({bloco})'
        tarefas.append(("Google Notícias (Defesa Civil)", google_news(q, 14)))
    itens, status = await _coletar(tarefas)
    limite = (datetime.now(UTC) - timedelta(days=14)).isoformat()
    meteo = {f["nome"] for f in FEEDS if f.get("meteo")}
    out = []
    for i in itens:
        if i["data"] and i["data"] < limite:
            continue
        # veículos generalistas: o termo de clima precisa estar no título, não só no resumo
        tg = tags(norm(f'{i["titulo"]} {i["resumo"]}')) if i["fonte"] in meteo else tags(norm(i["titulo"]))
        if not tg and i["fonte"] not in meteo:
            continue
        out.append({**i, "tags": tg})
    out = _dedup(out)
    portais = [{"nome": n, "url": u.format(lat=round(lat, 3), lon=round(lon, 3)), "desc": d} for n, u, d in PORTAIS]
    return {"cidade": info, "itens": out[:120], "fontes": status, "portais": portais}
