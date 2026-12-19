import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";

const ROOT = path.resolve(import.meta.dirname, "..");
const html = fs.readFileSync(path.join(ROOT, "frontend/index.html"), "utf8");
const css = fs.readFileSync(path.join(ROOT, "frontend/style.css"), "utf8");
const appJs = fs.readFileSync(path.join(ROOT, "frontend/app.js"), "utf8");

test("sintaxe e invariantes estáticos do frontend", () => {
  new vm.Script(appJs, { filename: "frontend/app.js" });

  const idsHtml = new Set([...html.matchAll(/\bid="([^"]+)"/g)].map((m) => m[1]));
  const idsJs = [...new Set([...appJs.matchAll(/\$\("#([a-zA-Z0-9_-]+)"\)/g)].map((m) => m[1]))];
  const faltando = idsJs.filter((id) => !idsHtml.has(id));
  assert.deepEqual(faltando, [], `IDs usados em app.js ausentes no HTML: ${faltando.join(", ")}`);

  for (const arq of ["frontend/index.html", "frontend/app.js", "frontend/style.css"]) {
    const conteudo = fs.readFileSync(path.join(ROOT, arq), "utf8");
    assert.equal(
      /PADRAO|Santa Cruz|-29\.7175/.test(conteudo),
      false,
      `Referência fixa encontrada em ${arq}`
    );
  }

  assert.match(css, /\[hidden\]\s*\{\s*display:\s*none\s*!important;\s*\}/);
});

function executarApp({
  search = "",
  hash = "",
  savedStorage = null,
  savedTema = null,
  prefersDark = false,
  geoHandler = null,
  fetchHandler = null,
} = {}) {
  const store = new Map();
  if (savedStorage) {
    store.set(
      "hubclima-loc",
      typeof savedStorage === "string" ? savedStorage : JSON.stringify(savedStorage)
    );
  }
  if (savedTema) {
    store.set("hubclima-tema", savedTema);
  }

  const els = new Map();
  const makeEl = (id = "", extra = {}) => ({
    id,
    hidden: false,
    focused: false,
    value: "",
    textContent: "",
    innerHTML: "",
    attrs: {},
    dataset: { ...extra.dataset },
    style: { setProperty() {} },
    listeners: {},
    _classes: new Set(extra.classes || []),
    classList: {
      toggle(c, force) {
        if (force === undefined) {
          this._has(c) ? this._del(c) : this._add(c);
          return this._has(c);
        }
        force ? this._add(c) : this._del(c);
        return force;
      },
      add(c) {
        this._add(c);
      },
      remove(c) {
        this._del(c);
      },
      contains(c) {
        return this._has(c);
      },
      _has(c) {
        return this._set.has(c);
      },
      _add(c) {
        this._set.add(c);
      },
      _del(c) {
        this._set.delete(c);
      },
    },
    setAttribute(k, v) {
      this.attrs[k] = String(v);
    },
    addEventListener(ev, fn) {
      (this.listeners[ev] ||= []).push(fn);
    },
    querySelectorAll() {
      return [];
    },
    focus() {
      this.focused = true;
    },
    scrollIntoView() {},
    closest() {
      return null;
    },
  });
  const initEl = (id, extra) => {
    const e = makeEl(id, extra);
    e.classList._set = e._classes;
    return e;
  };

  for (const m of html.matchAll(/\bid="([^"]+)"/g)) {
    els.set("#" + m[1], initEl(m[1]));
  }
  const navAbas = els.get("#nav-abas");
  navAbas.hidden = false;
  els.get("#tela-local").hidden = true;
  els.get("#btn-ultimo-local").hidden = true;
  els.get("#faixa-alerta").hidden = true;

  const satBtns = [...html.matchAll(/data-c="([^"]+)"/g)].map((m, i) =>
    initEl("", { dataset: { c: m[1] }, classes: i === 0 ? ["ativa"] : [] })
  );
  const tabBtns = [...html.matchAll(/data-aba="([^"]+)"/g)].map((m, i) =>
    initEl("", { dataset: { aba: m[1] }, classes: i === 0 ? ["ativa"] : [] })
  );
  const abaSecs = [...html.matchAll(/id="(aba-[^"]+)"/g)].map((m, i) =>
    initEl(m[1], { classes: i === 0 ? ["aba", "ativa"] : ["aba"] })
  );
  abaSecs.forEach((s) => els.set("#" + s.id, s));
  els.get("#chk-nuvens").checked = true;
  els.get("#chk-chuva").checked = true;

  const doc = {
    documentElement: { dataset: {} },
    querySelector(sel) {
      if (sel.startsWith(".abas button[data-aba=")) {
        const nome = sel.match(/data-aba="([^"]+)"/)?.[1];
        return tabBtns.find((b) => b.dataset.aba === nome) || null;
      }
      if (sel === "#sat-camadas .ativa") {
        return satBtns.find((b) => b.classList.contains("ativa")) || null;
      }
      if (!els.has(sel)) els.set(sel, initEl(sel));
      return els.get(sel);
    },
    querySelectorAll(sel) {
      if (sel === ".abas button") return tabBtns;
      if (sel === ".aba") return abaSecs;
      if (sel === "#sat-camadas button") return satBtns;
      return [];
    },
    addEventListener() {},
  };

  const calls = { geo: 0, fetch: [], history: [] };
  const locObj = { search, hash };

  const ctx = {
    document: doc,
    window: { addEventListener() {} },
    location: locObj,
    history: {
      replaceState(_s, _t, u) {
        calls.history.push(u);
        const [q, h = ""] = String(u).split("#");
        locObj.search = q.startsWith("?") ? q : "";
        locObj.hash = h ? "#" + h : "";
      },
    },
    localStorage: {
      getItem: (k) => (store.has(k) ? store.get(k) : null),
      setItem: (k, v) => store.set(k, String(v)),
      removeItem: (k) => store.delete(k),
    },
    navigator: {
      geolocation:
        geoHandler === false
          ? undefined
          : {
              getCurrentPosition(ok, err) {
                calls.geo++;
                if (geoHandler) geoHandler(ok, err);
              },
            },
    },
    fetch(u) {
      calls.fetch.push(u);
      return Promise.resolve({
        ok: true,
        status: 200,
        json: async () => (fetchHandler ? fetchHandler(u) : {}),
      });
    },
    Chart: class {
      destroy() {}
    },
    L: {
      map() {
        const layers = [];
        const panes = {};
        return {
          layers,
          setView() {
            return this;
          },
          createPane(n) {
            panes[n] = { style: {} };
            return panes[n];
          },
          getPane(n) {
            return panes[n] || { style: {} };
          },
          addLayer(l) {
            layers.push(l);
            return this;
          },
          removeLayer(l) {
            const idx = layers.indexOf(l);
            if (idx >= 0) layers.splice(idx, 1);
          },
          eachLayer(fn) {
            layers.forEach(fn);
          },
          invalidateSize() {},
          remove() {},
        };
      },
      tileLayer(u, opts = {}) {
        const layer = {
          _url: u,
          options: { zIndex: 1, ...opts },
          opacity: opts.opacity ?? 1,
          addTo(m) {
            this._map = m;
            m.addLayer(this);
            return this;
          },
          setOpacity(v) {
            this.opacity = v;
          },
          bringToBack() {
            const min = Math.min(...this._map.layers.map((l) => l.options?.zIndex ?? 1));
            this.options.zIndex = min - 1;
            return this;
          },
        };
        return layer;
      },
      circle() {
        return { addTo() {} };
      },
      circleMarker() {
        return {
          bindTooltip() {
            return this;
          },
          addTo() {},
        };
      },
    },
    matchMedia: (q) => ({ matches: prefersDark && q.includes("dark") }),
    getComputedStyle: () => ({ getPropertyValue: () => "#333" }),
    URLSearchParams,
    setTimeout: () => 1,
    clearTimeout() {},
    setInterval: () => 1,
    clearInterval() {},
    alert() {},
    console,
  };
  vm.createContext(ctx);
  vm.runInContext(appJs, ctx);
  const exports = vm.runInContext("({ locValido, esc, url, estado })", ctx);
  return { els, store, calls, exports, doc, satBtns };
}

