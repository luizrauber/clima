/* HubClima — frontend */
const STORAGE_KEY = "hubclima-loc";
const TEMA_KEY = "hubclima-tema";
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) =>
  String(s ?? "").replace(
    /[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]
  );
const url = (u) => (/^https?:\/\//i.test(u || "") ? esc(u) : "#");
const num = (v, d = 0) =>
  v == null
    ? "—"
    : Number(v).toLocaleString("pt-BR", { maximumFractionDigits: d, minimumFractionDigits: d });
const SEM = ["Dom", "Seg", "Ter", "Qua", "Qui", "Sex", "Sáb"];

const estado = { loc: null, prev: null, alertas: null, carregado: {}, mapas: {} };

function locValido(o) {
  if (!o) return null;
  const lat = Number(o.lat),
    lon = Number(o.lon);
  if (
    !Number.isFinite(lat) ||
    !Number.isFinite(lon) ||
    lat < -90 ||
    lat > 90 ||
    lon < -180 ||
    lon > 180
  )
    return null;
  return { lat, lon, nome: o.nome || "" };
}

function lerLocalUrl() {
  const p = new URLSearchParams(location.search);
  if (p.get("lat") === null || p.get("lon") === null) return null;
  return locValido({ lat: p.get("lat"), lon: p.get("lon"), nome: p.get("nome") || "" });
}

function lerLocalSalvo() {
  try {
    return locValido(JSON.parse(localStorage.getItem(STORAGE_KEY)));
  } catch {
    return null;
  }
}

function salvarLocal(loc) {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(loc));
    localStorage.removeItem("clima-loc");
  } catch {}
  const p = new URLSearchParams({
    lat: loc.lat.toFixed(4),
    lon: loc.lon.toFixed(4),
    nome: loc.nome || "",
  });
  history.replaceState(null, "", "?" + p + (location.hash || "#agora"));
}

async function api(caminho) {
  if (!estado.loc) throw new Error("Local não selecionado");
  const { lat, lon } = estado.loc;
  const r = await fetch(`/api/${caminho}?lat=${lat}&lon=${lon}`);
  if (!r.ok) throw new Error(`${caminho}: HTTP ${r.status}`);
  return r.json();
}

/* ---------- ícones ---------- */
function icone(c, dia = true) {
  if (c == null) return "❔";
  if (c === 0) return dia ? "☀️" : "🌙";
  if (c === 1) return dia ? "🌤️" : "🌙";
  if (c === 2) return "⛅";
  if (c === 3) return "☁️";
  if (c === 45 || c === 48) return "🌫️";
  if (c >= 51 && c <= 57) return "🌦️";
  if (c >= 61 && c <= 67) return "🌧️";
  if ((c >= 71 && c <= 77) || c === 85 || c === 86) return "🌨️";
  if (c >= 80 && c <= 82) return "🌦️";
  return "⛈️";
}
const DIRS = ["N", "NE", "L", "SE", "S", "SO", "O", "NO"];
const direcao = (g) => (g == null ? "" : DIRS[Math.round(g / 45) % 8]);
const fmtData = (iso) => {
  const d = new Date(iso + "T12:00");
  return `${String(d.getDate()).padStart(2, "0")}/${String(d.getMonth() + 1).padStart(2, "0")}`;
};
const semana = (iso) => {
  const d = new Date(iso + "T12:00");
  const h = new Date();
  h.setHours(12, 0, 0, 0);
  const dd = Math.round((d - h) / 864e5);
  return dd === 0 ? "Hoje" : dd === 1 ? "Amanhã" : SEM[d.getDay()];
};
function quando(iso) {
  if (!iso) return "";
  const d = new Date(iso),
    m = (Date.now() - d) / 6e4;
  if (m < 60) return `há ${Math.max(1, Math.round(m))} min`;
  if (m < 1440) return `há ${Math.round(m / 60)} h`;
  if (m < 2880) return "ontem";
  return d.toLocaleDateString("pt-BR", { day: "2-digit", month: "short" });
}
const cor = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();

/* ---------- abas ---------- */
function abaDoHash() {
  const a = (location.hash || "#agora").slice(1);
  if (a === "satelite" || a === "radar") return "mapa";
  if (a === "imprensa") return "regiao";
  return a;
}

function abrirAba(nome) {
  if (nome === "satelite" || nome === "radar") nome = "mapa";
  if (nome === "imprensa") nome = "regiao";
  $$(".abas button").forEach((b) => b.classList.toggle("ativa", b.dataset.aba === nome));
  $(`.abas button[data-aba="${nome}"]`)?.scrollIntoView({
    block: "nearest",
    inline: "center",
    behavior: "smooth",
  });
  $$(".aba").forEach((s) => s.classList.toggle("ativa", s.id === "aba-" + nome));
  history.replaceState(null, "", location.search + "#" + nome);
  carregarAba(nome);
  setTimeout(
    () => Object.values(estado.mapas).forEach((m) => m && m.invalidateSize && m.invalidateSize()),
    50
  );
}

function carregarAba(nome) {
  if (!estado.loc || estado.carregado[nome]) return;
  estado.carregado[nome] = true;
  (
    ({
      mapa: iniciarMapa,
      alertas: renderAlertas,
      regiao: carregarRegiao,
      indicacoes: carregarIndicacoes,
    })[nome] || (() => {})
  )();
}

/* ---------- busca e geolocalização ---------- */
function vincularBusca(inp, ul) {
  let t,
    itens = [],
    sel = -1;
  const mostrar = () => {
    ul.innerHTML = itens
      .map(
        (r, i) =>
          `<li data-i="${i}" class="${i === sel ? "sel" : ""}">${esc(r.nome)}<small>${esc(r.regiao)}</small></li>`
      )
      .join("");
    ul.hidden = !itens.length;
  };
  const escolher = (r) => {
    ul.hidden = true;
    inp.value = "";
    trocarLocal({ lat: r.lat, lon: r.lon, nome: r.nome });
  };
  inp.addEventListener("input", () => {
    clearTimeout(t);
    const q = inp.value.trim();
    if (q.length < 2) {
      itens = [];
      mostrar();
      return;
    }
    t = setTimeout(async () => {
      try {
        itens = await (await fetch("/api/buscar?q=" + encodeURIComponent(q))).json();
      } catch {
        itens = [];
      }
      sel = -1;
      mostrar();
    }, 250);
  });
  inp.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown") {
      sel = Math.min(itens.length - 1, sel + 1);
      mostrar();
      e.preventDefault();
    } else if (e.key === "ArrowUp") {
      sel = Math.max(0, sel - 1);
      mostrar();
      e.preventDefault();
    } else if (e.key === "Enter" && itens.length) escolher(itens[Math.max(0, sel)]);
    else if (e.key === "Escape") ul.hidden = true;
  });
  ul.addEventListener("click", (e) => {
    const li = e.target.closest("li");
    if (li) escolher(itens[+li.dataset.i]);
  });
  document.addEventListener("click", (e) => {
    if (!e.target.closest(".busca")) ul.hidden = true;
  });
}

