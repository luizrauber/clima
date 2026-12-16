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

  const tabBtns = [...html.matchAll(/data-aba="([^"]+)"/g)].map((m, i) =>
    initEl("", { dataset: { aba: m[1] }, classes: i === 0 ? ["ativa"] : [] })
  );
  const abaSecs = [...html.matchAll(/id="(aba-[^"]+)"/g)].map((m, i) =>
    initEl(m[1], { classes: i === 0 ? ["aba", "ativa"] : ["aba"] })
  );

  const doc = {
    documentElement: { dataset: {} },
    querySelector(sel) {
      if (sel.startsWith(".abas button[data-aba=")) {
        const nome = sel.match(/data-aba="([^"]+)"/)?.[1];
        return tabBtns.find((b) => b.dataset.aba === nome) || null;
      }
      if (!els.has(sel)) els.set(sel, initEl(sel));
      return els.get(sel);
    },
    querySelectorAll(sel) {
      if (sel === ".abas button") return tabBtns;
      if (sel === ".aba") return abaSecs;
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
  return { els, store, calls, exports, doc };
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