const fakePrev = {
  atual: {
    temp: 24,
    sensacao: 25,
    umidade: 65,
    vento: 12,
    rajada: 20,
    dir_vento: 90,
    pressao: 1015,
    nuvens: 30,
    uv: 6,
    nascer: "06:00",
    ocaso: "19:00",
    codigo: 1,
    dia: true,
    descricao: "Poucas nuvens",
    fontes: {
      "open-meteo": { temp: 24, umidade: 65, vento: 12, pressao: 1015, nuvens: 30, codigo: 1 },
    },
  },
  dias: [
    {
      data: "2099-01-01",
      tmax: { media: 28, desvio: 0.5 },
      tmin: { media: 18 },
      chuva: { media: 0 },
      prob_chuva: 10,
      descricao: "Sol",
      codigo: 0,
      confianca: "alta",
      n_fontes: 4,
      fontes_tempestade: 0,
      fontes: {},
    },
  ],
  horas: [{ hora: "2099-01-01T12:00", temp: 24, temp_min: 23, temp_max: 25, chuva: 0 }],
  fontes: [{ id: "ecmwf", nome: "ECMWF", org: "UE", tipo: "Modelo", alcance: 15 }],
  erros: {},
};

const flush = () => new Promise((r) => setTimeout(r, 0));

