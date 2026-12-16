# HubClima

> Busca e centraliza informações de alguns sites sobre o clima do município selecionado.
> Projeto inicialmente feito com Claude Desktop e refatorado com Antigravity App.

Painel do tempo com detecção automática por geolocalização (ou seleção manual de qualquer município) que **cruza várias
referências e mostra a média**, com satélite, radar, alertas oficiais e notícias de
clima e desastres num raio de 150 km. FastAPI + frontend estático (HTML/CSS/JS puro,
Leaflet e Chart.js via CDN). Nenhuma chave de API é necessária.

```bash
./run.sh            # http://127.0.0.1:8765
```

## Abas

| Aba                | O que mostra                                                                                                                                                                                                                                                                     | Fontes                                                                                                           |
| ------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------- |
| Agora              | condição atual média + 48 h (média e faixa entre modelos) + tabela por fonte                                                                                                                                                                                                     | Open-Meteo, MET Norway, wttr.in                                                                                  |
| Previsão 15 dias   | 16 dias de máx./mín./chuva/chance com confiança; clique num dia para ver cada fonte                                                                                                                                                                                              | 9 modelos globais via Open-Meteo, MET Norway, wttr.in, 7Timer!, INMET                                            |
| Satélite e radar   | um só mapa animado: observado (nuvens do satélite + chuva do radar, ~2–4 h para trás) → previsão hora a hora até +48 h (nebulosidade e chuva dos modelos); camadas Nuvens/Chuva ligáveis, satélite em cor real, infravermelho ou massa de ar; alternativa Windy (ECMWF, 10 dias) | GOES-East via NASA GIBS, RainViewer, Open-Meteo ECMWF+GFS+ICON numa grade 19×13 (~75 km, ~1.400 × 900 km), Windy |
| Alertas            | avisos do INMET cujo polígono passa a ≤150 km (mapa + riscos/instruções), Defesa Civil                                                                                                                                                                                           | INMET `/avisos/ativos`, RSS Defesa Civil RS, Google Notícias                                                     |
| Imprensa           | portais de meteorologia + matérias de clima dos últimos 14 dias                                                                                                                                                                                                                  | MetSul, g1, O Sul, Gazeta do Sul, CNN, Agência Brasil, Metrópoles, Climatempo (via Google Notícias)              |
| Notícias da região | matérias de clima/desastre que citam alguma das cidades do raio, com filtros por tipo, distância e cidade                                                                                                                                                                        | Google Notícias (buscas com as 30 maiores cidades do raio) + feeds acima                                         |

## Como a média é feita (`backend/app/previsao.py`)

- Cada modelo numérico (ECMWF, GFS, ICON, GEM, JMA, ARPEGE, UKMO, GRAPES, ACCESS) conta
  como uma referência, assim como MET Norway, wttr.in, 7Timer! e INMET. Cada uma tem
  alcance diferente (INMET 5 dias, wttr 3, ECMWF 15, GFS 16…), então os dias finais
  têm menos fontes — o número aparece em cada cartão.
- Temperatura, chuva e vento: média simples. Tempo previsto: código WMO de **severidade
  mediana** (com número par de fontes, a mediana superior). Chance de chuva: média entre
  a probabilidade informada e a fração de fontes que preveem chuva (≥1 mm ou código chuvoso).
- Confiança: desvio-padrão da máxima entre fontes (<1,5° e ≥4 fontes = alta; <3° = média).

## Raio de 150 km (`geo.py`, `noticias.py`, `alertas.py`)

Municípios com coordenadas vêm de `kelvins/municipios-brasileiros` e a população do IBGE
(baixados uma vez para `backend/data/`). Uma matéria só entra se citar uma cidade do raio
**e** um termo de clima/desastre. Armadilhas tratadas:

- nomes que são palavras comuns ou existem em vários estados (Estrela, Triunfo, Vera Cruz…)
  só contam se o texto também citar o estado/região;
- municípios homônimos de rios/lagos (Guaíba, Taquari, Caí…) só contam precedidos de
  "em", "de", "prefeitura" etc. — "Guaíba sobe" é o lago, "em Guaíba" é a cidade;
- em veículos generalistas, o termo de clima precisa estar no título.

Fora do Brasil a previsão funciona normalmente; alertas e notícias regionais ficam vazios.

## Cache

Em memória (com limite LRU): previsão 15 min, grade de chuva/nuvens prevista 2 h (a grade, de 247 pontos, custa ~740 chamadas da cota gratuita do Open-Meteo, 10 mil/dia), alertas 10 min, notícias 20–30 min, satélite 10 min, radar 5 min.

## Testes

Suíte offline e automatizada em `tests/` (sem chamadas de rede):

```bash
./test.sh
```

- **Backend (`tests/test_*.py`, `unittest`)**: cache LRU/singleflight/TTL, carregamento local de municípios e raio de 150 km, fuso horário e agregação multimodelos, cálculo geométrico de polígonos do INMET, desambiguação de notícias, grade `19×13` de chuva e contratos dos endpoints FastAPI (`TestClient`).
- **Frontend (`tests/frontend.test.mjs`, `node --test`)**: sintaxe JS, consistência de IDs DOM com `index.html`, geolocalização automática, fallback de seleção manual de município e utilitários.

## Publicar no Render

O repositório já tem `render.yaml` (plano gratuito) e `.python-version`.

1. Envie o repositório para o GitHub.
2. No Render: **New + → Blueprint**, conecte o GitHub e escolha o repositório. Ele lê
   o `render.yaml` e publica em `https://hubclima.onrender.com` (ou nome parecido, se
   já estiver em uso). Cada `git push` publica de novo automaticamente.

No plano gratuito o serviço dorme após 15 min sem acesso (a 1ª visita depois leva
~30–50 s). As bases de municípios/população já vão incluídas em `backend/data/`
para acelerar a inicialização (com download automático de fallback caso faltem). Se alguma fonte bloquear o
IP do Render, ela aparece com ✗ na lista de fontes da aba e as demais seguem funcionando.