function mostrarTelaLocal(titulo, msg, focarBusca = false) {
  $("#nav-abas").hidden = true;
  $$(".aba").forEach((s) => s.classList.remove("ativa"));
  $("#faixa-alerta").hidden = true;
  $("#cidade-nome").textContent = "HubClima";
  $("#cidade-sub").textContent = "selecione seu município · média de várias referências";
  $("#tela-local-titulo").textContent = titulo;
  $("#tela-local-msg").textContent = msg;
  const ultimo = lerLocalSalvo();
  const btnUlt = $("#btn-ultimo-local");
  if (ultimo && ultimo.nome) {
    btnUlt.hidden = false;
    btnUlt.textContent = `Último consultado: ${ultimo.nome}`;
    btnUlt.onclick = () => trocarLocal(ultimo);
  } else {
    btnUlt.hidden = true;
  }
  $("#tela-local").hidden = false;
  if (focarBusca) $("#busca-inicial").focus();
}

let geoSeq = 0;
function tentarGeolocalizacao({ inicial = false } = {}) {
  const seq = ++geoSeq;
  if (!navigator.geolocation) {
    if (inicial || !estado.loc) {
      mostrarTelaLocal(
        "Selecione seu município",
        "Seu navegador não oferece geolocalização automática. Busque e escolha seu município abaixo:",
        true
      );
    } else {
      alert("Geolocalização indisponível neste navegador.");
    }
    return;
  }
  if (inicial || !estado.loc) {
    mostrarTelaLocal(
      "Obtendo sua localização…",
      "Permita o acesso à localização no navegador ou digite seu município abaixo."
    );
  }
  navigator.geolocation.getCurrentPosition(
    (p) => {
      if (seq !== geoSeq) return;
      trocarLocal({ lat: p.coords.latitude, lon: p.coords.longitude, nome: "" });
    },
    (err) => {
      if (seq !== geoSeq) return;
      const motivo =
        err && err.code === 1
          ? "A permissão de localização foi negada."
          : err && err.code === 3
            ? "A localização demorou demais para responder."
            : "Não foi possível obter sua localização automaticamente.";
      if (inicial || !estado.loc) {
        mostrarTelaLocal(
          "Selecione seu município",
          `${motivo} Busque e selecione o município desejado abaixo:`,
          true
        );
      } else {
        alert(motivo);
      }
    },
    { enableHighAccuracy: false, timeout: 8000, maximumAge: 300000 }
  );
}

function iniciarBusca() {
  vincularBusca($("#busca"), $("#sugestoes"));
  vincularBusca($("#busca-inicial"), $("#sugestoes-inicial"));
  $("#gps").addEventListener("click", () => tentarGeolocalizacao({ inicial: !estado.loc }));
  $("#btn-tentar-gps").addEventListener("click", () => tentarGeolocalizacao({ inicial: true }));
}

function trocarLocal(loc) {
  geoSeq++;
  estado.loc = loc;
  salvarLocal(loc);
  $("#tela-local").hidden = true;
  $("#nav-abas").hidden = false;
  estado.carregado = {};
  estado.prev = estado.alertas = estado.noticias = null;
  carregarTudo();
  const aba = abaDoHash();
  abrirAba($(`.abas button[data-aba="${aba}"]`) ? aba : "agora");
}

/* ---------- carga principal ---------- */
async function carregarTudo() {
  const loc = estado.loc;
  const { lat, lon } = loc;
  $("#cidade-nome").textContent = loc.nome || "Localizando…";
  $("#atual").innerHTML = `<div class="carregando">Consultando as fontes…</div>`;
  $("#dias").innerHTML = "";
  fetch(`/api/local?lat=${lat}&lon=${lon}`)
    .then((r) => r.json())
    .then((l) => {
      if (estado.loc !== loc) return;
      if (!estado.loc.nome) {
        estado.loc.nome = l.nome;
        salvarLocal(estado.loc);
      }
      $("#cidade-nome").textContent = estado.loc.nome + (l.uf ? ` – ${l.uf}` : "");
      document.title = `${estado.loc.nome} · HubClima`;
      $("#cidade-sub").textContent = l.brasil
        ? `média de várias referências · ${l.n_cidades} municípios num raio de ${l.raio_km} km`
        : "média de várias referências · fora do Brasil: alertas e notícias regionais limitados";
    })
    .catch(() => {});
  const pPrev = api("previsao")
    .then((p) => {
      if (estado.loc !== loc) return;
      estado.prev = p;
      renderAgora();
      renderDias();
    })
    .catch((e) => {
      if (estado.loc !== loc) return;
      $("#atual").innerHTML =
        `<div class="erro">Falha ao carregar a previsão: ${esc(e.message)}</div>`;
    });
  const pAlertas = api("alertas")
    .then((a) => {
      if (estado.loc !== loc) return;
      estado.alertas = a;
      renderFaixaAlerta();
      if (estado.carregado.alertas) renderAlertas();
    })
    .catch((e) => console.warn(e));
  await Promise.all([pPrev, pAlertas]);
}

/* ---------- aba Agora ---------- */
const NOMES_ATUAL = {
  "open-meteo": "Open-Meteo (melhor modelo)",
  metno: "MET Norway",
  wttr: "wttr.in",
};