test("abre com geolocalização quando sem coords na URL e GPS aceito", async () => {
  const { els, store, calls, exports } = executarApp({
    savedStorage: null,
    geoHandler: (ok) => ok({ coords: { latitude: -30.0346, longitude: -51.2177 } }),
    fetchHandler: (u) => {
      if (u.startsWith("/api/local"))
        return { nome: "Porto Alegre", uf: "RS", brasil: true, n_cidades: 80, raio_km: 150 };
      if (u.startsWith("/api/previsao")) return fakePrev;
      if (u.startsWith("/api/alertas")) return { inmet: [], defesa_civil: [], fontes: [] };
      return {};
    },
  });
  await flush();

  assert.equal(calls.geo, 1);
  assert.equal(els.get("#tela-local").hidden, true);
  assert.equal(els.get("#nav-abas").hidden, false);
  assert.equal(store.has("hubclima-loc"), true);
  assert.equal(store.has("clima-loc"), false);
  assert.equal(exports.estado.loc.lat, -30.0346);
  assert.ok(calls.fetch.some((u) => u.startsWith("/api/local?")));
  assert.ok(calls.fetch.some((u) => u.startsWith("/api/previsao?")));
  assert.ok(calls.fetch.some((u) => u.startsWith("/api/alertas?")));
});

test("pede para selecionar município quando GPS é negado", async () => {
  const { els, calls } = executarApp({
    savedStorage: { lat: -30.0346, lon: -51.2177, nome: "Porto Alegre" },
    geoHandler: (_ok, err) => err({ code: 1 }),
  });
  await flush();

  assert.equal(calls.geo, 1);
  assert.equal(els.get("#tela-local").hidden, false);
  assert.equal(els.get("#tela-local-titulo").textContent, "Selecione seu município");
  assert.equal(els.get("#nav-abas").hidden, true);
  assert.equal(els.get("#busca-inicial").focused, true);
  assert.equal(els.get("#btn-ultimo-local").hidden, false);
  assert.equal(els.get("#btn-ultimo-local").textContent, "Último consultado: Porto Alegre");
  assert.equal(
    calls.fetch.some((u) => u.startsWith("/api/previsao")),
    false
  );
});

test("URL com ?lat=&lon= carrega direto sem chamar geolocalização", async () => {
  const { els, calls } = executarApp({
    search: "?lat=-30.0346&lon=-51.2177&nome=Porto+Alegre",
    geoHandler: () => assert.fail("não deveria chamar geolocation"),
    fetchHandler: (u) => {
      if (u.startsWith("/api/local"))
        return { nome: "Porto Alegre", uf: "RS", brasil: true, n_cidades: 80, raio_km: 150 };
      if (u.startsWith("/api/previsao")) return fakePrev;
      if (u.startsWith("/api/alertas")) return { inmet: [], defesa_civil: [], fontes: [] };
      return {};
    },
  });
  await flush();

  assert.equal(calls.geo, 0);
  assert.equal(els.get("#tela-local").hidden, true);
  assert.ok(calls.fetch.some((u) => u.includes("/api/previsao?lat=-30.0346&lon=-51.2177")));
});

test("utilitários locValido, esc e url", () => {
  const { exports } = executarApp({ geoHandler: (_ok, err) => err({ code: 2 }) });
  assert.deepEqual(
    { ...exports.locValido({ lat: 0, lon: 0, nome: "Macapá" }) },
    { lat: 0, lon: 0, nome: "Macapá" }
  );
  assert.equal(exports.locValido({ lat: 95, lon: 0 }), null);
  assert.equal(exports.esc('<script>"x"</script>'), "&lt;script&gt;&quot;x&quot;&lt;/script&gt;");
  assert.equal(exports.url("javascript:alert(1)"), "#");
  assert.equal(exports.url("https://hubclima.onrender.com"), "https://hubclima.onrender.com");
});

