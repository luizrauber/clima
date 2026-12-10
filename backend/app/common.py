"""Utilitários compartilhados: cliente HTTP, cache em memória, geometria e texto."""
import asyncio
import math
import time
import unicodedata
from functools import wraps

import httpx

UA = "clima-scs/1.0 (agregador meteorologico local; contato lrauber)"
UA_NAVEGADOR = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36"

_client: httpx.AsyncClient | None = None


def client() -> httpx.AsyncClient:
    global _client
    if _client is None:
        _client = httpx.AsyncClient(
            timeout=httpx.Timeout(25.0, connect=10.0),
            follow_redirects=True,
            headers={"User-Agent": UA, "Accept-Language": "pt-BR,pt;q=0.9"},
        )
    return _client


async def get_json(url, **kw):
    r = await client().get(url, **kw)
    r.raise_for_status()
    return r.json()


async def get_text(url, **kw):
    r = await client().get(url, **kw)
    r.raise_for_status()
    return r.text


def cached(ttl: int):
    """Cache assíncrono por argumentos, com TTL em segundos. Requisições
    simultâneas com a mesma chave compartilham a mesma tarefa."""
    def deco(fn):
        store: dict = {}

        @wraps(fn)
        async def wrapper(*args, **kwargs):
            key = (args, tuple(sorted(kwargs.items())))
            hit = store.get(key)
            now = time.time()
            if hit and now - hit[0] < ttl:
                return await hit[1]
            task = asyncio.ensure_future(fn(*args, **kwargs))
            store[key] = (now, task)
            try:
                return await task
            except Exception:
                store.pop(key, None)
                raise
        wrapper.cache = store
        return wrapper
    return deco


def haversine(lat1, lon1, lat2, lon2) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def sem_acento(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def norm(s: str) -> str:
    return sem_acento(s or "").lower().strip()


def media(vals):
    v = [x for x in vals if x is not None]
    return sum(v) / len(v) if v else None


def desvio(vals):
    v = [x for x in vals if x is not None]
    if len(v) < 2:
        return None
    m = sum(v) / len(v)
    return math.sqrt(sum((x - m) ** 2 for x in v) / (len(v) - 1))
