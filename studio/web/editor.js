"use strict";

const $ = id => document.getElementById(id);
const ICONS = {
  plus: "M12 5v14M5 12h14", more: "M5 12h.01M12 12h.01M19 12h.01",
  usb: "M12 3v18M8.5 6.5 12 3l3.5 3.5M12 15l5-5v-2M12 18l-5-5v-2M6 10h2v2H6zM16 6h2v2h-2z",
  keyboard: "M4 6h16v12H4zM7 10h.01M10 10h.01M14 10h.01M17 10h.01M7 14h.01M10 14h4M17 14h.01",
  zap: "m13 3-7 11h6l-1 7 7-11h-6l1-7Z",
  solid: "M5 5h14v14H5zM8 8h8v8H8z",
  contour: "M8 4H4v4m12-4h4v4M4 16v4h4m12-4v4h-4M8 12h8",
  wave: "M3 12c2.4 0 2.4-5 4.5-5s2.1 10 4.5 10 2.4-10 4.5-10 2.1 5 4.5 5",
  breath: "M3 15h3l2-3 3 6 3-12 3 9h4",
  ripple: "M12 12h.01M16.5 12a4.5 4.5 0 1 1-9 0 4.5 4.5 0 1 1 9 0M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0",
  bounce: "M8 8 4 12l4 4m8-8 4 4-4 4M4 12h16M12 7v10",
  press: "M12 3v5m0 8v5m9-9h-5m-8 0H3m12.5-3.5 2-2m-11 11 2-2m7 0 2 2m-11-11 2 2",
  frames: "M4 6h16v12H4zM8 6v12m8-12v12M4 10h4m8 0h4M4 14h4m8 0h4",
  play: "m8 5 11 7L8 19V5Z", pause: "M8 5v14m8-14v14",
  rewind: "M5 5v14M19 5 8 12l11 7V5Z",
  eye: "M3 12s3-5 9-5 9 5 9 5-3 5-9 5-9-5-9-5ZM14.5 12a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0Z",
  closed: "m4 4 16 16M9 7.5a9 9 0 0 1 3-.5c6 0 9 5 9 5a12 12 0 0 1-2.5 2.6M6 9a12 12 0 0 0-3 3s3 5 9 5c1 0 2-.1 3-.4",
  arrowUp: "m6 11 6-6 6 6m-6-6v14", arrowDown: "m6 13 6 6 6-6m-6 6V5",
  copy: "M9 9h10v10H9zM15 5H5v10", trash: "M4 7h16M6 7l1 12h10l1-12M9 7V4h6v3M10 10v5m4-5v5",
  grip: "M9 6h.01M15 6h.01M9 12h.01M15 12h.01M9 18h.01M15 18h.01",
  check: "m5 12 4 4L19 6", stop: "M7 7h10v10H7z",
};
const icon = name => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.55" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${ICONS[name] ?? ICONS.wave}"/></svg>`;
const escaped = value => String(value).replace(/[&<>"']/g, char => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[char]);
const TYPES = {
  solid: {name: "Фон", tone: "#B2BDE0", group: "Фоновые", color: "#FFFFFF"},
  contour: {name: "Бегущий контур", tone: "#7FE3CB", group: "Фоновые", color: "#00FF00"},
  wave: {name: "Волна", tone: "#7EAFF2", group: "Фоновые", color: "#0000FF"},
  breath: {name: "Дыхание", tone: "#CCA2EF", group: "Фоновые", color: "#FF00FF"},
  ripple: {name: "Рябь", tone: "#81CAFA", group: "По нажатию", color: "#00FFFF"},
  bounce: {name: "Горизонтальный отскок", tone: "#EFA2C9", group: "По нажатию", color: "#FF00FF"},
  press: {name: "Вспышка клавиши", tone: "#EACC9B", group: "По нажатию", color: "#FFFF00"},
  frames: {name: "Покадровый слой", tone: "#C0C5F4", group: "Ручная анимация", color: "#00FFFF"},
};
const SWATCHES = ["#FF0000","#FF8000","#FFFF00","#00FF00","#00FFFF","#0000FF","#FF00FF","#FFFFFF","#000000"];
const BLENDS = {normal:"Обычное",replace:"Перекрытие",add:"Сложение",screen:"Экран",max:"Максимум",min:"Минимум",multiply:"Умножение",subtract:"Вычитание",hue:"Оттенок",color:"Цвет"};
const SCOPES = {all:"Всё",keys:"Клавиши",edge:"Контур",pick:"Выбранные позиции",custom:"Своя область"};
const SOURCES = {all:"Все нажатия",keys:"Клавиши",pick:"Выбранные клавиши",custom:"Свои клавиши",audio:"Бас",system:"Системный флаг",none:"Отключён"};
const labels = {"(space)":"", "r_Shift":"Shift", "r_Ctrl":"Ctrl", "r_Alt":"Alt", "r_Win":"Win",
  "Print\nScreen":"PrtSc", "Scroll\nLock":"ScrLk", "Page\nUp":"PgUp", "Page\nDown":"PgDn",
  BackSpace:"Backspace", Calculator:"Calc", fn:"Fn"};
const id = () => crypto.randomUUID().replaceAll("-", "");
const decimal = (value, digits = 2) => Number(value).toFixed(digits).replace(".", ",");
const layerCount = value => {
  const last = value % 10, tens = value % 100;
  return `${value} ${tens >= 11 && tens <= 14 ? "слоёв" : last === 1 ? "слой" : last >= 2 && last <= 4 ? "слоя" : "слоёв"}`;
};

let token, scene, library = [], layout = [], keys = [], codeIndex = {};
let activeLayer = null, activeFrame = null, editMode = "", brush = "#00FFFF";
let position = 0, playing = true, loop = true, output = false, raw = false, status = "", usbDetail = "";
let previewColors = new Uint8Array(), dragLayer, paintedKey;
let saveTimer, noticeTimer, dirty = false, requests = Promise.resolve(), dragSeek = false, seekTimer;

function alertText(value, error = false) {
  clearTimeout(noticeTimer);
  $("notice").textContent = value;
  $("notice").classList.toggle("error", error);
  $("notice").hidden = false;
  noticeTimer = setTimeout(() => { $("notice").hidden = true; }, error ? 5200 : 2500);
}

async function post(path, data) {
  const response = await fetch("/api/" + path, {
    method: "POST", headers: {"Content-Type":"application/json", "X-KD98-Token":token}, body: JSON.stringify(data),
  });
  const answer = await response.json();
  if (!response.ok) throw new Error(answer.error);
  return answer;
}

function safely(operation) {
  Promise.resolve().then(operation).catch(error => alertText(error.message, true));
}

function save() {
  clearTimeout(saveTimer);
  if (!dirty) return requests;
  dirty = false;
  const snapshot = structuredClone(scene);
  requests = requests.catch(() => {}).then(() => post("scene", snapshot)).then(data => {
    library = data.library;
    renderLibrary();
    if (!dirty) $("save-state").textContent = "Сохранено";
  }).catch(error => {
    dirty = true;
    $("save-state").textContent = "Не сохранено";
    throw error;
  });
  return requests;
}

function change() {
  recordHistory();
  dirty = true;
  $("save-state").textContent = "Сохраняю…";
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => safely(save), 100);
}

function loadScene(data) {
  scene = data.scene;
  library = data.library;
  syncUsbFps(data.usbFps);
  playing = data.playing;
  loop = data.loop;
  position = 0;
  resetHistory();
  activeLayer = scene.layers.find(layer => layer.kind === "contour")?.id ?? scene.layers.at(-1)?.id ?? null;
  activeFrame = null;
  editMode = "";
  $("scene-name").value = scene.name;
  $("color-mode").value = scene.colorMode ?? "exact";
  $("duration").value = scene.duration / 1000;
  $("loop").checked = loop;
  renderLibrary(); renderLayers(); renderProperties(); renderTimeline(); refreshEditMode(); applyPaletteMode();
}

function applyPaletteMode() {
  $("keyboard").classList.toggle("exact", scene.colorMode !== "smooth");
}

function makeLayer(kind) {
  const info = TYPES[kind];
  return {id:id(), kind, name:info.name, on:true, opacity:100,
    blend:"normal", scope:"all", targets:[], trigger:"all", sources:[],
    color:info.color, color2:kind === "breath" ? "#000000" : "#0000FF", rainbow:kind === "contour",
    speed:1, width:kind === "contour" ? 2.2 : 1.1, life:850, interpolation:"smooth",
    frames:kind === "frames" ? [{at:0, colors:{}}] : [],
    ...(info.clock ? {clock:info.clock,cycles:1,period_ms:scene?.duration??4000} : {}),
    ...(kind==="group" ? {children:[]} : {}),
    ...(kind==="custom_shader" ? {shader:"(wave(x-t), 0, wave(y+t), 1)"} : {})};
}

function renderLibrary() {
  const scroll = $("scenes").scrollTop;
  const tones = [["#8ce8cd","#56b8ef","#b688f5"], ["#829bf5","#a0a8ef","#4cc8e5"], ["#ecb179","#ff845c","#b87baf"]];
  const query = $("scene-filter").value.trim().toLocaleLowerCase();
  const group = document.querySelector("#scene-groups [aria-pressed=true]")?.dataset.group;
  const favorites = $("favorite-filter").getAttribute("aria-pressed")==="true";
  $("favorite-scene").textContent = scene?.favorite ? "Убрать из избранного" : "Добавить в избранное";
  $("scenes").innerHTML = library.filter(entry => (!group || entry.tags.includes(group)) && (!favorites || entry.favorite) &&
    [entry.name,...entry.tags].join(" ").toLocaleLowerCase().includes(query)).map((entry, index) => {
    const colors = entry.palette.length ? entry.palette : tones[index % tones.length];
    return `<button class="scene-button ${entry.id === scene?.id ? "active" : ""}" data-scene="${entry.id}"
      ${entry.id === scene?.id ? 'aria-current="true"' : ""}>
      <span class="scene-chip" aria-hidden="true">${colors.map(color => `<i style="--tone:${color}"></i>`).join("")}</span>
      <span><strong>${entry.favorite ? "★ " : ""}${escaped(entry.name)}</strong><small>${entry.tags.length ? escaped(entry.tags.join(" · ")) : layerCount(entry.layers)}</small></span>
    </button>`;
  }).join("");
  $("scenes").scrollTop = scroll;
}

function buildEffectMenu() {
  const search = $("effect-filter").value.trim().toLocaleLowerCase();
  const entries = Object.entries(TYPES).filter(([kind,type]) =>
    (kind+" "+type.name+" "+type.group).toLocaleLowerCase().includes(search));
  const groups = [...new Set(entries.map(([,type]) => type.group))];
  $("effects").innerHTML = groups.map(group => `<section class="effect-group"><h3>${group}</h3>${entries
    .filter(([,type]) => type.group === group)
    .map(([kind,type]) => `<button class="effect-menu-button" style="--tone:${type.tone}" data-add="${kind}">${icon(kind)}
      ${type.name}<span class="add-mark" aria-hidden="true">+</span></button>`).join("")}</section>`).join("");
  $("add-layer-menu").innerHTML = entries.map(([kind,type]) =>
    `<button data-add="${kind}"><span style="color:${type.tone}">${icon(kind)}</span>${type.name}</button>`).join("");
}

const selected = () => layerEntry(activeLayer)?.layer;
const currentFrame = () => selected()?.frames.find(frame => frame.at === activeFrame);
const isReactive = layer => TYPES[layer.kind].group === "По нажатию";

function chooseLayer(layerId, repaint = true) {
  if (layerId !== activeLayer) {
    activeLayer = layerId;
    editMode = "";
    activeFrame = selected()?.frames[0]?.at ?? null;
  }
  renderLayers(); renderProperties(); if (repaint) renderTimeline();
  refreshEditMode();
}

function addLayer(kind) {
  if (flattenLayers().length >= 32) return alertText("В сцене уже 32 слоя.", true);
  const layer = makeLayer(kind);
  const parent = selected();
  if (parent?.kind==="group" && layerEntry(parent.id).depth>=5) return alertText("Достигнут предел вложенности.",true);
  (parent?.kind==="group" && !parent.locked ? parent.children : scene.layers).push(layer);
  chooseLayer(layer.id);
  if (kind === "frames") selectFrame(0, true);
  change();
}

function renderLayers() {
  $("layers").innerHTML = scene.layers.length ? flattenLayers().map(({layer,depth}) => {
    const type = TYPES[layer.kind];
    return `<div class="layer-row ${layer.id === activeLayer ? "selected" : ""} ${layer.on ? "" : "off"}"
      style="--tone:${type.tone};--indent:${depth};--swatch:${layer.color}" data-layer="${layer.id}">
      <span class="layer-grip" draggable="true" data-drag="${layer.id}" title="Перетащить слой">${icon("grip")}</span>
      <span class="layer-kind" aria-hidden="true">${icon(layer.kind)}</span>
      <button class="layer-name" data-select-layer="${layer.id}" title="${escaped(layer.name)}">${escaped(layer.name)}${layer.mask ? " ◇" : ""}</button>
      <button class="layer-mini ${layer.solo ? "active" : ""}" data-solo="${layer.id}" title="Соло">S</button>
      <button class="layer-mini ${layer.locked ? "active" : ""}" data-lock="${layer.id}" title="Ключ редактирования">${layer.locked ? "▣" : "□"}</button>
      <button class="icon-button subtle" data-visible="${layer.id}" aria-pressed="${layer.on}"
        aria-label="${layer.on ? "Выключить" : "Включить"} слой ${escaped(layer.name)}" title="${layer.on ? "Выключить" : "Включить"}">${icon(layer.on ? "eye" : "closed")}</button>
    </div>`;
  }).join("") : '<p class="empty-layers">Добавь первый эффект.</p>';
  const entry = layerEntry(activeLayer), index = entry?.siblings.indexOf(entry.layer) ?? -1;
  for (const button of $("layer-actions").querySelectorAll("button")) {
    const action = button.dataset.layerAction;
    button.disabled = index < 0 || action === "up" && index === entry.siblings.length - 1 ||
      action === "down" && index === 0 || action === "duplicate" && flattenLayers().length >= 32 || selected()?.locked;
  }
}

const options = (table, current) => Object.entries(table).map(([key,title]) =>
  `<option value="${key}" ${key === current ? "selected" : ""}>${title}</option>`).join("");
const selection = (title, field, table, current) =>
  `<label class="field"><span>${title}</span><select data-field="${field}">${options(table,current)}</select></label>`;
const fieldText = (title, field, value) =>
  `<label class="field"><span>${title}</span><input type="text" data-field="${field}" value="${escaped(value)}" maxlength="65"></label>`;
const range = (title, field, value, low, high, step, unit) =>
  `<label class="field"><span>${title}<output data-unit="${unit}">${value}${unit}</output></span>
  <input type="range" data-range="${field}" value="${value}" min="${low}" max="${high}" step="${step}"
  style="--fill:${(value-low)/(high-low)*100}%"></label>`;
const colorField = (title, field, value) =>
  `<label class="field"><span>${title}</span><span class="color-input">
  <input data-color="${field}" type="color" aria-label="${title}" value="${value.toLowerCase()}">
  <input data-hex="${field}" type="text" aria-label="${title}, HEX" value="${escaped(value)}" maxlength="7"></span></label>`;

function renderProperties() {
  const layer = selected();
  if (!layer) { $("properties").innerHTML = ""; return; }
  const type = TYPES[layer.kind];
  const reactive = isReactive(layer);
  const precise = scene.colorMode !== "smooth";
  let extras = "";
  if (layer.kind === "frames") {
    const frame = currentFrame();
    extras = `<div class="frame-tools"><h3>Ключевые кадры</h3>
      <div class="frame-buttons">${layer.frames.map(frame => `<button class="button ${frame.at === activeFrame ? "active" : ""}"
        data-frame="${frame.at}">${decimal(frame.at / 1000)} с</button>`).join("")}</div>
      <div class="selection-tools"><button class="button" data-frame-action="new">+ Кадр</button>
        <button class="button" data-frame-action="copy" ${frame ? "" : "disabled"}>Копия</button>
        <button class="button" data-frame-action="delete" ${frame ? "" : "disabled"}>Удалить</button></div>
      ${precise ? "" : selection("Переход", "interpolation", {smooth:"Плавно",hold:"Ступень"}, layer.interpolation)}
      ${frame ? `<label class="field"><span>Время кадра, с</span><input type="number" min="0" max="${(scene.duration-1)/1000}"
        step=".025" value="${frame.at/1000}" data-frame-time></label>
        ${colorField("Кисть","brush",brush)}
        <div class="palette">${SWATCHES.map(swatch => `<button data-palette="${swatch}" style="--swatch:${swatch}" aria-label="${swatch}" title="${swatch}"></button>`).join("")}</div>
        <div class="selection-tools"><button class="button ${editMode === "paint" ? "active" : ""}" data-edit="paint">Кисть</button>
          <button class="button ${editMode === "erase" ? "active" : ""}" data-edit="erase">Ластик</button>
          <button class="button" data-frame-action="fill">Залить</button>
          <button class="button" data-frame-action="clear">Очистить</button></div>` : ""}</div>`;
  } else if (!layer.kind.startsWith("adj_") && layer.kind!=="group") {
    extras = !["solid","press","media_gif","screen_ambilight","custom_shader"].includes(layer.kind)
      ? `<div class="cols2">${colorField("Цвет A","color",layer.color)}${colorField("Цвет B","color2",layer.color2)}</div>`
      : colorField("Цвет","color",layer.color);
    if (layer.kind === "contour") {
      extras += `<label class="toggle-label"><input type="checkbox" data-check="rainbow" ${layer.rainbow ? "checked" : ""}>
        <span class="switch"></span>Бегущий спектр</label>`;
    }
    if (layer.kind !== "solid" && layer.kind !== "press" && ((layer.clock??type.clock)!=="scene" || layer.kind==="strobe"))
      extras += range("Скорость","speed",layer.speed,0.15,3,0.05,"×");
    if (!["solid","press","media_gif","screen_ambilight","custom_shader"].includes(layer.kind)) extras += range("Ширина","width",layer.width,.35,4,.05,"");
    if (reactive) {
      extras += range(precise ? "Длительность" : "Затухание","life",layer.life,150,3000,25," мс");
      extras += selection("Клавиша-триггер","trigger",SOURCES,layer.trigger);
      if (["pick","custom"].includes(layer.trigger)) {
        extras += `<div class="selection-tools"><button class="button ${editMode === "sources" ? "active" : ""}"
          data-edit="sources">Выбрать триггеры · ${layer.sources.length}</button></div>`;
      }
    }
  }
  $("properties").innerHTML = `<div class="property-title" style="--tone:${type.tone}">${icon(layer.kind)}<h2>${type.name}</h2></div>
    ${fieldText("Название слоя","name",layer.name)}
    ${range(layer.blend==="replace"?"Яркость слоя":"Непрозрачность","opacity",layer.opacity,0,100,1,"%") +
        `<div class="cols2">${selection("Смешивание","blend",BLENDS,layer.blend)}${selection("Область","scope",SCOPES,layer.scope)}</div>`}
    ${layer.blend==="replace"?'<small class="pro-hint">Размести эффект выше фона. Активные клавиши принимают цвет эффекта, а остальные показывают фон.</small>':""}
    ${["pick","custom"].includes(layer.scope) ? `<div class="selection-tools"><button class="button ${editMode === "targets" ? "active" : ""}"
      data-edit="targets">Выбрать область · ${layer.targets.length}</button></div>` : ""}
    ${extras}${proProperties(layer)}`;
  if (layer.locked) $("properties").querySelectorAll("input,select,textarea,button").forEach(item=>item.disabled=true);
}

function renderTimeline() {
  const duration = scene.duration;
  const tickCount = duration < 2000 ? 4 : 8;
  const playline = `<span class="playline" style="left:${Math.min(position / duration * 100, 100)}%"></span>`;
  const marks = Array.from({length:tickCount + 1}, (_,index) =>
    `<span class="ruler-mark ${index === tickCount ? "end" : ""}" style="left:${index / tickCount * 100}%">
      ${decimal(index * duration / tickCount / 1000, duration < 2000 ? 2 : 1)}${index === tickCount ? " с" : ""}
    </span>`).join("");
  const rows = flattenLayers().map(({layer}) => {
    const type = TYPES[layer.kind];
    const block = layer.kind === "frames" ? layer.frames.map(frame =>
      `<button class="track-marker ${layer.id === activeLayer && frame.at === activeFrame ? "active" : ""}"
        style="left:${frame.at/duration*100}%" data-track-frame="${frame.at}" data-track-layer="${layer.id}"
        aria-label="Кадр ${decimal(frame.at / 1000)} с"></button>`).join("")
      : `<span class="track-block ${isReactive(layer) ? "reactive" : ""} ${layer.on ? "" : "disabled"}">
        ${isReactive(layer) ? "По нажатию" : type.name}</span>`;
    return `<div class="track-row ${layer.id === activeLayer ? "selected" : ""}" style="--tone:${type.tone}">
      <button class="track-label" data-select-layer="${layer.id}" title="${escaped(layer.name)}"><i></i>${escaped(layer.name)}</button>
      <div class="track-surface" data-seek>${block}${playline}</div>
    </div>`;
  }).join("");
  $("tracks").innerHTML = `<div class="ruler"><span class="ruler-label">Слои</span><div class="ruler-surface" data-seek>${marks}${playline}</div></div>
    ${rows || '<div class="empty-tracks">Здесь появятся слои сцены</div>'}`;
  const frameCount = flattenLayers().reduce((total, {layer}) => total + layer.frames.length, 0);
  $("timeline-detail").textContent = frameCount ? `${frameCount} кадр.` : layerCount(scene.layers.length);
  paintClock();
}

function paintClock() {
  const current = `${decimal(position / 1000)} <span>/ ${decimal(scene.duration / 1000)} с</span>`;
  if ($("timecode").innerHTML !== current) $("timecode").innerHTML = current;
  const percent = `${Math.min(position / scene.duration * 100, 100)}%`;
  for (const line of $("tracks").getElementsByClassName("playline")) line.style.left = percent;
  const symbol = playing ? "pause" : "play";
  if ($("play").dataset.icon !== symbol) {
    $("play").dataset.icon = symbol;
    $("play").innerHTML = icon(symbol);
    $("play").setAttribute("aria-label", playing ? "Пауза" : "Воспроизвести");
  }
}

function setPosition(value) {
  position = Math.max(0, Math.min(scene.duration, value));
  playing = false;
  paintClock();
  clearTimeout(seekTimer);
  const at = position;
  const scheduled = setTimeout(() => safely(async () => {
    try { await post("transport",{at, play:false}); }
    finally { if (seekTimer === scheduled) seekTimer = undefined; }
  }), 35);
  seekTimer = scheduled;
}

function buildKeyboard() {
  $("keyboard").replaceChildren();
  const width = Math.max(...layout.map(key => key.x + key.w)) + 24;
  const height = Math.max(...layout.map(key => key.y + key.h)) + 24;
  $("keyboard").style.aspectRatio = width + " / " + height;
  keys = layout.map((item,index) => {
    const key = document.createElement("button");
    key.type = "button";
    key.className = "key";
    key.dataset.key = index;
    key.textContent = labels[item.label] ?? item.label;
    if (item.w <= 30 && key.textContent.length >= 4) key.classList.add("compact-label");
    key.setAttribute("aria-label", item.label === "(space)" ? "Пробел" : (item.code.startsWith("Numpad") ? "Цифровой блок " : "") + item.label.replaceAll("\n"," "));
    key.style.left = ((12 + item.x) * 100 / width) + "%";
    key.style.top = ((12 + item.y) * 100 / height) + "%";
    key.style.width = (item.w * 100 / width) + "%";
    key.style.height = (item.h * 100 / height) + "%";
    $("keyboard").append(key);
    codeIndex[item.code] = index;
    return key;
  });
}

function paintKeyboard(data) {
  const bytes = Uint8Array.from(atob(data), char => char.charCodeAt(0));
  keys.forEach((key,index) => {
    const offset = index * 3;
    const red = bytes[offset], green = bytes[offset+1], blue = bytes[offset+2];
    if (previewColors[offset] === red && previewColors[offset+1] === green && previewColors[offset+2] === blue) return;
    const parts = [red,green,blue];
    const channel = (factor,lift) => `rgb(${parts.map((value,i) => Math.min(255,Math.round(value*factor+lift+[0,5,10][i]))).join(",")})`;
    key.style.setProperty("--rgb", `rgb(${parts.join(",")})`);
    const [r,g,b] = parts.map(value => value <= 10.31475 ? value / 3294.6 : ((value / 255 + .055) / 1.055) ** 2.4);
    key.style.setProperty("--contrast-ink", r*.2126 + g*.7152 + b*.0722 > .179 ? "#080C12" : "#F5F8FB");
    key.style.setProperty("--cap", channel(.73,31));
    key.style.setProperty("--bottom", channel(.58,24));
    key.style.setProperty("--led", channel(.97,27));
    key.style.setProperty("--led-top", channel(1.03,43));
    key.style.setProperty("--glow", `rgba(${parts.join(",")},${(.14 + .35 * (Math.max(...parts) / 255)).toFixed(2)})`);
    const luminance = red * .2126 + green * .7152 + blue * .0722;
    key.style.setProperty("--key-ink", luminance > 180 ? "#0a1520" : "#eff5fb");
  });
  previewColors = bytes;
}

function refreshEditMode() {
  const titles = {
    targets:"Нажимай клавиши, чтобы изменить область действия слоя",
    sources:"Отметь клавиши, которые будут запускать этот эффект",
    paint:"Кликни или проведи по клавишам, чтобы покрасить кадр",
    erase:"Кликни или проведи по клавишам, чтобы удалить цвет",
    rectangle:"Обведи нужную область рамкой",
    lasso:"Обведи нужную область лассо",
    eyedrop:"Выбери клавишу. Shift + Пипетка берёт цвет с экрана.",
  };
  $("keyboard-hint").textContent = titles[editMode] ?? "Нажми клавишу для проверки отклика";
  $("finish-edit").hidden = !editMode;
  $("sample-key").disabled = Boolean(editMode);
  const layer = selected();
  const set = editMode === "targets" ? layer?.targets : editMode === "sources" ? layer?.sources : null;
  keys.forEach((key,index) => key.classList.toggle("picked", set?.includes(index) ?? false));
}

function keyAction(index, eraseSelection=false, held=false) {
  if (editMode==="eyedrop") return pickKeyColor(index);
  const layer = selected();
  if (editMode && layer?.locked) return;
  if (editMode === "targets" || editMode === "sources") {
    if (editMode==="sources" && index>=layout.length) return;
    const list = layer[editMode];
    const current = list.indexOf(index);
    if (eraseSelection && current >=0) list.splice(current,1);
    if (!eraseSelection && current <0) list.push(index);
    change(); refreshEditMode(); renderProperties();
  } else if (editMode === "paint" || editMode === "erase") {
    const frame = currentFrame();
    if (!frame) return;
    if (editMode === "paint") frame.colors[index] = brush; else delete frame.colors[index];
    change();
  } else {
    keys[index].classList.add("pressed");
    setTimeout(() => keys[index]?.classList.remove("pressed"), 140);
    safely(() => post("press", {key:index,held}));
  }
}

function selectFrame(at, edit = false) {
  activeFrame = at;
  if (edit) editMode = "paint";
  setPosition(at);
  renderProperties(); renderTimeline(); refreshEditMode();
}

function frameAction(action) {
  const layer = selected(), frame = currentFrame();
  if (action === "new" || action === "copy") {
    if (layer.frames.length >= 120) return alertText("В слое уже 120 кадров.", true);
    const initial = Math.min(scene.duration-1, Math.round(position/25)*25);
    let at = initial;
    while (layer.frames.some(item => item.at === at)) at = (at + 1) % scene.duration;
    layer.frames.push({at, colors:action === "copy" ? structuredClone(frame.colors) : {}});
    layer.frames.sort((a,b) => a.at-b.at);
    change(); selectFrame(at,true);
  } else if (frame) {
    if (action === "delete") {
      layer.frames = layer.frames.filter(item => item !== frame);
      activeFrame = layer.frames.at(-1)?.at ?? null;
      if (activeFrame === null) editMode = "";
      else setPosition(activeFrame);
    } else if (action === "clear") {
      frame.colors = {};
    } else if (action === "fill") {
      const selectedKeys = layer.scope === "pick" ? layer.targets : keys.map((_,index) => index);
      selectedKeys.forEach(key => { frame.colors[key] = brush; });
    }
    change(); renderProperties(); renderTimeline(); refreshEditMode();
  }
}

function layerAction(action) {
  const entry = layerEntry(activeLayer);
  if (!entry || entry.layer.locked) return;
  const {layer,siblings} = entry, index = siblings.indexOf(layer);
  if (action === "up" || action === "down") {
    const next = index + (action === "up" ? 1 : -1);
    if (next < 0 || next >= siblings.length) return;
    [siblings[index],siblings[next]] = [siblings[next],siblings[index]];
  } else if (action === "duplicate") {
    if (flattenLayers().length + flattenLayers([layer]).length > 32) return;
    const clone = copyLayer(layer);
    siblings.splice(index+1,0,clone);
    chooseLayer(clone.id);
  } else if (action === "remove") {
    const removed = new Set(flattenLayers([layer]).map(item=>item.layer.id));
    siblings.splice(index,1);
    for (const {layer:other} of flattenLayers()) if (removed.has(other.mask?.layer_id)) delete other.mask;
    chooseLayer(siblings[Math.min(index,siblings.length-1)]?.id ?? null);
  }
  change(); renderLayers(); renderTimeline();
}

function updateUSB(frame) {
  output = frame.output;
  raw = frame.raw;
  if (status === frame.usb && usbDetail === frame.detail && $("usb-button").dataset.output === String(output)) return;
  status = frame.usb;
  usbDetail = frame.detail;
  const stateLabels = {idle:"Предпросмотр", connecting:"Подключение…", live:"RGB на KD98", retry:"Повтор USB…"};
  $("usb-state").className = "usb-state " + status;
  $("usb-state").lastElementChild.textContent = stateLabels[status];
  $("usb-state").title = frame.detail || stateLabels[status];
  $("usb-button").innerHTML = icon(output ? "stop" : "usb") + (output ? "Остановить USB" : "На клавиатуру");
  $("usb-button").classList.toggle("streaming",output);
  $("usb-button").dataset.output = String(output);
  if (frame.detail) alertText(frame.detail, status === "retry");
}

let reconnect = null;

function startPreview() {
  const channel = new EventSource("/api/events?token=" + encodeURIComponent(token));
  channel.onmessage = event => {
    const frame = JSON.parse(event.data);
    document.querySelector('[data-action="tray"]').hidden = !frame.tray;
    updateUSB(frame);
    proSnapshot(frame);
    if (scene.id !== frame.scene) return;
    if (!dragSeek && !seekTimer) {
      position = frame.at;
      playing = frame.play;
      paintClock();
    }
    paintKeyboard(frame.rgb);
  };
  channel.onerror = () => {
    $("usb-state").lastElementChild.textContent = "Связь с Studio потеряна";
    // A restarted Studio issues a new token and rejects the old stream for good.
    if (channel.readyState !== EventSource.CLOSED || reconnect) return;
    reconnect = setInterval(async () => {
      try {
        const answer = await fetch("/api/state");
        if (!answer.ok) return;
        clearInterval(reconnect);
        reconnect = null;
        if ((await answer.json()).token !== token) location.reload();
        else startPreview();
      } catch {}
    }, 2000);
  };
  return channel;
}

function closeMenus() {
  document.querySelectorAll("details.menu[open]").forEach(menu => { menu.open = false; });
}

async function action(name) {
  closeMenus();
  if (name === "import") return $("scene-file").click();
  if (name === "pack-import") return $("pack-file").click();
  if (name === "pack-export") {
    await save();
    const link=document.createElement("a");
    link.href="/api/pack?token="+encodeURIComponent(token);
    link.download="KD98-Studio.rgbpack";
    link.click();
    return;
  }
  if (name === "template") {
    const download = document.createElement("a");
    download.href = "/api/template";
    download.download = "KD98-Studio-effect-template.json";
    download.click();
    return;
  }
  if (name === "export") {
    const payload = {format:"kd98-studio.scene",version:3,...scene};
    const url = URL.createObjectURL(new Blob([JSON.stringify(payload,null,2)],{type:"application/json"}));
    const link = document.createElement("a");
    link.href = url; link.download = scene.name.replace(/[<>:"/\\|?*]/g,"_")+".json";
    link.click(); URL.revokeObjectURL(url);
    return;
  }
  await save();
  if (name === "clone-scene") {
    loadScene(await post("scene",{...structuredClone(scene),id:id(),name:(scene.name+" · копия").slice(0,65)}));
  } else if (name === "delete-scene") {
    if (library.length < 2) return alertText("В библиотеке должна остаться хотя бы одна сцена.", true);
    if (confirm(`Удалить сцену «${scene.name}»?`)) loadScene(await post("delete",{id:scene.id}));
  } else if (name === "quit") {
    await post("quit",{});
    window.close();
    document.querySelector("main").textContent = "KD98 Studio завершён. Окно можно закрыть.";
  } else if (name === "tray") {
    const title = document.title;
    const marker = "KD98 Studio " + id();
    document.title = marker;
    try { await post("tray",{marker}); }
    finally { document.title = title; }
  }
}

function startHandlers() {
  document.addEventListener("click", event => {
    const button = event.target.closest("button");
    if (button?.dataset.add) { addLayer(button.dataset.add); closeMenus(); }
    if (button?.dataset.action) safely(() => action(button.dataset.action));
    if (button?.dataset.scene && button.dataset.scene !== scene.id) {
      safely(async () => { await save(); loadScene(await post("select",{id:button.dataset.scene})); });
    }
    if (button?.dataset.selectLayer) chooseLayer(button.dataset.selectLayer);
    if (button?.dataset.visible) {
      const layer = layerEntry(button.dataset.visible).layer;
      if (layer.locked) return;
      layer.on = !layer.on;
      change(); renderLayers(); renderTimeline();
    }
    if (button?.dataset.layerAction) layerAction(button.dataset.layerAction);
    if (button?.dataset.trackFrame != null) {
      chooseLayer(button.dataset.trackLayer, false);
      selectFrame(Number(button.dataset.trackFrame));
    }
    if (!event.target.closest(".menu")) closeMenus();
  });

  $("new-scene").onclick = () => safely(async () => {
    await save();
    loadScene(await post("scene",{id:id(),name:"Новая сцена",duration:4000,colorMode:"exact",layers:[makeLayer("solid")]}));
    $("scene-name").select();
  });
  $("scene-name").addEventListener("change", event => {
    scene.name = event.target.value.trim() || "Без названия";
    event.target.value = scene.name;
    change();
  });
  $("color-mode").addEventListener("change", event => {
    scene.colorMode = event.target.value;
    change(); renderProperties(); applyPaletteMode();
  });
  $("duration").addEventListener("change", event => {
    const next = Math.max(500,Math.min(60000,Math.round((Number(event.target.value) || 4)*1000)));
    const old = scene.duration;
    const selectedFrame = selected()?.frames?.find(frame=>frame.at===activeFrame);
    scene.duration = next;
    event.target.value = next/1000;
    for (const {layer} of flattenLayers()) {
      let previous = -1;
      layer.frames.forEach((frame,i)=>{
        frame.at = Math.max(previous+1,Math.min(next-layer.frames.length+i,Math.round(frame.at*next/old)));
        previous = frame.at;
      });
    }
    if (selectedFrame) activeFrame = selectedFrame.at;
    change(); renderProperties(); renderTimeline();
  });
  $("scene-file").onchange = event => safely(async () => {
    const file = event.target.files[0];
    event.target.value = "";
    if (!file) return;
    if (file.size > 8_000_000) throw new Error("Файл сцены слишком велик.");
    const imported = JSON.parse(await file.text());
    if (!imported || !Array.isArray(imported.layers)) throw new Error("В файле сцены отсутствуют слои.");
    await save();
    loadScene(await post("import",imported));
    alertText("Сцена импортирована");
  });
  $("sample-key").onclick = () => keyAction(codeIndex.KeyG);
  $("finish-edit").onclick = () => { editMode = ""; refreshEditMode(); renderProperties(); };
  $("play").onclick = () => safely(async () => {
    await save();
    await post("transport",{play:!playing});
  });
  $("restart").onclick = () => safely(() => post("transport",{at:0}));
  $("loop").onchange = event => safely(() => post("transport",{loop:event.target.checked}));
  $("usb-button").onclick = () => safely(async () => {
    await save();
    await post("usb",{on:!output});
  });

  $("properties").addEventListener("input", event => {
    const input = event.target, layer = selected();
    if (input.dataset.range) {
      layer[input.dataset.range] = Number(input.value);
      const outputField = input.parentNode.querySelector("output");
      outputField.textContent = input.value + outputField.dataset.unit;
      input.style.setProperty("--fill", (Number(input.value)-Number(input.min))/(Number(input.max)-Number(input.min))*100+"%");
      change();
    }
    if (input.dataset.color) {
      const field = input.dataset.color, value = input.value.toUpperCase();
      if (field === "brush") brush = value; else { layer[field] = value; change(); }
      input.parentNode.querySelector("[data-hex]").value = value;
    }
  });
  $("properties").addEventListener("change", event => {
    const input = event.target, layer = selected(), field = input.dataset.field;
    if (input.hasAttribute("data-period-seconds")) {
      layer.period_ms=Math.max(250,Math.min(600000,Math.round(Number(input.value)*1000)||4000));
      change(); renderProperties(); return;
    }
    if (field) {
      layer[field] = input.value;
      if (field === "name") {
        layer.name = input.value.trim() || TYPES[layer.kind].name;
        renderLayers(); renderTimeline();
      }
      if (field === "clock" || field === "blend") renderProperties();
      if (field === "scope" || field === "trigger") {
        editMode = ["pick","custom"].includes(input.value) ? (field === "scope" ? "targets" : "sources") : "";
        renderProperties(); refreshEditMode();
      }
      change();
    }
    if (input.dataset.check) { layer[input.dataset.check] = input.checked; change(); if(input.dataset.check==="loop") renderProperties(); }
    if (input.dataset.hex) {
      const value = input.value.trim().toUpperCase(), key = input.dataset.hex;
      if (!/^#[0-9A-F]{6}$/.test(value)) return alertText("Цвет нужен в формате #RRGGBB.", true);
      if (key === "brush") brush = value; else { layer[key] = value; change(); }
      input.parentNode.querySelector("[data-color]").value = value;
    }
    if (input.hasAttribute("data-frame-time")) {
      const at = Math.min(scene.duration-1,Math.max(0,Math.round((Number(input.value)||0)*1000)));
      if (layer.frames.some(frame => frame.at === at && frame.at !== activeFrame)) {
        renderProperties(); return alertText("В этот момент уже есть кадр.", true);
      }
      currentFrame().at = at;
      layer.frames.sort((a,b) => a.at-b.at);
      change(); selectFrame(at);
    }
  });
  $("properties").addEventListener("click", event => {
    const button = event.target.closest("button");
    if (!button) return;
    if (button.dataset.edit) {
      editMode = editMode === button.dataset.edit ? "" : button.dataset.edit;
      refreshEditMode(); renderProperties();
    }
    if (button.dataset.frame != null) selectFrame(Number(button.dataset.frame));
    if (button.dataset.frameAction) frameAction(button.dataset.frameAction);
    if (button.dataset.palette) { brush = button.dataset.palette; editMode = "paint"; refreshEditMode(); renderProperties(); }
  });

  $("layers").addEventListener("dragstart", event => {
    dragLayer = event.target.closest("[data-drag]")?.dataset.drag;
    if (!dragLayer) return;
    event.dataTransfer.setData("text/plain", dragLayer);
    event.dataTransfer.effectAllowed = "move";
  });
  $("layers").addEventListener("dragover", event => {
    const over = event.target.closest("[data-layer]");
    if (!dragLayer || !over || over.dataset.layer === dragLayer) return;
    event.preventDefault();
    $("layers").querySelector(".drag-over")?.classList.remove("drag-over");
    over.classList.add("drag-over");
  });
  $("layers").addEventListener("dragend", () => {
    dragLayer = null;
    $("layers").querySelector(".drag-over")?.classList.remove("drag-over");
  });
  $("layers").addEventListener("drop", event => {
    const over = event.target.closest("[data-layer]")?.dataset.layer;
    if (!dragLayer || !over || dragLayer === over) return;
    event.preventDefault();
    moveLayer(dragLayer,over,event.shiftKey || layerEntry(over)?.layer.kind==="group");
    dragLayer = null;
    change(); renderLayers(); renderTimeline();
  });

  $("tracks").addEventListener("pointerdown", event => {
    const surface = event.target.closest("[data-seek]");
    if (!surface || event.target.closest("[data-track-frame]")) return;
    dragSeek = true;
    surface.setPointerCapture(event.pointerId);
    movePlayhead(event,surface);
  });
  $("tracks").addEventListener("pointermove", event => {
    if (dragSeek) movePlayhead(event,event.target.closest("[data-seek]"));
  });
  document.addEventListener("pointerup", () => { dragSeek = false; paintedKey = undefined; });
  $("keyboard").addEventListener("contextmenu", event => {
    if (["targets","sources"].includes(editMode)) event.preventDefault();
  });
  $("keyboard").addEventListener("pointerdown", event => {
    const key = event.target.closest("[data-key]");
    if (!key || event.button > 2 || (event.button===2 && !["targets","sources"].includes(editMode))) return;
    paintedKey = Number(key.dataset.key);
    if (["rectangle","lasso"].includes(editMode)) return;
    if (!editMode && event.button===0) holdPointerKey(paintedKey);
    else keyAction(paintedKey,event.button===2);
  });
  $("keyboard").addEventListener("pointerover", event => {
    if (!(event.buttons & 3) || ["rectangle","lasso","eyedrop"].includes(editMode)) return;
    const index = Number(event.target.closest("[data-key]")?.dataset.key);
    if (Number.isInteger(index) && index !== paintedKey) {
      paintedKey=index;
      if (!editMode && (event.buttons&1)) holdPointerKey(index);
      else keyAction(index,Boolean(event.buttons&2));
    }
  });
  $("keyboard").addEventListener("click", event => {
    if (event.detail === 0 && event.target.closest("[data-key]")) keyAction(Number(event.target.dataset.key));
  });
  document.addEventListener("keydown", event => {
    if (event.ctrlKey && event.code === "KeyS") { event.preventDefault(); safely(save); return; }
    if (event.code === "Escape" && editMode) { editMode = ""; refreshEditMode(); renderProperties(); return; }
    if (event.repeat || raw || event.ctrlKey || event.metaKey || event.altKey ||
      event.target.matches("input,select,textarea,[contenteditable]") ||
      (event.target.matches("button,summary") && ["Space","Enter"].includes(event.code))) return;
    const index = codeIndex[event.code];
    if (index != null && !editMode) safely(() => post("press",{key:index,held:true}));
  });
}

function movePlayhead(event,surface) {
  if (!surface) return;
  const bounds = surface.getBoundingClientRect();
  setPosition(Math.round((event.clientX-bounds.left)/bounds.width*scene.duration));
}

async function start() {
  const response = await fetch("/api/state");
  if (!response.ok) throw new Error("Не удалось открыть Studio.");
  const data = await response.json();
  token = data.token;
  layout = data.keys;
  initializePro(data);
  document.querySelectorAll("[data-icon]").forEach(element => element.insertAdjacentHTML("afterbegin",icon(element.dataset.icon)));
  $("scene-groups").onclick = event => {
    const target = event.target.closest("[data-group]");
    if (!target) return;
    for (const button of $("scene-groups").children) button.setAttribute("aria-pressed",button === target);
    renderLibrary();
    $("scenes").scrollTop = 0;
  };
  buildKeyboard(); buildEffectMenu();
  loadScene(data);
  startHandlers(); startProHandlers(); startPreview();
}

document.addEventListener("DOMContentLoaded",()=>safely(start),{once:true});