test("alternância entre modo claro e escuro e persistência", () => {
  const { els, store, doc } = executarApp({
    savedTema: null,
    prefersDark: false,
    geoHandler: (_ok, err) => err({ code: 2 }),
  });
  const btn = els.get("#btn-tema");
  assert.equal(btn.textContent, "🌙");
  assert.equal(btn.attrs["aria-pressed"], "false");

  btn.listeners.click.forEach((fn) => fn());
  assert.equal(doc.documentElement.dataset.tema, "dark");
  assert.equal(store.get("hubclima-tema"), "dark");
  assert.equal(btn.textContent, "☀️");
  assert.equal(btn.attrs["aria-pressed"], "true");

  btn.listeners.click.forEach((fn) => fn());
  assert.equal(doc.documentElement.dataset.tema, "light");
  assert.equal(store.get("hubclima-tema"), "light");
  assert.equal(btn.textContent, "🌙");
  assert.equal(btn.attrs["aria-pressed"], "false");

  const darkSalvo = executarApp({
    savedTema: "dark",
    prefersDark: false,
    geoHandler: (_ok, err) => err({ code: 2 }),
  });
  assert.equal(darkSalvo.doc.documentElement.dataset.tema, "dark");
  assert.equal(darkSalvo.els.get("#btn-tema").textContent, "☀️");

  const lightNoSistemaEscuro = executarApp({
    savedTema: "light",
    prefersDark: true,
    geoHandler: (_ok, err) => err({ code: 2 }),
  });
  assert.equal(lightNoSistemaEscuro.doc.documentElement.dataset.tema, "light");
  assert.equal(lightNoSistemaEscuro.els.get("#btn-tema").textContent, "🌙");
});

test("trocar produto de satélite mantém camada acima do mapa base e abaixo do radar", async () => {
  const ultimo = "2026-12-19T10:50:00Z";
  const tRad = Math.floor(new Date("2026-12-19T11:50:00Z").getTime() / 1000);
  const { exports, satBtns } = executarApp({
    search: "?lat=-30.0346&lon=-51.2177&nome=Porto+Alegre",
    hash: "#mapa",
    geoHandler: () => assert.fail("não deveria chamar geolocation"),
    fetchHandler: (u) => {
      if (u.startsWith("/api/local"))
        return { nome: "Porto Alegre", uf: "RS", brasil: true, n_cidades: 80, raio_km: 150 };
      if (u.startsWith("/api/previsao")) return fakePrev;
      if (u.startsWith("/api/alertas")) return { inmet: [], defesa_civil: [], fontes: [] };
      if (u === "/api/satelite") {
        return {
          "GOES-East_ABI_GeoColor": { ultimo, nivel: 6 },
          "GOES-East_ABI_Band13_Clean_Infrared": { ultimo, nivel: 6 },
          "GOES-East_ABI_Air_Mass": { ultimo, nivel: 6 },
        };
      }
      if (u === "/api/radar") {
        return {
          host: "https://tilecache.rainviewer.com",
          radar: { past: [{ time: tRad, path: "/v2/radar/1" }] },
        };
      }
      if (u.startsWith("/api/chuva-prevista")) return null;
      return {};
    },
  });
  await flush();

  const mapa = exports.estado.mapas["mapa-anim-mapa"];
  assert.ok(mapa, "mapa animado deveria ter sido inicializado");

  const verificarOrdem = (produtoEsperado) => {
    const base = mapa.layers.find((l) => l._url?.includes("_Gray_Base"));
    const radar = mapa.layers.find((l) => l._url?.includes("rainviewer"));
    const satVisivel = mapa.layers.filter(
      (l) => l._url?.includes("gibs.earthdata.nasa.gov") && l.opacity === 1
    );
    assert.equal(satVisivel.length, 1);
    assert.ok(satVisivel[0]._url.includes(produtoEsperado));
    assert.ok(
      satVisivel[0].options.zIndex > base.options.zIndex,
      `satélite (${satVisivel[0].options.zIndex}) deveria ficar acima do mapa base (${base.options.zIndex})`
    );
    assert.ok(
      satVisivel[0].options.zIndex < radar.options.zIndex,
      `satélite (${satVisivel[0].options.zIndex}) deveria ficar abaixo do radar (${radar.options.zIndex})`
    );
  };

  verificarOrdem("GOES-East_ABI_GeoColor");

  // Troca para Infravermelho
  satBtns[1].onclick();
  verificarOrdem("GOES-East_ABI_Band13_Clean_Infrared");

  // Troca para Massa de ar
  satBtns[2].onclick();
  verificarOrdem("GOES-East_ABI_Air_Mass");

  // Volta para Cor real
  satBtns[0].onclick();
  verificarOrdem("GOES-East_ABI_GeoColor");
});