function renderAgora() {
  const p = estado.prev,
    a = p.atual,
    h = p.dias[0];
  $("#atual").innerHTML = `
    <div class="topo-atual">
      <div class="icone">${icone(a.codigo, a.dia !== false)}</div>
      <div><div class="temp">${num(a.temp)}°</div><div class="desc">${esc(a.descricao)}</div>
        <div class="meta">Sensação ${num(a.sensacao)}° · média de ${Object.keys(a.fontes).length} fontes</div></div>
    </div>
    <div class="kv">
      <div><span>Umidade</span><b>${num(a.umidade)}%</b></div>
      <div><span>Vento</span><b>${num(a.vento)} km/h ${direcao(a.dir_vento)}</b></div>
      <div><span>Rajadas</span><b>${num(a.rajada)} km/h</b></div>
      <div><span>Pressão</span><b>${num(a.pressao)} hPa</b></div>
      <div><span>Nebulosidade</span><b>${num(a.nuvens)}%</b></div>
      <div><span>Índice UV (máx.)</span><b>${num(a.uv, 1)}</b></div>
      <div><span>Nascer do sol</span><b>${esc(a.nascer || "—")}</b></div>
      <div><span>Pôr do sol</span><b>${esc(a.ocaso || "—")}</b></div>
    </div>
    ${
      h
        ? `<div class="hoje"><b>Hoje:</b> <span class="tmax">${num(h.tmax?.media)}°</span> / <span class="tmin">${num(h.tmin?.media)}°</span>
      · chuva ${num(h.chuva?.media, 1)} mm · chance ${num(h.prob_chuva)}% · ${esc(h.descricao)}</div>`
        : ""
    }`;

  const linhas = Object.entries(a.fontes)
    .map(
      ([k, f]) => `<tr><td>${esc(NOMES_ATUAL[k] || k)}</td><td>${icone(f.codigo)}</td>
    <td>${num(f.temp, 1)}°</td><td>${num(f.sensacao, 1)}${f.sensacao != null ? "°" : ""}</td><td>${num(f.umidade)}%</td>
    <td>${num(f.vento)} km/h</td><td>${num(f.pressao)} hPa</td><td>${num(f.nuvens)}%</td></tr>`
    )
    .join("");
  $("#atual-fontes").innerHTML =
    `<table><thead><tr><th>Fonte</th><th>Tempo</th><th>Temp.</th><th>Sensação</th><th>Umidade</th><th>Vento</th><th>Pressão</th><th>Nuvens</th></tr></thead>
    <tbody>${linhas}<tr class="media"><td>Média</td><td>${icone(a.codigo)}</td><td>${num(a.temp, 1)}°</td><td>${num(a.sensacao, 1)}°</td><td>${num(a.umidade)}%</td>
    <td>${num(a.vento)} km/h</td><td>${num(a.pressao)} hPa</td><td>${num(a.nuvens)}%</td></tr></tbody></table>`;

  const falhas = Object.entries(p.erros || {});
  $("#lista-fontes").innerHTML =
    p.fontes
      .map(
        (f) => `<div class="fonte"><b>${esc(f.nome)}</b><span>${esc(f.org)}</span><br>
      <span>${esc(f.tipo)} · ${f.alcance} dias</span></div>`
      )
      .join("") +
    falhas
      .map(
        ([k, e]) =>
          `<div class="fonte falha"><b>${esc(k)}</b><span>indisponível agora: ${esc(e)}</span></div>`
      )
      .join("");

  graficoHoras(p.horas);
}

function graficoBase(id, cfg) {
  if (estado[id]) estado[id].destroy();
  const ink2 = cor("--ink2"),
    line = cor("--line");
  Chart.defaults.color = ink2;
  Chart.defaults.borderColor = line;
  Chart.defaults.font.family = "system-ui, sans-serif";
  if (matchMedia("(max-width: 600px)").matches) {
    cfg.options.scales.x.ticks.maxTicksLimit = 6;
    cfg.options.plugins.legend.labels.font = { size: 10 };
    cfg.options.plugins.legend.labels.boxWidth = 10;
    Object.values(cfg.options.scales).forEach((e) => e.title && (e.title.display = false));
  }
  estado[id] = new Chart($("#" + id), cfg);
}

