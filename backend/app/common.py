"""Utilitários compartilhados: cliente HTTP, cache em memória, geometria e texto."""
import asyncio
import math
import time
import unicodedata
from collections import OrderedDict
from functools import wraps

import httpx

UA = "hubclima/1.0 (agregador meteorologico; contato lrauber)"
UA_NAVEGADOR = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36"

_client: httpx.AsyncClient | None = None


def client() -> httpx.AsyncClient:
    global _client
    if _client is None:
        _client = httpx.AsyncClient(
            timeout=httpx.Timeout(20.0, connect=8.0),
            limits=httpx.Limits(max_connections=40, max_keepalive_connections=15),
            follow_redirects=True,
            headers={"User-Agent": UA, "Accept-Language": "pt-BR,pt;q=0.9"},
        )
    return _client


async def close_client():
    global _client
    if _client is not None:
        await _client.aclose()
        _client = None


async def get_json(url, **kw):
    r = await client().get(url, **kw)
    r.raise_for_status()
    return r.json()


async def get_text(url, **kw):
    r = await client().get(url, **kw)
    r.raise_for_status()
    return r.text


def cached(ttl: int, maxsize: int = 128):
    """Cache assíncrono por argumentos, com TTL em segundos e limite LRU.
    Requisições simultâneas com a mesma chave compartilham a mesma tarefa."""
    def deco(fn):
        store: OrderedDict = OrderedDict()

        @wraps(fn)
        async def wrapper(*args, **kwargs):
            key = (args, tuple(sorted(kwargs.items())))
            now = time.time()
            hit = store.get(key)
            if hit and now - hit[0] < ttl:
                store.move_to_end(key)
                return await hit[1]
            expiradas = [k for k, (ts, _) in store.items() if now - ts >= ttl]
            for k in expiradas:
                store.pop(k, None)
            while len(store) >= maxsize:
                store.popitem(last=False)
            task = asyncio.create_task(fn(*args, **kwargs))
            entry = (now, task)
            store[key] = entry
            try:
                return await task
            except Exception:
                if store.get(key) is entry:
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