test("aba Indicações carrega e exibe os portais de meteorologia", async () => {
  const { els } = executarApp({
    search: "?lat=-30.0346&lon=-51.2177&nome=Porto+Alegre",
    hash: "#indicacoes",
    geoHandler: () => assert.fail("não deveria chamar geolocation"),
    fetchHandler: (u) => {
      if (u.startsWith("/api/local"))
        return { nome: "Porto Alegre", uf: "RS", brasil: true, n_cidades: 80, raio_km: 150 };
      if (u.startsWith("/api/previsao")) return fakePrev;
      if (u.startsWith("/api/alertas")) return { inmet: [], defesa_civil: [], fontes: [] };
      if (u.startsWith("/api/noticias")) {
        return {
          portais: [
            { nome: "INMET", url: "https://portal.inmet.gov.br/", desc: "Instituto Nacional" },
          ],
          itens: [],
          tags: [],
          fontes: [],
          n_cidades: 80,
        };
      }
      return {};
    },
  });
  await flush();

  assert.equal(els.get("#aba-indicacoes").classList.contains("ativa"), true);
  assert.match(els.get("#portais").innerHTML, /INMET/);
  assert.match(els.get("#portais").innerHTML, /portal\.inmet\.gov\.br/);
  const redesHtml = els.get("#redes-sociais").innerHTML;
  for (const nome of [
    "clima.terra",
    "meteorologista_piter_scheuer",
    "metsulcom",
    "climaterratempo",
    "planetaemfuriaoficial",
    "tornadosnobrasil",
  ]) {
    assert.ok(redesHtml.includes(nome), `Rede social ausente: ${nome}`);
  }
  assert.match(redesHtml, /icone-rede/);
});

test("aba Notícias exibe filtros por tag e por fonte sem aba Imprensa", async () => {
  assert.equal(html.includes('data-aba="imprensa"'), false);
  assert.equal(html.includes('id="aba-imprensa"'), false);
  const { els } = executarApp({
    search: "?lat=-30.0346&lon=-51.2177&nome=Porto+Alegre",
    hash: "#regiao",
    geoHandler: () => assert.fail("não deveria chamar geolocation"),
    fetchHandler: (u) => {
      if (u.startsWith("/api/local"))
        return { nome: "Porto Alegre", uf: "RS", brasil: true, n_cidades: 80, raio_km: 150 };
      if (u.startsWith("/api/previsao")) return fakePrev;
      if (u.startsWith("/api/alertas")) return { inmet: [], defesa_civil: [], fontes: [] };
      if (u.startsWith("/api/noticias")) {
        return {
          n_cidades: 80,
          portais: [],
          tags: [
            ["Chuva", 1],
            ["Previsão", 1],
          ],
          fontes: [{ fonte: "g1 RS", ok: true }],
          itens: [
            {
              titulo: "Previsão de chuva no RS",
              link: "https://g1.globo.com/rs/teste",
              fonte: "g1 RS",
              data: new Date().toISOString(),
              resumo: "",
              tags: ["Chuva", "Previsão"],
              cidades: [],
              dist: null,
            },
            {
              titulo: "Chuva antiga no RS",
              link: "https://g1.globo.com/rs/antiga",
              fonte: "g1 RS",
              data: new Date(Date.now() - 40 * 864e5).toISOString(),
              resumo: "",
              tags: ["Chuva"],
              cidades: [],
              dist: null,
            },
          ],
        };
      }
      return {};
    },
  });
  await flush();

  assert.equal(els.get("#aba-regiao").classList.contains("ativa"), true);
  assert.match(els.get("#filtro-fontes").innerHTML, /g1 RS/);
  assert.match(els.get("#filtro-tags").innerHTML, /Previsão/);
  assert.match(els.get("#lista-regiao").innerHTML, /Previsão de chuva no RS/);
  assert.match(els.get("#lista-regiao").innerHTML, /Chuva antiga no RS/);

  // Reduz filtro de dias para 7: matéria de 40 dias atrás deve sair
  const sliderDias = els.get("#dias-filtro");
  sliderDias.value = "7";
  sliderDias.oninput();
  assert.equal(String(els.get("#dias-filtro-v").textContent), "7");
  assert.match(els.get("#lista-regiao").innerHTML, /Previsão de chuva no RS/);
  assert.doesNotMatch(els.get("#lista-regiao").innerHTML, /Chuva antiga no RS/);
});