function graficoHoras(horas) {
  const rot = horas.map((h) => {
    const d = new Date(h.hora);
    return d.getHours() === 0 ? `${SEM[d.getDay()]} 0h` : `${d.getHours()}h`;
  });
  graficoBase("g-horas", {
    type: "bar",
    data: {
      labels: rot,
      datasets: [
        {
          type: "line",
          label: "_max",
          data: horas.map((h) => h.temp_max),
          borderWidth: 0,
          pointRadius: 0,
          fill: "+1",
          backgroundColor: "rgba(232,89,12,.15)",
          yAxisID: "t",
        },
        {
          type: "line",
          label: "_min",
          data: horas.map((h) => h.temp_min),
          borderWidth: 0,
          pointRadius: 0,
          fill: false,
          yAxisID: "t",
        },
        {
          type: "line",
          label: "Temperatura média (°C)",
          data: horas.map((h) => h.temp),
          borderColor: cor("--warm"),
          borderWidth: 2.5,
          pointRadius: 0,
          tension: 0.3,
          yAxisID: "t",
        },
        {
          type: "bar",
          label: "Chuva média (mm/h)",
          data: horas.map((h) => h.chuva),
          backgroundColor: cor("--rain"),
          yAxisID: "c",
          barPercentage: 1,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: { labels: { filter: (l) => !l.text.startsWith("_"), boxWidth: 12 } },
        tooltip: {
          filter: (c) => !c.dataset.label.startsWith("_"),
          callbacks: { label: (c) => `${c.dataset.label}: ${num(c.raw, 1)}` },
        },
      },
      scales: {
        x: {
          ticks: { maxRotation: 0, autoSkip: true, maxTicksLimit: 12 },
          grid: { display: false },
        },
        t: { position: "left", title: { display: true, text: "°C" } },
        c: {
          position: "right",
          min: 0,
          suggestedMax: 5,
          grid: { display: false },
          title: { display: true, text: "mm" },
        },
      },
    },
  });
}

/* ---------- aba 15 dias ---------- */
function renderDias() {
  const dias = estado.prev.dias;
  $("#dias").innerHTML = dias
    .map(
      (d, i) => `<div class="dia" data-i="${i}">
      <div class="sem">${semana(d.data)}</div><div class="data">${fmtData(d.data)}</div>
      <div class="ic">${icone(d.codigo)}</div>
      <div class="tt"><span class="tmax">${num(d.tmax?.media)}°</span> <span class="tmin">${num(d.tmin?.media)}°</span></div>
      <div class="ch">💧 ${num(d.prob_chuva)}% · ${num(d.chuva?.media, 1)} mm</div>
      <div class="desc">${esc(d.descricao)}</div>
      ${d.fontes_tempestade ? `<div class="tempest">⚡ ${d.fontes_tempestade} de ${d.n_fontes} preveem tempestade</div>` : ""}
      <span class="conf ${d.confianca}" title="${d.n_fontes} fontes · desvio da máxima ${num(d.tmax?.desvio, 1)}°"><span class="cl">confiança </span>${d.confianca}<span class="nf"> · ${d.n_fontes} fontes</span></span>
    </div>`
    )
    .join("");
  $$("#dias .dia").forEach((el) => el.addEventListener("click", () => detalheDia(+el.dataset.i)));

  const rot = dias.map((d) => `${semana(d.data)} ${fmtData(d.data)}`);
  const desv = (d, k, s) => (d[k] ? d[k].media + s * (d[k].desvio || 0) : null);
  graficoBase("g-dias", {
    type: "bar",
    data: {
      labels: rot,
      datasets: [
        {
          type: "line",
          label: "_bmax1",
          data: dias.map((d) => desv(d, "tmax", 1)),
          borderWidth: 0,
          pointRadius: 0,
          fill: "+1",
          backgroundColor: "rgba(232,89,12,.14)",
          yAxisID: "t",
        },
        {
          type: "line",
          label: "_bmax2",
          data: dias.map((d) => desv(d, "tmax", -1)),
          borderWidth: 0,
          pointRadius: 0,
          fill: false,
          yAxisID: "t",
        },
        {
          type: "line",
          label: "_bmin1",
          data: dias.map((d) => desv(d, "tmin", 1)),
          borderWidth: 0,
          pointRadius: 0,
          fill: "+1",
          backgroundColor: "rgba(28,126,214,.14)",
          yAxisID: "t",
        },
        {
          type: "line",
          label: "_bmin2",
          data: dias.map((d) => desv(d, "tmin", -1)),
          borderWidth: 0,
          pointRadius: 0,
          fill: false,
          yAxisID: "t",
        },
        {
          type: "line",
          label: "Máxima média (°C)",
          data: dias.map((d) => d.tmax?.media),
          borderColor: cor("--warm"),
          backgroundColor: cor("--warm"),
          borderWidth: 2.5,
          tension: 0.3,
          yAxisID: "t",
        },
        {
          type: "line",
          label: "Mínima média (°C)",
          data: dias.map((d) => d.tmin?.media),
          borderColor: cor("--cold"),
          backgroundColor: cor("--cold"),
          borderWidth: 2.5,
          tension: 0.3,
          yAxisID: "t",
        },
        {
          type: "bar",
          label: "Chuva média (mm)",
          data: dias.map((d) => d.chuva?.media),
          backgroundColor: cor("--rain"),
          yAxisID: "c",
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: { labels: { filter: (l) => !l.text.startsWith("_"), boxWidth: 12 } },
        tooltip: {
          filter: (c) => !c.dataset.label.startsWith("_"),
          callbacks: { label: (c) => `${c.dataset.label}: ${num(c.raw, 1)}` },
        },
      },
      scales: {
        x: { ticks: { maxRotation: 0, autoSkip: true }, grid: { display: false } },
        t: { position: "left", title: { display: true, text: "°C" } },
        c: {
          position: "right",
          min: 0,
          suggestedMax: 20,
          grid: { display: false },
          title: { display: true, text: "mm" },
        },
      },
      onClick: (_, els) => els.length && detalheDia(els[0].index),
    },
  });
}

function detalheDia(i) {
  const d = estado.prev.dias[i],
    fontes = Object.fromEntries(estado.prev.fontes.map((f) => [f.id, f]));
  $$("#dias .dia").forEach((el) => el.classList.toggle("sel", +el.dataset.i === i));
  const linhas = Object.entries(d.fontes)
    .map(
      ([
        k,
        r,
      ]) => `<tr><td>${esc(fontes[k]?.nome || k)} <small class="sub">${esc(fontes[k]?.org || "")}</small></td>
      <td>${icone(r.codigo)} ${r.texto ? `<small>${esc(r.texto)}</small>` : ""}</td><td class="tmax">${num(r.tmax, 1)}°</td><td class="tmin">${num(r.tmin, 1)}°</td>
      <td>${r.chuva == null ? "—" : num(r.chuva, 1) + " mm"}</td><td>${r.prob == null ? "—" : r.prob + "%"}</td><td>${r.vento == null ? "—" : num(r.vento) + " km/h"}</td></tr>`
    )
    .join("");
  const el = $("#detalhe-dia");
  el.hidden = false;
  el.innerHTML = `<h2>${semana(d.data)}, ${fmtData(d.data)} — cada fonte <small>${d.n_fontes} fontes · máx. varia de ${num(d.tmax?.min, 1)}° a ${num(d.tmax?.max, 1)}°
      · chuva de ${num(d.chuva?.min, 1)} a ${num(d.chuva?.max, 1)} mm · ${num(d.concordancia_chuva)}% das fontes preveem chuva</small></h2>
    <div class="tabela-rolagem"><table><thead><tr><th>Fonte</th><th>Tempo</th><th>Máx.</th><th>Mín.</th><th>Chuva</th><th>Prob.</th><th>Vento máx.</th></tr></thead>
    <tbody>${linhas}<tr class="media"><td>Média</td><td>${icone(d.codigo)} ${esc(d.descricao)}</td><td>${num(d.tmax?.media, 1)}°</td><td>${num(d.tmin?.media, 1)}°</td>
    <td>${num(d.chuva?.media, 1)} mm</td><td>${num(d.prob_chuva)}%</td><td>${num(d.vento?.media)} km/h</td></tr></tbody></table></div>`;
  el.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

/* ---------- mapas ---------- */
function mapaBase(id, escuro = true) {
  if (estado.mapas[id]) {
    estado.mapas[id].remove();
  }
  const { lat, lon } = estado.loc;
  const m = L.map(id, { zoomControl: true, attributionControl: true }).setView([lat, lon], 7);
  const tema = escuro || temaEscuroAtivo() ? "Dark" : "Light";
  const esri = (s) =>
    `https://server.arcgisonline.com/ArcGIS/rest/services/${s}/MapServer/tile/{z}/{y}/{x}`;
  L.tileLayer(esri(`Canvas/World_${tema}_Gray_Base`), {
    attribution: "Base © Esri",
    maxZoom: 12,
    zIndex: 1,
  }).addTo(m);
  m.createPane("rotulos");
  m.getPane("rotulos").style.zIndex = 650;
  m.getPane("rotulos").style.pointerEvents = "none";
  // sobre imagens de satélite/radar, rótulos claros com contorno; nos alertas, a referência do tema
  L.tileLayer(
    esri(escuro ? "Reference/World_Boundaries_and_Places" : `Canvas/World_${tema}_Gray_Reference`),
    { pane: "rotulos", maxZoom: 12 }
  ).addTo(m);
  L.circle([lat, lon], {
    radius: 150000,
    color: "#ffd43b",
    weight: 1.5,
    dashArray: "6 6",
    fill: false,
    pane: "rotulos",
  }).addTo(m);
  L.circleMarker([lat, lon], {
    radius: 6,
    color: "#fff",
    weight: 2,
    fillColor: "#ff3b30",
    fillOpacity: 1,
    pane: "rotulos",
  })
    .bindTooltip(estado.loc.nome || "Local", {
      permanent: true,
      direction: "right",
      className: "rotulo-cidade",
    })
    .addTo(m);
  estado.mapas[id] = m;
  return m;
}

function animador(quadros, mostrar, slider, botao, inicio = quadros.length - 1) {
  let i = inicio,
    timer = null;
  slider.max = quadros.length - 1;
  slider.value = i;
  const ir = (n) => {
    i = n;
    slider.value = n;
    mostrar(n);
  };
  slider.oninput = () => ir(+slider.value);
  botao.onclick = () => {
    if (timer) {
      clearInterval(timer);
      timer = null;
      botao.textContent = "▶";
      return;
    }
    botao.textContent = "⏸";
    timer = setInterval(() => ir((i + 1) % quadros.length), 700);
  };
  ir(i);
  const parar = () => {
    if (timer) clearInterval(timer);
    timer = null;
    botao.textContent = "▶";
  };
  parar.parar = parar;
  parar.ir = ir; // satélite usa como função; radar usa .parar/.ir
  return parar;
}

/* ---------- satélite e radar (mapa animado) ---------- */
/* escala de cores (mm/h) próxima à do radar: azul claro → azul → amarelo → laranja → vermelho → magenta */
const ESCALA_CHUVA = [
  [0.1, [70, 180, 245, 0]],
  [0.6, [70, 180, 245, 200]],
  [1, [30, 140, 230, 215]],
  [2.5, [21, 90, 200, 225]],
  [5, [255, 238, 0, 215]],
  [10, [255, 170, 0, 225]],
  [20, [255, 68, 0, 235]],
  [35, [193, 0, 0, 240]],
  [50, [255, 0, 255, 245]],
];
function corChuva(v) {
  if (v < ESCALA_CHUVA[0][0]) return null;
  for (let k = 1; k < ESCALA_CHUVA.length; k++) {
    const [v1, c1] = ESCALA_CHUVA[k];
    if (v <= v1) {
      const [v0, c0] = ESCALA_CHUVA[k - 1],
        t = (v - v0) / (v1 - v0);
      return c0.map((x, i) => Math.round(x + (c1[i] - x) * t));
    }
  }
  return ESCALA_CHUVA[ESCALA_CHUVA.length - 1][1];
}
/* nebulosidade (%) → branco translúcido, como nuvens vistas de cima */
const corNuvem = (v) =>
  v < 15 ? null : [225, 230, 238, Math.round(Math.min(1, (v - 15) / 80) * 165)];

/* grade nx×ny (linha 0 = sul) → imagem interpolada, desfocada e com as bordas esmaecidas */
function imagemGrade(grade, nx, ny, cor, W = 320) {
  const H = Math.round((W * (ny - 1)) / (nx - 1));
  const cv = document.createElement("canvas");
  cv.width = W;
  cv.height = H;
  const ctx = cv.getContext("2d"),
    img = ctx.createImageData(W, H);
  for (let y = 0; y < H; y++) {
    const gy = (1 - y / (H - 1)) * (ny - 1),
      i0 = Math.min(ny - 2, Math.floor(gy)),
      fy = gy - i0;
    for (let x = 0; x < W; x++) {
      const gx = (x / (W - 1)) * (nx - 1),
        j0 = Math.min(nx - 2, Math.floor(gx)),
        fx = gx - j0;
      const a = grade[i0 * nx + j0],
        b = grade[i0 * nx + j0 + 1],
        c = grade[(i0 + 1) * nx + j0],
        d = grade[(i0 + 1) * nx + j0 + 1];
      const rgba = cor((a * (1 - fx) + b * fx) * (1 - fy) + (c * (1 - fx) + d * fx) * fy);
      if (!rgba) continue;
      const borda = Math.min(x, y, W - 1 - x, H - 1 - y) / (H * 0.1);
      const o = (y * W + x) * 4;
      img.data[o] = rgba[0];
      img.data[o + 1] = rgba[1];
      img.data[o + 2] = rgba[2];
      img.data[o + 3] = rgba[3] * Math.min(1, borda);
    }
  }
  ctx.putImageData(img, 0, 0);
  // a grade tem passo de ~30 km: um desfoque leve esconde o "quadriculado" da interpolação
  const out = document.createElement("canvas");
  out.width = W;
  out.height = H;
  const o2 = out.getContext("2d");
  o2.filter = `blur(${Math.round(W / 70)}px)`;
  o2.drawImage(cv, 0, 0);
  return out.toDataURL();
}

const DEZ_MIN = 600;
let pararMapa = null;

async function iniciarMapa() {
  const m = mapaBase("mapa-anim-mapa", true);
  const { lat, lon } = estado.loc;
  $("#lnk-windy").href = `https://www.windy.com/-Chuva-rain?rain,${lat},${lon},8`;
  $("#lnk-zoomearth").href = `https://zoom.earth/maps/satellite/#view=${lat},${lon},8z`;
  $("#windy").dataset.src =
    `https://embed.windy.com/embed.html?type=map&location=coordinates&metricRain=mm&metricTemp=%C2%B0C&metricWind=km%2Fh&zoom=7&overlay=rain&product=ecmwf&level=surface&lat=${lat}&lon=${lon}&detailLat=${lat}&detailLon=${lon}&marker=true`;
  $$("#mapa-modo button").forEach(
    (b) =>
      (b.onclick = () => {
        $$("#mapa-modo button").forEach((x) => x.classList.toggle("ativa", x === b));
        const w = b.dataset.m === "windy";
        [
          "#mapa-anim-mapa",
          "#mapa-anim",
          "#mapa-camadas",
          "#mapa-atalhos",
          ".legenda-radar",
        ].forEach((s) => ($(s).hidden = w));
        $("#windy").hidden = !w;
        if (w && !$("#windy").src) $("#windy").src = $("#windy").dataset.src;
        if (!w) m.invalidateSize();
      })
  );
  $("#mapa-hora").textContent = "carregando…";

  const [sat, rv, pv] = await Promise.all([
    fetch("/api/satelite")
      .then((r) => r.json())
      .catch(() => null),
    fetch("/api/radar")
      .then((r) => r.json())
      .catch(() => null),
    api("chuva-prevista").catch(() => null),
  ]);

  /* ---- passado: passos de 10 min unindo satélite (atrasado) e radar ---- */
  const radar = (rv?.radar?.past || []).map((q) => ({
    t: q.time,
    camada: L.tileLayer(`${rv.host}${q.path}/256/{z}/{x}/{y}/2/1_1.png`, {
      opacity: 0,
      maxNativeZoom: 7,
      maxZoom: 12,
      zIndex: 20,
      attribution: "RainViewer",
    }).addTo(m),
  }));
  let satCamadas = []; // [{t, camada}] do tipo de imagem escolhido
  let satTipo = $("#sat-camadas .ativa").dataset.c;
  const montarSat = () => {
    satCamadas.forEach((s) => m.removeLayer(s.camada));
    satCamadas = [];
    const c = sat?.[satTipo];
    if (!c?.ultimo) return;
    const fimSat = Math.floor(new Date(c.ultimo).getTime() / 1000);
    for (let k = 11; k >= 0; k--) {
      const t = fimSat - k * DEZ_MIN,
        iso = new Date(t * 1000).toISOString().slice(0, 19) + "Z";
      const camada = L.tileLayer(
        `https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/${satTipo}/default/${iso}/GoogleMapsCompatible_Level${c.nivel}/{z}/{y}/{x}.png`,
        {
          maxNativeZoom: c.nivel,
          maxZoom: 12,
          opacity: 0,
          zIndex: 10,
          attribution: "NASA GIBS · NOAA GOES",
        }
      );
      camada.addTo(m);
      satCamadas.push({ t, camada });
    }
  };
  montarSat();

  const tSat = satCamadas.map((s) => s.t),
    tRad = radar.map((r) => r.t);
  const inicio = Math.min(...tSat, ...tRad),
    fimPassado = Math.max(...tSat, ...tRad);
  const quadros = [];
  if (isFinite(inicio)) {
    for (let t = Math.floor(inicio / DEZ_MIN) * DEZ_MIN; t <= fimPassado; t += DEZ_MIN)
      quadros.push({ t, tipo: "obs" });
  }
  const agora = Math.max(0, quadros.length - 1);
  if (pv) pv.tempos.forEach((t, k) => quadros.push({ t, tipo: "prev", k }));
  if (!quadros.length) {
    $("#mapa-hora").textContent = "indisponível";
    return;
  }

  const ultimoAte = (lista, t, tol) => {
    let r = null;
    lista.forEach((x, i) => {
      if (x.t <= t + 60 && t - x.t <= tol) r = i;
    });
    return r;
  };
  const prevCamadas = {}; // k → {nuvem, chuva}, geradas só quando exibidas
  const fmt = (t) =>
    new Date(t * 1000).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
  let atual = agora;

  const mostrar = (n) => {
    atual = n;
    const q = quadros[n],
      verNuvens = $("#chk-nuvens").checked,
      verChuva = $("#chk-chuva").checked;
    let iSat = null,
      iRad = null;
    if (q.tipo === "obs") {
      iSat = ultimoAte(satCamadas, q.t, 6 * 3600); // satélite atrasado: mantém a última imagem
      iRad = ultimoAte(radar, q.t, 900); // radar: só se houver quadro deste horário
    } else if (!prevCamadas[q.k]) {
      prevCamadas[q.k] = {
        nuvem: L.imageOverlay(imagemGrade(pv.nuvens[q.k], pv.nx, pv.ny, corNuvem), pv.limites, {
          opacity: 0,
          attribution: "Open-Meteo (ECMWF, GFS, ICON)",
        }).addTo(m),
        chuva: L.imageOverlay(imagemGrade(pv.quadros[q.k], pv.nx, pv.ny, corChuva), pv.limites, {
          opacity: 0,
        }).addTo(m),
      };
    }
    satCamadas.forEach((s, i) => s.camada.setOpacity(verNuvens && i === iSat ? 1 : 0));
    radar.forEach((r, i) => r.camada.setOpacity(verChuva && i === iRad ? 0.85 : 0));
    Object.entries(prevCamadas).forEach(([k, c]) => {
      const vis = q.tipo === "prev" && +k === q.k;
      c.nuvem.setOpacity(vis && verNuvens ? 0.9 : 0);
      c.chuva.setOpacity(vis && verChuva ? 0.85 : 0);
    });
    const d = new Date(q.t * 1000),
      hoje = d.toDateString() === new Date().toDateString();
    $("#mapa-hora").textContent = hoje ? fmt(q.t) : `${SEM[d.getDay()]} ${fmt(q.t)}`;
    const tag = $("#mapa-tipo");
    if (q.tipo === "obs") {
      const partes = [
        iSat != null ? `satélite ${fmt(satCamadas[iSat].t)}` : null,
        iRad != null ? `radar ${fmt(radar[iRad].t)}` : "sem radar",
      ].filter(Boolean);
      tag.textContent = `${n === agora ? "AGORA" : "OBSERVADO"} · ${partes.join(" · ")}`;
      tag.className = "tipo-quadro radar";
    } else {
      tag.textContent = `PREVISÃO · +${Math.max(1, Math.round((q.t * 1000 - Date.now()) / 36e5))} h · nuvens e chuva dos modelos`;
      tag.className = "tipo-quadro previsao";
    }
  };

  $("#mapa-quadro").style.setProperty(
    "--agora",
    (100 * agora) / Math.max(1, quadros.length - 1) + "%"
  );
  $("#mapa-quadro").classList.toggle("com-previsao", !!pv);
  if (pararMapa) pararMapa();
  const ctl = animador(quadros, mostrar, $("#mapa-quadro"), $("#mapa-play"), agora);
  pararMapa = ctl.parar;

  $("#chk-nuvens").onchange = $("#chk-chuva").onchange = () => mostrar(atual);
  $$("#sat-camadas button").forEach(
    (b) =>
      (b.onclick = () => {
        $$("#sat-camadas button").forEach((x) => x.classList.toggle("ativa", x === b));
        satTipo = b.dataset.c;
        $("#chk-nuvens").checked = true;
        montarSat();
        mostrar(atual);
      })
  );
  $$("#mapa-atalhos button").forEach(
    (b) =>
      (b.onclick = () => {
        const h = +b.dataset.h;
        let k = h < 0 ? 0 : agora;
        if (h > 0) {
          k = quadros.findIndex(
            (q) => q.tipo === "prev" && q.t >= Date.now() / 1000 + h * 3600 - 60
          );
          if (k < 0) k = quadros.length - 1;
        }
        ctl.ir(k);
      })
  );
}

/* ---------- alertas ---------- */
function renderFaixaAlerta() {
  const a = estado.alertas,
    f = $("#faixa-alerta"),
    b = $("#badge-alertas");
  const aqui = a.inmet.filter((x) => x.atinge_cidade);
  b.hidden = !a.inmet.length;
  b.textContent = a.inmet.length;
  if (!aqui.length) {
    f.hidden = true;
    return;
  }
  const pior = aqui[0];
  f.hidden = false;
  f.style.background = pior.cor;
  f.innerHTML = `⚠️ ${aqui.length > 1 ? `${aqui.length} avisos do INMET` : "Aviso do INMET"} para ${esc(estado.loc.nome)}: ${esc(pior.evento)} (${esc(pior.severidade)}),
    ${esc(pior.inicio)} até ${esc(pior.fim)} — ver detalhes`;
  f.onclick = () => abrirAba("alertas");
}

function itemNoticia(i, extra = "") {
  const cidades = (i.cidades || []).map((c) => `${esc(c.nome)} (${num(c.dist)} km)`).join(", ");
  return `<div class="noticia"><div>
      <a class="tit" href="${url(i.link)}" target="_blank" rel="noopener">${esc(i.titulo)}</a>
      ${i.resumo ? `<div class="res">${esc(i.resumo)}</div>` : ""}
      <div class="meta">${extra}<b>${esc(i.fonte)}</b><span>${quando(i.data)}</span>
        ${(i.tags || []).map((t) => `<span class="tag ${esc(t)}">${esc(t)}</span>`).join("")}
        ${cidades ? `<span>📍 ${cidades}</span>` : ""}</div>
    </div>${i.imagem ? `<img src="${url(i.imagem)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()">` : ""}</div>`;
}

function renderAlertas() {
  const a = estado.alertas;
  if (!a) {
    $("#lista-inmet").innerHTML = `<div class="carregando">Carregando alertas…</div>`;
    return;
  }
  const m = mapaBase("mapa-alertas", false);
  m.scrollWheelZoom.disable();
  [...a.inmet].reverse().forEach((x) =>
    L.geoJSON(x.poligono, { style: { color: x.cor, weight: 1, fillOpacity: 0.25 } })
      .bindPopup(
        `<b>${esc(x.evento)}</b><br>${esc(x.severidade)}<br>${esc(x.inicio)} → ${esc(x.fim)}`
      )
      .addTo(m)
  );
  m.setView([estado.loc.lat, estado.loc.lon], 6);

  $("#lista-inmet").innerHTML = a.inmet.length
    ? a.inmet
        .map(
          (x) => `<div class="aviso" style="border-color:${esc(x.cor)}">
      <h3>${esc(x.evento)} <span class="selo" style="background:${esc(x.cor)};color:#111">${esc(x.severidade)}</span>
        ${x.atinge_cidade ? `<span class="selo">atinge ${esc(estado.loc.nome)}</span>` : `<span class="selo cinza">a ${x.dist_km} km</span>`}
        ${x.periodo === "futuro" ? `<span class="selo cinza">futuro</span>` : ""}</h3>
      <div class="quando">${esc(x.inicio)} até ${esc(x.fim)} · ${x.cidades_raio.length} municípios do raio na área do aviso</div>
      ${x.riscos.length ? `<ul>${x.riscos.map((r) => `<li>${esc(r)}</li>`).join("")}</ul>` : ""}
      ${x.instrucoes.length ? `<details><summary>O que fazer</summary><ul>${x.instrucoes.map((r) => `<li>${esc(r)}</li>`).join("")}</ul></details>` : ""}
      ${x.cidades_raio.length ? `<details><summary>Municípios no raio</summary><p>${x.cidades_raio.map(esc).join(", ")}</p></details>` : ""}
      <a href="${url(x.link)}" target="_blank" rel="noopener">Ver aviso no INMET ↗</a></div>`
        )
        .join("")
    : `<div class="vazio">✅ Nenhum aviso meteorológico do INMET vigente num raio de ${a.raio_km} km.</div>`;

  $("#site-dc").innerHTML = a.site_defesa_civil
    ? `<a href="${url(a.site_defesa_civil)}" target="_blank" rel="noopener">Site da Defesa Civil ${esc(a.cidade.uf)} ↗</a>`
    : "";
  let filtro = "raio";
  const lista = () => {
    const itens = a.defesa_civil.filter((i) => filtro === "todos" || i.no_raio);
    $("#lista-dc").innerHTML = itens.length
      ? itens
          .slice(0, 80)
          .map((i) => itemNoticia(i, i.oficial ? `<span class="selo oficial">oficial</span>` : ""))
          .join("")
      : `<div class="vazio">Nenhum alerta da Defesa Civil para cidades do raio nos últimos 30 dias.</div>`;
  };
  $$("#filtro-dc button").forEach(
    (b) =>
      (b.onclick = () => {
        filtro = b.dataset.f;
        $$("#filtro-dc button").forEach((x) => x.classList.toggle("ativa", x === b));
        lista();
      })
  );
  lista();
  $("#fontes-alertas").textContent =
    "Fontes: " + a.fontes.map((f) => `${f.fonte} ${f.ok ? "✓" : "✗"}`).join(" · ");
}

/* ---------- filtros de notícias ---------- */
function filtrosTags(el, contagem, aoMudar) {
  let ativa = null;
  el.innerHTML =
    `<button class="ativa" data-t="">Todas</button>` +
    contagem
      .map(([t, n]) => `<button data-t="${esc(t)}">${esc(t)}<span class="n">${n}</span></button>`)
      .join("");
  $$("button", el).forEach(
    (b) =>
      (b.onclick = () => {
        ativa = b.dataset.t || null;
        $$("button", el).forEach((x) => x.classList.toggle("ativa", x === b));
        aoMudar(ativa);
      })
  );
}

function obterNoticias() {
  const loc = estado.loc;
  if (!estado.noticias) {
    estado.noticias = api("noticias").catch((e) => {
      if (estado.loc === loc) estado.noticias = null;
      throw e;
    });
  }
  return estado.noticias;
}

const ICONES_REDE = {
  instagram: `<svg class="icone-rede" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="2" y="2" width="20" height="20" rx="5"/><circle cx="12" cy="12" r="4"/><circle cx="17.5" cy="6.5" r="1" fill="currentColor" stroke="none"/></svg>`,
  youtube: `<svg class="icone-rede" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M23.5 6.2a3 3 0 0 0-2.1-2.1C19.5 3.6 12 3.6 12 3.6s-7.5 0-9.4.5A3 3 0 0 0 .5 6.2 31.4 31.4 0 0 0 0 12a31.4 31.4 0 0 0 .5 5.8 3 3 0 0 0 2.1 2.1c1.9.5 9.4.5 9.4.5s7.5 0 9.4-.5a3 3 0 0 0 2.1-2.1A31.4 31.4 0 0 0 24 12a31.4 31.4 0 0 0-.5-5.8ZM9.6 15.6V8.4l6.2 3.6-6.2 3.6Z"/></svg>`,
  facebook: `<svg class="icone-rede" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M22 12a10 10 0 1 0-11.6 9.9v-7h-2.5V12h2.5V9.8c0-2.5 1.5-3.9 3.8-3.9 1.1 0 2.2.2 2.2.2v2.4h-1.2c-1.2 0-1.6.8-1.6 1.6V12h2.7l-.4 2.9h-2.3v7A10 10 0 0 0 22 12Z"/></svg>`,
};

const REDES_SOCIAIS = [
  {
    rede: "instagram",
    nome: "clima.terra",
    url: "https://www.instagram.com/clima.terra/",
    desc: "Instagram",
  },
  {
    rede: "instagram",
    nome: "meteorologista_piter_scheuer",
    url: "https://www.instagram.com/meteorologista_piter_scheuer/",
    desc: "Instagram",
  },
  {
    rede: "youtube",
    nome: "metsulcom",
    url: "https://www.youtube.com/@metsulcom",
    desc: "YouTube",
  },
  {
    rede: "youtube",
    nome: "climaterratempo",
    url: "https://www.youtube.com/@climaterratempo",
    desc: "YouTube",
  },
  {
    rede: "facebook",
    nome: "planetaemfuriaoficial",
    url: "https://www.facebook.com/planetaemfuriaoficial",
    desc: "Facebook",
  },
  {
    rede: "facebook",
    nome: "tornadosnobrasil",
    url: "https://www.facebook.com/tornadosnobrasil",
    desc: "Facebook",
  },
];

async function carregarIndicacoes() {
  $("#redes-sociais").innerHTML = REDES_SOCIAIS.map(
    (r) =>
      `<a href="${url(r.url)}" target="_blank" rel="noopener"><b class="com-icone">${ICONES_REDE[r.rede] || ""}${esc(r.nome)} ↗</b><span>${esc(r.desc)}</span></a>`
  ).join("");
  $("#portais").innerHTML = `<div class="carregando">Carregando indicações…</div>`;
  try {
    const d = await obterNoticias();
    $("#portais").innerHTML = d.portais
      .map(
        (p) =>
          `<a href="${url(p.url)}" target="_blank" rel="noopener"><b>${esc(p.nome)} ↗</b><span>${esc(p.desc)}</span></a>`
      )
      .join("");
  } catch (e) {
    estado.carregado.indicacoes = false;
    $("#portais").innerHTML = `<div class="erro">Falha: ${esc(e.message)}</div>`;
  }
}

async function carregarRegiao() {
  $("#lista-regiao").innerHTML =
    `<div class="carregando">Buscando matérias e cobertura na imprensa…</div>`;
  try {
    const d = await obterNoticias();
    $("#regiao-sub").textContent =
      `${d.itens.length} matérias · ${d.n_cidades} municípios monitorados · últimos 60 dias`;
    let tag = null,
      fonte = null,
      dist = 150,
      diasMax = 60,
      cidade = null;
    const lista = () => {
      const limiteMs = Date.now() - diasMax * 864e5;
      const itens = d.itens.filter((i) => {
        if (i.data && new Date(i.data).getTime() < limiteMs) return false;
        return (
          (!tag || (i.tags || []).includes(tag)) &&
          (!fonte || i.fonte === fonte) &&
          (dist >= 150 || (i.dist != null && i.dist <= dist)) &&
          (!cidade || (i.cidades || []).some((c) => c.nome === cidade))
        );
      });
      $("#lista-regiao").innerHTML = itens.length
        ? itens.map((i) => itemNoticia(i)).join("")
        : `<div class="vazio">Nenhuma matéria com esses filtros.</div>`;
    };
    const cont = {};
    d.itens.forEach((i) =>
      (i.cidades || []).forEach((c) => (cont[c.nome] = (cont[c.nome] || 0) + 1))
    );
    const top = Object.entries(cont)
      .sort((a, b) => b[1] - a[1])
      .slice(0, 18);
    $("#cidades-citadas").innerHTML = top
      .map(([c, n]) => `<span class="chip" data-c="${esc(c)}">📍 ${esc(c)} · ${n}</span>`)
      .join("");
    $$("#cidades-citadas .chip").forEach(
      (el) =>
        (el.onclick = () => {
          cidade = cidade === el.dataset.c ? null : el.dataset.c;
          $$("#cidades-citadas .chip").forEach((x) =>
            x.classList.toggle("ativa", x.dataset.c === cidade)
          );
          lista();
        })
    );
    filtrosTags($("#filtro-tags"), d.tags, (t) => {
      tag = t;
      lista();
    });
    const fontes = Object.entries(
      d.itens.reduce((acc, i) => ((acc[i.fonte] = (acc[i.fonte] || 0) + 1), acc), {})
    )
      .sort((a, b) => b[1] - a[1])
      .slice(0, 12);
    filtrosTags($("#filtro-fontes"), fontes, (f) => {
      fonte = f;
      lista();
    });
    $("#dist").oninput = () => {
      dist = +$("#dist").value;
      $("#dist-v").textContent = dist;
      lista();
    };
    $("#dias-filtro").oninput = () => {
      diasMax = +$("#dias-filtro").value;
      $("#dias-filtro-v").textContent = diasMax;
      lista();
    };
    lista();
    $("#fontes-regiao").textContent =
      "Consultados: " + d.fontes.map((f) => `${f.fonte} ${f.ok ? "✓" : "✗"}`).join(" · ");
  } catch (e) {
    estado.carregado.regiao = false;
    $("#lista-regiao").innerHTML = `<div class="erro">Falha: ${esc(e.message)}</div>`;
  }
}

/* ---------- tema claro / escuro ---------- */
function temaEscuroAtivo() {
  const t = document.documentElement.dataset.tema;
  if (t === "dark") return true;
  if (t === "light") return false;
  return matchMedia("(prefers-color-scheme: dark)").matches;
}

function aplicarTema(tema, salvar = true) {
  if (tema === "dark" || tema === "light") {
    document.documentElement.dataset.tema = tema;
    if (salvar) {
      try {
        localStorage.setItem(TEMA_KEY, tema);
      } catch {}
    }
  }
  const escuro = temaEscuroAtivo();
  const btn = $("#btn-tema");
  if (btn) {
    btn.textContent = escuro ? "☀️" : "🌙";
    const rotulo = escuro ? "Ativar modo claro" : "Ativar modo escuro";
    btn.title = rotulo;
    btn.setAttribute("aria-label", rotulo);
    btn.setAttribute("aria-pressed", String(escuro));
  }
}

function iniciarTema() {
  let salvo = null;
  try {
    salvo = localStorage.getItem(TEMA_KEY);
  } catch {}
  aplicarTema(salvo === "dark" || salvo === "light" ? salvo : null, false);
  const btn = $("#btn-tema");
  if (btn) {
    btn.addEventListener("click", () => {
      aplicarTema(temaEscuroAtivo() ? "light" : "dark", true);
      if (estado.prev) {
        graficoHoras(estado.prev.horas);
        renderDias();
      }
      if (estado.carregado.alertas && estado.alertas) renderAlertas();
    });
  }
}

/* ---------- início ---------- */
$$(".abas button").forEach((b) => b.addEventListener("click", () => abrirAba(b.dataset.aba)));
iniciarTema();
iniciarBusca();
const locUrl = lerLocalUrl();
if (locUrl) {
  trocarLocal(locUrl);
} else {
  tentarGeolocalizacao({ inicial: true });
}
window.addEventListener("hashchange", () => {
  if (!estado.loc) return;
  let a = location.hash.slice(1);
  if (a === "satelite" || a === "radar") a = "mapa";
  if (a === "imprensa") a = "regiao";
  if ($(`.abas button[data-aba="${a}"]`) && !$(`#aba-${a}`).classList.contains("ativa"))
    abrirAba(a);
});
