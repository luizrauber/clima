# AGENTS.md — Guia do projeto HubClima

Instruções para agentes e colaboradores trabalhando neste repositório.

## Visão geral

- **HubClima** é um agregador meteorológico regional (FastAPI + frontend estático HTML/CSS/JS puro com Leaflet e Chart.js via CDN), sem banco de dados e sem chaves de API.
- **Produção**: hospedado no **Render** (plano Free, região `virginia`, Python `3.12`) via [render.yaml](render.yaml) e [.python-version](.python-version).

## Estrutura principal

- `backend/app/main.py`: API FastAPI, `GZipMiddleware`, `lifespan` (carrega `geo.municipios()` no boot e fecha `httpx.AsyncClient` no shutdown) e serve `frontend/`.
- `backend/app/common.py`: cliente `httpx` compartilhado (`close_client()`), `@cached(ttl, maxsize)` assíncrono com _singleflight_ e evicção LRU, utilitários (`haversine`, `norm`, `media`, `desvio`).
- `backend/app/previsao.py`: agregação paralela de 9 modelos via Open-Meteo + MET Norway + wttr.in + 7Timer! + INMET.
- `backend/app/chuva.py`: grade `19×13` (247 pontos em 2 lotes) de chuva/nebulosidade prevista para +48 h.
- `backend/app/alertas.py`: avisos INMET (cálculo geométrico até 150 km) + Defesa Civil (RSS RS + Google Notícias).
- `backend/app/noticias.py`: feeds RSS + Google Notícias num raio de 150 km com desambiguação de cidades homônimas/hidrônimos (`Localizador`).
- `backend/app/geo.py` e `backend/data/`: base local de municípios e população do IBGE versionada no Git (~1,1 MB) para evitar downloads no _cold start_.
- `frontend/`: `index.html`, `style.css`, `app.js` (geolocalização automática, busca manual, mapa animado e tema claro/escuro).
- `tests/`: suíte offline (`unittest` + `node --test`) sem chamadas reais à internet.

## Regras e armadilhas importantes

1. **Fuso horário (servidor em UTC)**: nunca use `datetime.now()` sem fuso para filtrar o dia atual; `previsao.agregar_dias` deve respeitar o `offset` da cidade e timestamps `gerado` devem sair em UTC.
2. **Cota Open-Meteo e limite de 512 MB RAM (Render Free)**: preserve o cache `@cached(..., maxsize=...)` com limite LRU e não aumente a grade de `chuva.py` (`19×13`) nem remova o arredondamento de `0.25°` sem avaliar o consumo da cota diária.
3. **Dependências de produção vs. desenvolvimento**: **não** adicione ferramentas de dev (`ruff`, `pytest`, etc.) em `backend/requirements.txt` (usado pelo Render). Use `backend/requirements-dev.txt` (`.venv-dev/`) e `package.json` (`devDependencies`).
4. **Invariantes do frontend**:
   - Não volte a fixar uma cidade padrão (`PADRAO`/Santa Cruz); sem `?lat=&lon=` na URL, o app deve tentar geolocalização e cair na tela `#tela-local` se falhar.
   - Mantenha `[hidden] { display: none !important; }` em `frontend/style.css`.
   - Mantenha o seletor de tema (`#btn-tema`, `data-tema`, `hubclima-tema`) sincronizado com os gráficos Chart.js e o mapa de alertas.
5. **CI e token GitHub**: `.github/workflows/test.yml` exige permissão `Workflows: Read and write` no Fine-grained PAT para `git push`.

## Comandos úteis

- **Rodar localmente**: `./run.sh` (`http://127.0.0.1:8765`)
- **Rodar todos os testes**: `./test.sh` (ou com venv Python completo contendo `backend/requirements.txt` para incluir `tests/test_api.py`)
- **Lint Python**: `.venv-dev/bin/ruff check backend/app tests`
- **Lint JS**: `npm run lint:js`
- **Formatação Frontend/Docs**: `npm run format:check` / `npm run format:write`
