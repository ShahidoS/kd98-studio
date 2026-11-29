"use strict";

const CURVES={linear:"Линейная", smooth:"Плавная", ease_in:"Ускорение", ease_out:"Замедление", elastic:"Упругая", step:"Ступень"};
const SPACES={oklch:"OKLCH",hsv:"HSV",rgb:"Линейный RGB"};
const MASKS={alpha:"Альфа",alpha_invert:"Инверсия альфы",luma:"Яркость",luma_invert:"Инверсия яркости"};
const GROUP_LABELS={all:"Всё",keys:"Клавиши",sides:"Боковины",side_left:"Левая",side_right:"Правая",
  wasd:"WASD",arrows:"Стрелки",f_row:"F-ряд",numbers:"Цифры",modifiers:"Модификаторы"};
const palettes=[["#FFFFFF","#00FFFF","#FF00FF"],["#0000FF","#00FFFF","#FFFFFF"],["#FF0000","#FF8000","#FFFF00"],
  ["#00FF00","#FFFF00","#FFFFFF"],["#FF00FF","#0000FF","#00FFFF"],["#FFFFFF","#FF0000","#0000FF"]];
let lights=[], coordinates=[], groups={}, bindingSources=[], bindingLimits={}, rules=[], conditions=[], gameToken="";
let undo=[], redo=[], initial=null, previous=null, replay=false, comparing=false, editRun=0, lastEditRun=0;
let heldPointer, selectShape, diagnostic={}, audioEnabled=false, mediaTarget, screenStream, loadingScene=false;
let galleryItem, galleryTimer, galleryAnimation;
const captures=new Map(), heldKeys=new Set();
const shaders=new Map();
let shaderSignals={}, sourceTimes={};
let edgeInfo, edgeColumn, edgePixels=new Set(), edgeDialog=false;

function initializePro(data) {
  lights=data.lights; groups=data.groups; coordinates=data.positions; bindingSources=data.bindings; bindingLimits=data.limits;
  rules=data.rules; conditions=data.conditions; gameToken=data.gameToken;
  edgeInfo=data.edge;
  for (const [kind,info] of Object.entries(data.catalog)) TYPES[kind]={...info,...TYPES[kind]};
  $("audio-meter").innerHTML="<i></i>".repeat(16);
}

function flattenLayers(siblings=scene.layers,depth=0) {
  return [...siblings].reverse().flatMap(layer=>[{layer,siblings,depth},...flattenLayers(layer.children??[],depth+1)]);
}

function layerEntry(layerId) {
  return layerId ? flattenLayers().find(item=>item.layer.id===layerId) : undefined;
}

function copyLayer(layer) {
  const clone=structuredClone(layer), ids=new Map();
  for (const {layer:item} of flattenLayers([clone])) { const next=id(); ids.set(item.id,next); item.id=next; }
  for (const {layer:item} of flattenLayers([clone])) if (ids.has(item.mask?.layer_id)) item.mask.layer_id=ids.get(item.mask.layer_id);
  clone.name=(clone.name+" · копия").slice(0,65);
  return clone;
}

function moveLayer(from,to,nest) {
  const source=layerEntry(from), target=layerEntry(to);
  if (!source||!target||source.layer.locked||target.layer.locked||
      flattenLayers([source.layer]).some(item=>item.layer.id===to)) return;
  const inside=nest&&target.layer.kind==="group";
  if (target.depth+Number(inside)+Math.max(...flattenLayers([source.layer]).map(item=>item.depth))>5)
    return alertText("Слишком глубокая вложенность.",true);
  source.siblings.splice(source.siblings.indexOf(source.layer),1);
  if (inside) target.layer.children.push(source.layer);
  else target.siblings.splice(target.siblings.indexOf(target.layer)+1,0,source.layer);
  change(); renderLayers(); renderTimeline();
}

function resetHistory() {
  initial=structuredClone(scene); previous=structuredClone(scene); undo=[]; redo=[];
  comparing=false; lastEditRun=0; $("compare").setAttribute("aria-pressed","false");
}

function recordHistory() {
  if (comparing) { comparing=false; $("compare").setAttribute("aria-pressed","false"); }
  if (replay||!previous||JSON.stringify(previous)===JSON.stringify(scene)) return;
  if (undo.length&&editRun&&editRun===lastEditRun) { previous=structuredClone(scene); return; }
  undo.push(previous);
  if (undo.length>80) undo.shift();
  previous=structuredClone(scene); redo=[]; lastEditRun=editRun;
}

function historyStep(reverse) {
  const from=reverse?redo:undo, to=reverse?undo:redo;
  if (!from.length) return;
  to.push(structuredClone(scene)); scene=from.pop(); previous=structuredClone(scene); replay=true;
  $("scene-name").value=scene.name; $("color-mode").value=scene.colorMode; $("duration").value=scene.duration/1000;
  applyPaletteMode(); chooseLayer(layerEntry(activeLayer)?activeLayer:scene.layers.at(-1)?.id); change(); replay=false;
}

function appendSides() {
  lights.slice(layout.length).forEach((light,n)=>{
    const key=document.createElement("button");
    key.className="side-key"; key.type="button"; key.dataset.key=layout.length+n;
    key.title=(light.zone==="side_left"?"Левая":"Правая")+" боковина, диод "+(n%12+1);
    key.setAttribute("aria-label",key.title);
    key.style.setProperty("--side-x",light.zone==="side_left"?".9%":"98.2%");
    key.style.setProperty("--side-y",(9+(n%12)*7.35)+"%");
    $("keyboard").append(key); keys.push(key);
  });
}

const optionsFor=values=>Object.fromEntries(values.map(value=>[value,value]));
const knob=(label,key,value,min,max,step)=>`<label class="field"><span>${label}</span><input data-pro-number="${key}" type="number" value="${value}" min="${min}" max="${max}" step="${step}"></label>`;
const togglePro=(label,key,value)=>`<label class="toggle-label"><input type="checkbox" data-check="${key}" ${value?"checked":""}><span class="switch"></span>${label}</label>`;
const buttonPro=(action,title,extra="")=>`<button class="button small" data-pro="${action}" ${extra}>${title}</button>`;
const menuPro=(title,key,table,value)=>`<label class="field"><span>${title}</span><select data-pro-field="${key}">${options(table,value)}</select></label>`;

function curvePlot(name) {
  const curves={linear:t=>t,smooth:t=>t*t*(3-2*t),ease_in:t=>t*t,ease_out:t=>1-(1-t)**2,
    elastic:t=>Math.max(0,Math.min(1,1-(1-t)**3*Math.cos(5*Math.PI*t))),step:t=>Number(t>=.5)};
  return Array.from({length:41},(_,n)=>(n*3)+","+(38-34*curves[name](n/40))).join(" ");
}

function proProperties(layer) {
  const effect=layer.kind, mask=layer.mask, stops=layer.palette??[], curve=layer.easing??"linear";
  const masks={"":"Без маски",...Object.fromEntries(flattenLayers().filter(e=>e.layer.id!==layer.id).map(e=>[e.layer.id,escaped(e.layer.name)]))};
  const transform=layer.transform??{cx:0,cy:0,scale:1,rotation:0};
  let extra="";
  const clock=layer.clock??TYPES[effect].clock;
  if (clock && !(effect==="media_gif" && layer.loop===false)) {
    extra+=selection("Время слоя","clock",{scene:"По длине сцены",continuous:"Непрерывно"},clock);
    if (clock==="scene" && effect!=="strobe") extra+=range("Циклов за сцену","cycles",layer.cycles??1,1,32,1,"");
    if (clock==="continuous" && !["strobe","media_gif"].includes(effect))
      extra+=`<label class="field"><span>Длительность шага, с</span><input type="number" data-period-seconds min=".25" max="600" step=".25" value="${(layer.period_ms??scene.duration)/1000}"></label>`;
  }
  if (["contour","contour_chase","contour_breathe"].includes(effect)) extra+=togglePro("Добавить боковины","include_sides",layer.include_sides);
  if (effect==="strobe") extra+=range("Частота","frequency",layer.frequency??2.5,.25,5,.25," Гц")+
    '<small class="pro-hint">Мигание. Максимум 5 вспышек в секунду.</small>';
  if (effect==="marquee") extra+=fieldText("Текст латиницей","message",layer.message??"AKKO RGB");
  if (effect==="side_gauge"||layer.trigger==="system") extra+=selection("Источник шкалы","metric",
    optionsFor([...bindingSources.filter(s=>!s.startsWith("lfo.")),...conditions.slice(0,5)]),layer.metric??"typing.wpm");
  if (effect==="adj_hsl") extra+=range("Сдвиг оттенка","hue_shift",layer.hue_shift??60,-360,360,1,"°")+
    range("Насыщенность","saturation",layer.saturation??1,0,2,.01,"×")+range("Светлота","lightness",layer.lightness??1,.1,2,.01,"×");
  if (effect==="adj_mirror") extra+=selection("Ось","mirror",{x:"Горизонталь",y:"Вертикаль",both:"Обе"},layer.mirror??"x");
  if (effect==="adj_posterize") extra+=range("Градаций","levels",layer.levels??4,2,32,1,"");
  if (effect==="adj_blur") extra+=range("Радиус","width",layer.width,.35,4,.05,"");
  if (effect==="group") extra+=selection("Триггер группы","trigger",SOURCES,layer.trigger)+
    '<small class="pro-hint">Выбери группу и добавь эффект или перетащи на неё существующий слой.</small>';
  if (effect==="media_gif") extra+=`<div class="pro-buttons">${buttonPro("media","Открыть медиа")}${buttonPro("media-stop","Остановить")}</div>
    ${togglePro("Зациклить","loop",layer.loop!==false)}<small class="pro-hint">GIF, WebP, MP4, PNG. Файл используется в текущем сеансе.</small>`;
  if (effect==="screen_ambilight") extra+=`<div class="pro-buttons">${buttonPro("desktop","DXGI")}${buttonPro("screen","Выбрать экран…")}${buttonPro("screen-stop","Остановить")}</div><small class="pro-hint" id="desktop-status"></small>`;
  if (effect==="custom_shader") {
    const js=layer.shader_language==="js";
    extra+=selection("Язык","shader_language",{expression:"Математическое выражение",js:"JavaScript"},layer.shader_language??"expression")+
      `<label class="field"><span>${js?"Функция render":"Выражение RGBA"}</span><textarea data-pro-str="shader" rows="${js?7:3}" maxlength="${js?8192:1024}">${escaped(layer.shader??"")}</textarea></label>
      ${js?'<div class="pro-buttons">'+buttonPro("shader-run","Запустить JS")+buttonPro("shader-stop","Остановить")+'</div>'
        +'<small class="pro-hint">render(x, y, strip_pos, t, state) возвращает [R,G,B,A] от 0 до 1. Код запускается вручную при открытом редакторе.</small>'
        :'<small class="pro-hint">Переменные x, y, strip_pos, t, bass, mid, high, volume, wpm, health. Функции wave, sin, cos, triangle, noise, clamp.</small>'}`;
  }
  const picking=["pick","custom"].includes(layer.scope)||["pick","custom"].includes(layer.trigger);
  const groupsUI=picking?`<div class="pro-buttons">${Object.entries(GROUP_LABELS).map(([key,name])=>`<button class="button small" data-group-select="${key}">${name}</button>`).join("")}
    <button class="button small" data-group-select="invert">Инверсия</button>${buttonPro("rectangle","Рамка")}${buttonPro("lasso","Лассо")}</div>`:"";
  const gradient=stops.length?stops.map(s=>s.color+" "+(s.pos*100)+"%").join(","):layer.color+","+layer.color2;
  return `${extra}${groupsUI}<details class="pro-group" ${stops.length?"open":""}><summary>Палитра и кривая</summary>
    <div class="gradient" style="background:linear-gradient(90deg,${gradient})"></div>
    <div class="stops">${stops.map((stop,n)=>`<div><input type="color" data-stop-color="${n}" value="${stop.color}" aria-label="Цвет стопа">
      <input type="number" data-stop-pos="${n}" value="${Math.round(100*stop.pos)}" min="0" max="100" aria-label="Позиция стопа">
      ${buttonPro("stop-delete","×",'data-stop="'+n+'" aria-label="Удалить стоп"')}</div>`).join("")}</div>
    <div class="pro-buttons">${buttonPro("stop-add","Добавить стоп")}${buttonPro("palette-random","Случайная")}
      ${buttonPro("palette-save","Запомнить")}${buttonPro("palette-load","Вставить")}</div>
    ${selection("Пространство цвета","color_space",SPACES,layer.color_space??"oklch")}
    ${selection("Кривая","easing",CURVES,curve)}<svg class="curve" viewBox="0 0 120 42" aria-label="Кривая анимации"><path d="M0 38H120M0 4V38"/><polyline points="${curvePlot(curve)}"/></svg></details>
    <details class="pro-group"><summary>Направление и геометрия</summary>${range("Угол","angle",layer.angle??0,0,360,1,"°")}
      ${togglePro("Обратный ход","reverse",layer.reverse)}
      <div class="cols2">${knob("Центр X","cx",transform.cx,-16,16,.1)}${knob("Центр Y","cy",transform.cy,-8,8,.1)}
        ${knob("Масштаб","scale",transform.scale,.1,10,.1)}${knob("Поворот","rotation",transform.rotation,-360,360,1)}</div></details>
    <details class="pro-group" ${mask||layer.mask_only?"open":""}><summary>Маска и автоматизация</summary>
      ${menuPro("Источник маски","mask",masks,mask?.layer_id??"")}${mask?menuPro("Режим маски","mask-mode",MASKS,mask.mode):""}
      ${togglePro("Только маска","mask_only",layer.mask_only)}
      <div class="pro-buttons">${buttonPro("bindings","Привязки · "+(layer.bindings?.length??0))}
        ${buttonPro("conditions","Условия · "+(layer.conditions?.length??0))}</div></details>`;
}

function openDialog(content) {
  closeMenus(); $("pro-dialog-body").innerHTML=content;
  if (!$("pro-dialog").open) $("pro-dialog").showModal();
}

function jsonDialog(name,body,help,action) {
  openDialog(`<h2>${name}</h2><small class="pro-hint">${escaped(help)}</small>
    <textarea id="pro-json" rows="11" spellcheck="false">${escaped(JSON.stringify(body,null,2))}</textarea>${buttonPro(action,"Сохранить")}`);
}

function diagnosticText() {
  return [`Рендер ${diagnostic.fps??0} FPS · USB ${diagnostic.hid??0} FPS из 15 · CPU ${diagnostic.cpu??0}%`,
    output?"Программный режим USB":"Заводской режим клавиатуры / предпросмотр",diagnostic.audio||"Захват звука выключен",
    ...(diagnostic.reports??[]).map(packet=>`USB #${packet.sequence} · ${packet.bytes} байт цветов`)].join("\n");
}

function proSnapshot(frame) {
  diagnostic=frame.diagnostic??{};
  shaderSignals=frame.signals??{};
  if (frame.scene===scene.id) {
    sourceTimes=frame.sourceTimes??{};
    for (const task of shaders.values()) task.pump();
    for (const capture of captures.values()) capture.pump?.();
  }
  if (frame.edge) {
    edgeInfo=frame.edge;
    renderEdgeStatus();
  }
  if ($("audio-meter").closest("details").open) [...$("audio-meter").children].forEach((bar,n)=>bar.style.setProperty("--level",(100*(frame.audio?.[n]??0))+"%"));
  $("audio-status").textContent=diagnostic.audio??"";
  if ($("desktop-status")) $("desktop-status").textContent=diagnostic.desktop??"";
  if ($("diagnostic-text")) $("diagnostic-text").textContent=diagnosticText();
  if (scene.id!==frame.scene&&!dirty&&!loadingScene&&!comparing) {
    loadingScene=true;
    safely(async()=>{try {
      const data=await fetch("/api/state").then(r=>r.json());
      if (!dirty&&data.active===frame.scene&&scene.id!==data.active) loadScene(data);
    } finally { loadingScene=false; }});
  }
}

function holdPointerKey(index) {
  if (index>=layout.length) return;
  if (heldPointer!==undefined&&heldPointer!==index) {
    const key=heldPointer; safely(()=>post("press",{key,release:true}));
  }
  heldPointer=index; keyAction(index,false,true);
}

function pickKeyColor(index) {
  if (!previewColors.length) return;
  brush="#"+[...previewColors.slice(index*3,index*3+3)].map(n=>n.toString(16).padStart(2,"0")).join("").toUpperCase();
  useBrush();
}

function useBrush() {
  if (currentFrame()) editMode="paint";
  else {
    if (selected()&&!selected().locked) { selected().color=brush; change(); }
    editMode="";
  }
  renderProperties(); refreshEditMode(); alertText(brush);
}

function startProHandlers() {
  $("scene-filter").oninput=renderLibrary;
  $("effect-filter").oninput=buildEffectMenu;
  $("scenes").addEventListener("pointerover",event=>{
    const item=event.target.closest(".scene-button");
    if (item&&item!==galleryItem&&matchMedia("(hover:hover)").matches) galleryStart(item);
  });
  $("scenes").addEventListener("pointerout",event=>{
    if(galleryItem&&!galleryItem.contains(event.relatedTarget)) galleryStop();
  });
  $("scenes").addEventListener("scroll",galleryStop);
  $("timeline-toggle").onclick=event=>{
    const collapsed=$("tracks").hidden=!$("tracks").hidden;
    event.currentTarget.setAttribute("aria-expanded",String(!collapsed));
    event.currentTarget.textContent=collapsed?"Развернуть":"Свернуть";
  };
  $("favorite-filter").onclick=event=>{
    const button=event.currentTarget;
    button.setAttribute("aria-pressed",String(button.getAttribute("aria-pressed")!=="true")); renderLibrary();
  };
  $("pack-file").onchange=event=>safely(async()=>{
    const file=event.target.files[0]; event.target.value=""; if (!file) return;
    if (file.size>8_000_000) throw new Error("Набор сцен слишком велик.");
    await save();
    const response=await fetch("/api/import-pack",{method:"POST",headers:{"X-Akko-Token":token},body:file});
    const data=await response.json(); if (!response.ok) throw new Error(data.error);
    loadScene(data); alertText("Набор сцен загружен");
  });
  $("media-file").onchange=event=>safely(async()=>{
    const file=event.target.files[0]; event.target.value=""; if (file&&mediaTarget) await loadMedia(file,mediaTarget);
  });
  $("edge-map-file").onchange=event=>safely(async()=>{
    const file=event.target.files[0]; event.target.value=""; if (!file) return;
    if (file.size>10000) throw new Error("Файл карты слишком велик.");
    const data=JSON.parse(await file.text());
    if (data.format!=="akko-studio.edge-map"||data.version!==1||data.device!==1495)
      throw new Error("Ожидалась карта Akko Studio для устройства 1495.");
    edgeInfo=await post("edge",{action:"import",map:data.map});
    edgeColumn=nextUnrecorded();
    edgePixels=new Set(edgeInfo.map[edgeColumn]??[]);
    showEdgeMap();
  });
  $("compare").onclick=()=>safely(async()=>{
    await save();
    comparing=!comparing; $("compare").setAttribute("aria-pressed",String(comparing));
    await post("compare",{scene:comparing?(undo.at(-1)??initial):null});
  });
  $("audio-toggle").onclick=()=>safely(async()=>{
    await post("audio",{on:!audioEnabled}); audioEnabled=!audioEnabled;
    $("audio-toggle").textContent=audioEnabled?"Остановить захват":"Захватывать звук";
  });
  document.addEventListener("pointerdown",event=>{
    if (event.target.closest("[data-range],#keyboard")) editRun=performance.now();
  },true);
  document.addEventListener("pointerup",()=>{editRun=0;});
  document.addEventListener("keydown",event=>{
    if (!event.ctrlKey||event.altKey||event.target.closest("input:not([type=range]),textarea,[contenteditable]")) return;
    if (["KeyZ","KeyY"].includes(event.code)) { event.preventDefault(); historyStep(event.shiftKey||event.code==="KeyY"); }
  },true);
  document.addEventListener("click",event=>{
    const button=event.target.closest("button");
    if (!button) return;
    if (button.dataset.pro) safely(()=>proAction(button.dataset.pro,button,event));
    if (button.dataset.groupSelect) selectGroup(button.dataset.groupSelect);
    for (const [flag,field] of [["solo","solo"],["lock","locked"]]) {
      const layer=layerEntry(button.dataset[flag])?.layer;
      if (layer) { layer[field]=!layer[field]; change(); renderLayers(); renderProperties(); }
    }
  });
  $("properties").addEventListener("change",handleProInput);
  $("stage").addEventListener("pointerdown",shapeStart);
  $("tracks").addEventListener("pointerdown",frameDragStart);
  $("pro-dialog").addEventListener("close",()=>{
    if (edgeDialog) {
      edgeDialog=false;
      safely(()=>post("edge",{action:"stop"}));
    }
  });
  if (new URLSearchParams(location.search).get("edge")==="map") {
    edgeColumn=nextUnrecorded();
    edgePixels=new Set(edgeInfo.map[edgeColumn]??[]);
    showEdgeMap();
    safely(()=>stepEdge("edge-probe"));
  }
  document.addEventListener("pointermove",shapeMove);
  document.addEventListener("pointerup",shapeEnd);
  document.addEventListener("pointercancel",shapeEnd);
  window.addEventListener("blur",()=>{
    for (const key of heldKeys) safely(()=>post("press",{key,release:true}));
    heldKeys.clear(); shapeEnd();
  });
  document.addEventListener("keydown",event=>{
    if (!raw&&!editMode&&!event.repeat&&!event.target.closest("input,select,textarea,[contenteditable]")&&
        !(event.ctrlKey||event.metaKey||event.altKey)&&codeIndex[event.code]!==undefined) heldKeys.add(codeIndex[event.code]);
  });
  document.addEventListener("keyup",event=>{
    const key=codeIndex[event.code]; if (heldKeys.delete(key)) safely(()=>post("press",{key,release:true}));
  });
}

function maskAllowed(layer,candidate) {
  const seen=new Set([layer.id]);
  while (candidate) {
    const entry=layerEntry(candidate);
    if (!entry||seen.has(candidate)||flattenLayers([entry.layer]).some(item=>item.layer.id===layer.id)) return false;
    seen.add(candidate); candidate=entry.layer.mask?.layer_id;
  }
  return true;
}

function handleProInput(event) {
  const input=event.target, layer=selected();
  if (!layer||layer.locked) return;
  if (input.dataset.proField==="mask") {
    if (!input.value) delete layer.mask;
    else if (!maskAllowed(layer,input.value)) { renderProperties(); return alertText("Так образуется цикл масок.",true); }
    else layer.mask={layer_id:input.value,mode:layer.mask?.mode??"alpha"};
    renderLayers();
  } else if (input.dataset.proField==="mask-mode") layer.mask.mode=input.value;
  else if (input.dataset.proStr) layer[input.dataset.proStr]=input.value;
  else if (input.dataset.proNumber) {
    layer.transform??={cx:0,cy:0,scale:1,rotation:0};
    layer.transform[input.dataset.proNumber]=bounded(input);
  } else if (input.dataset.stopPos!==undefined||input.dataset.stopColor!==undefined) {
    const at=Number(input.dataset.stopPos??input.dataset.stopColor);
    if (input.dataset.stopPos!==undefined) {
      const pos=bounded(input)/100;
      if (layer.palette.some((item,i)=>item.pos===pos&&i!==at)) { renderProperties(); return alertText("Здесь уже есть стоп.",true); }
      layer.palette[at].pos=pos; layer.palette.sort((a,b)=>a.pos-b.pos);
    } else layer.palette[at].color=input.value.toUpperCase();
  } else {
    if (["easing","color_space"].includes(input.dataset.field)) renderProperties();
    if (input.dataset.field==="shader_language") {
      stopShader(layer.id);
      if (input.value==="js"&&(layer.shader??"").startsWith("("))
        layer.shader="function render(x, y, strip_pos, t, state) {\n  return [(1+Math.cos(6.283*(x-t)))/2, 0, 1, 1];\n}";
      else if (input.value==="expression"&&(layer.shader??"").startsWith("function"))
        layer.shader="(wave(x-t), 0, wave(y+t), 1)";
      change(); renderProperties();
    }
    return;
  }
  change(); renderProperties();
}

function bounded(input) {
  return Math.min(Number(input.max),Math.max(Number(input.min),Number(input.value)));
}

function showBindings() {
  const layer=selected();
  openDialog(`<h2>Привязки параметров</h2><label class="field">Параметр <select id="binding-param">${options(optionsFor(Object.keys(bindingLimits)),"speed")}</select></label>
    <label class="field">Источник <select id="binding-source">${options(optionsFor(bindingSources),"lfo.sine")}</select></label>
    <div class="cols2"><label class="field">От<input id="binding-min" type="number" value=".15" step="any"></label>
    <label class="field">До<input id="binding-max" type="number" value="3" step="any"></label></div>
    <div class="bindings-list">${(layer.bindings??[]).map((b,i)=>`<div>${escaped(b.param)} · ${escaped(b.source)} · ${b.min} → ${b.max}
      ${buttonPro("remove-binding","×",'data-stop="'+i+'" aria-label="Удалить привязку"')}</div>`).join("")}</div>${buttonPro("save-binding","Добавить")}`);
  $("binding-param").onchange=()=>{
    const [min,max]=bindingLimits[$("binding-param").value]; $("binding-min").value=min; $("binding-max").value=max;
  };
}

const defaultStops=layer=>[{pos:0,color:layer.color},{pos:1,color:layer.color2}];

async function proAction(name,button,event) {
  const layer=selected();
  if (name==="dialog-close") return $("pro-dialog").close();
  if (name.startsWith("edge-")) return stepEdge(name,button);
  if (name==="favorite") { scene.favorite=!scene.favorite; change(); return renderLibrary(); }
  if (name==="tags") return openDialog(`<h2>Теги сцены</h2><label class="field">Через запятую <input id="scene-tags" value="${escaped(scene.tags.join(", "))}"></label>${buttonPro("save-tags","Сохранить")}`);
  if (name==="save-tags") { scene.tags=$("scene-tags").value.split(",").map(tag=>tag.trim().slice(0,24)).filter(Boolean).slice(0,12); change(); }
  if (name==="glow") return button.setAttribute("aria-pressed",String($("keyboard").classList.toggle("glowing")));
  if (name==="pick-color") {
    if (event.shiftKey&&window.EyeDropper) {
      try { brush=(await new EyeDropper().open()).sRGBHex.toUpperCase(); useBrush(); } catch (error) { if(error.name!=="AbortError") throw error; }
    } else { editMode="eyedrop"; refreshEditMode(); }
    return;
  }
  if (["rectangle","lasso"].includes(name)) { editMode=name; return refreshEditMode(); }
  if (name==="quick") return showQuick();
  if (name==="quick-go") {
    const effects=["quick-bg","quick-react","quick-side"].map(field=>$(field).value).filter(Boolean).map(makeLayer);
    const colors=palettes[Number($("quick-palette").value)];
    effects.forEach((item,i)=>{ item.color=colors[i%colors.length]; item.color2=colors[(i+1)%colors.length]; });
    await save();
    loadScene(await post("scene",{id:id(),name:$("quick-name").value||"Новая сцена",duration:4000,colorMode:"exact",layers:effects}));
  }
  if (name==="diagnostics") return openDialog(`<h2>Диагностика</h2><pre id="diagnostic-text">${escaped(diagnosticText())}</pre>
    <h3>Приём данных игры</h3><label class="field">Локальный URL <input readonly value="${location.origin}/gsi"></label>
    <label class="field">Ключ GSI <input readonly value="${escaped(gameToken)}"></label>
    <small class="pro-hint">CS2 и Dota 2 передают auth.token. Для Minecraft отправь health, maxHealth, armor и maxArmor из адаптера.</small>
    <div class="pro-buttons">${buttonPro("gsi-cs2","Конфиг CS2")}${buttonPro("gsi-dota","Конфиг Dota 2")}</div>`);
  if (name==="gsi-cs2"||name==="gsi-dota") {
    const dota=name==="gsi-dota";
    const feeds=dota?'    "hero" "1"\n    "player" "1"':'    "player_state" "1"\n    "bomb" "1"\n    "phase_countdowns" "1"';
    const config=`"Akko Studio"\n{\n  "uri" "${location.origin}/gsi"\n  "timeout" "4.0"\n  "buffer" "0.1"\n  "throttle" "0.1"\n  "heartbeat" "4.0"\n  "auth" { "token" "${gameToken}" }\n  "data"\n  {\n${feeds}\n  }\n}\n`;
    const url=URL.createObjectURL(new Blob([config],{type:"text/plain"})), anchor=document.createElement("a");
    anchor.href=url; anchor.download="gamestate_integration_akko_studio"+(dota?"_dota":"")+".cfg";
    anchor.click(); setTimeout(()=>URL.revokeObjectURL(url),1000); return;
  }
  if (name==="rules"||name==="conditions") {
    const wide=name==="rules", example={kind:"process",value:"game.exe"};
    return jsonDialog(wide?"Автоматизация профилей":"Условия слоя",wide?rules:layer.conditions??[],
      "Пример "+JSON.stringify(wide?[{scene:scene.id,when:[example]}]:[example])+". Условия "+conditions.join(", ")+
      ". Для time_range задай start и end в формате ЧЧ:ММ. Для idle_sec укажи value в секундах.",wide?"save-rules":"save-conditions");
  }
  if (name==="save-rules") rules=(await post("rules",{rules:JSON.parse($("pro-json").value)})).rules;
  if (name==="save-conditions") {
    const value=JSON.parse($("pro-json").value);
    if (!Array.isArray(value)||value.some(item=>!item||!conditions.includes(item.kind))) throw new Error("Проверь список условий.");
    layer.conditions=value; change(); renderProperties();
  }
  if (name==="bindings") return showBindings();
  if (name==="save-binding") {
    const param=$("binding-param").value, source=$("binding-source").value;
    const [low,high]=bindingLimits[param], min=Number($("binding-min").value), max=Number($("binding-max").value);
    if (!Number.isFinite(min)||!Number.isFinite(max)||min<low||max<low||min>high||max>high) throw new Error(`Диапазон ${low}…${high}.`);
    layer.bindings=(layer.bindings??[]).filter(item=>item.param!==param);
    layer.bindings.push({param,source,min,max}); change(); renderProperties(); return showBindings();
  }
  if (name==="remove-binding") {
    layer.bindings.splice(Number(button.dataset.stop),1); change(); renderProperties(); return showBindings();
  }
  if (name==="calibrate") return showCalibration();
  if (name==="save-calibration") {
    for (const input of $("pro-dialog-body").querySelectorAll("[data-pro-number]")) {
      const [key,channel]=input.dataset.proNumber.split("/");
      if (channel===undefined) scene.settings[key]=bounded(input);
      else if (channel==="brightness") scene.settings.zones[key].brightness=bounded(input);
      else scene.settings.zones[key].rgb_calibration[Number(channel)]=bounded(input);
    }
    scene.settings.dither=$("dither").checked; change();
  }
  if (name==="test-color") { scene.settings.calibration=button.dataset.colorValue||null; return change(); }
  if (name==="media") { mediaTarget=layer; return $("media-file").click(); }
  if (name==="media-stop") return stopCapture(layer.media??layer.id);
  if (name==="desktop") return openDialog(`<h2>Захват монитора DXGI</h2><label class="field">Номер выхода на видеокарте
    <input id="screen-number" type="number" min="1" max="16" value="1"></label>${buttonPro("desktop-go","Запустить")}`);
  if (name==="desktop-go") {
    await stopCapture("screen");
    await post("desktop",{on:true,monitor:bounded($("screen-number"))-1});
  }
  if (name==="screen") return startScreen();
  if (name==="screen-stop") {
    await post("desktop",{on:false});
    return stopCapture("screen");
  }
  if (name==="shader-run") { await save(); return runShader(layer); }
  if (name==="shader-stop") return stopShader(layer.id);
  if (name.startsWith("stop-")||name.startsWith("palette-")) {
    if (name==="palette-save") {
      localStorage.setItem("akko-palette",JSON.stringify(layer.palette??defaultStops(layer))); return alertText("Палитра сохранена");
    }
    if (name==="palette-load") {
      const stored=localStorage.getItem("akko-palette");
      if (!stored) return alertText("Сначала сохрани палитру.");
      layer.palette=JSON.parse(stored);
    }
    if (name==="palette-random") {
      const colors=palettes[Math.floor(Math.random()*palettes.length)];
      layer.palette=colors.map((color,n)=>({pos:n/(colors.length-1),color}));
    }
    if (name==="stop-delete") {
      layer.palette.splice(Number(button.dataset.stop),1); if (layer.palette.length<2) delete layer.palette;
    }
    if (name==="stop-add") {
      if (!layer.palette) layer.palette=defaultStops(layer);
      else {
        if (layer.palette.length>=8) throw new Error("В палитре помещается восемь стопов.");
        const [a,b]=layer.palette.slice(0,-1).map((stop,n)=>[stop.pos,layer.palette[n+1].pos]).sort((a,b)=>(b[1]-b[0])-(a[1]-a[0]))[0];
        layer.palette.push({pos:(a+b)/2,color:brush}); layer.palette.sort((a,b)=>a.pos-b.pos);
      }
    }
    change(); return renderProperties();
  }
  if ($("pro-dialog").open) $("pro-dialog").close();
}

function showQuick() {
  const filter=groups=>({"":"Без слоя",...Object.fromEntries(Object.entries(TYPES).filter(([,meta])=>groups.includes(meta.group))
    .map(([kind,meta])=>[kind,meta.name]))});
  openDialog(`<h2>Быстрая сборка</h2><label class="field">Имя <input id="quick-name" maxlength="65" value="Новая сцена"></label>
    <label class="field">Фон <select id="quick-bg">${options(filter(["Фоновые","Частицы","Контур и ретро"]),"solid")}</select></label>
    <label class="field">Нажатие <select id="quick-react">${options(filter(["По нажатию"]),"ripple")}</select></label>
    <label class="field">Боковины <select id="quick-side">${options(filter(["Боковины"]),"side_scanner")}</select></label>
    <label class="field">Палитра <select id="quick-palette">${options(["Белый неон","Лёд","Огонь","Лайм","Пурпур","Сигнальные цвета"],"0")}</select></label>
    ${buttonPro("quick-go","Открыть в редакторе")}`);
}

function showCalibration() {
  const s=scene.settings;
  openDialog(`<h2>Яркость и калибровка</h2><p>Для вывода на боковины сначала сохрани карту PWM-позиций.</p>
    <div class="cols3">${knob("Яркость","brightness",s.brightness,0,1,.01)}${knob("Гамма","gamma",s.gamma,1,2.6,.05)}
      ${knob("Кроссфейд, мс","crossfade",s.crossfade,0,800,25)}</div>
    ${Object.entries(s.zones).map(([zone,value])=>`<h3>${SCOPES[zone]}</h3><div class="cols4">
      ${knob("Яркость",zone+"/brightness",value.brightness,0,1,.01)}
      ${value.rgb_calibration.map((channel,n)=>knob(["R","G","B"][n],zone+"/"+n,channel,0,2,.01)).join("")}</div>`).join("")}
    <label class="toggle-label"><input id="dither" type="checkbox" ${s.dither?"checked":""}><span class="switch"></span>Дизеринг в плавном предпросмотре</label>
    <div class="pro-buttons">${["#FF0000","#00FF00","#0000FF","#FFFFFF",""].map(color=>buttonPro("test-color",color||"Убрать заливку",'data-color-value="'+color+'"')).join("")}</div>
    ${buttonPro("save-calibration","Сохранить")}`);
}

function nextUnrecorded() {
  return edgeInfo.columns.find(column=>!(column in edgeInfo.map))??edgeInfo.columns[0];
}

function edgeButtonState(column) {
  return column in edgeInfo.map ? "Поз. "+column+" ✓" : "Поз. "+column;
}

function showEdgeMap() {
  const used=new Set(Object.entries(edgeInfo.map).filter(([col])=>Number(col)!==edgeColumn).flatMap(([,values])=>values));
  const strips=["Левая боковина","Правая боковина"].map((label,side)=>`<div class="edge-strip">
    <strong>${label}</strong><div>${Array.from({length:12},(_,i)=>{
      const index=layout.length+side*12+i;
      return buttonPro("edge-pixel",i+1,`data-index="${index}" aria-pressed="${edgePixels.has(index)}" aria-label="${label}, диод ${i+1}" ${used.has(index)?"disabled":""}`);
    }).join("")}</div></div>`).join("");
  const index=edgeInfo.columns.indexOf(edgeColumn)+1;
  openDialog(`<h2>Карта боковых диодов</h2>
    <small class="pro-hint">Смотри на клавиатуру сверху как при печати. Номер 1 ближе к F-ряду, 12 ближе к себе. Отметь все диоды, которые светятся зелёным, и сохрани позицию.</small>
    <div class="edge-positions">${edgeInfo.columns.map(column=>buttonPro("edge-select",edgeButtonState(column),
      `data-column="${column}" aria-pressed="${column===edgeColumn}"`)).join("")}</div>
    <div class="edge-heading"><strong>Проверка ${index} из 12</strong><span id="edge-status" role="status"></span></div>
    <div class="edge-strips">${strips}</div>
    <div class="pro-buttons">${buttonPro("edge-probe","Зажечь на 10 с")}${buttonPro("edge-record","Сохранить и далее")}
      ${buttonPro("edge-unlit","Ничего не загорелось")}${buttonPro("edge-stop","Погасить тест")}</div>
    <p class="edge-count">Проверено ${Object.keys(edgeInfo.map).length} из 12 · отмечено ${Object.values(edgeInfo.map).flat().length} из 24 диодов</p>
    <div class="pro-buttons">${buttonPro("edge-enable",edgeInfo.enabled?"Отключить вывод боковин":"Включить вывод боковин",edgeInfo.ready?"":"disabled")}
      ${buttonPro("edge-export","Скачать карту")}${buttonPro("edge-import","Загрузить карту")}</div>`);
  edgeDialog=true;
  renderEdgeStatus();
}

function renderEdgeStatus() {
  const probe=edgeInfo.probe;
  $("edge-note").textContent=output&&edgeInfo.supported&&edgeInfo.enabled?"Боковины · USB":"Боковины · предпросмотр";
  if (!edgeDialog||!$("edge-status")) return;
  const text=probe.status==="error"?probe.detail:probe.status==="live"?
    "Поз. "+probe.position+" · горит "+Math.ceil(probe.remaining)+" с":
    probe.status==="connecting"?"Подключение…":"Готово к тесту";
  $("edge-status").textContent=text;
}

async function stepEdge(name,button) {
  if (name==="edge-map") {
    edgeColumn=nextUnrecorded();
    edgePixels=new Set(edgeInfo.map[edgeColumn]??[]);
    return showEdgeMap();
  }
  if (name==="edge-pixel") {
    const index=Number(button.dataset.index);
    if (edgePixels.has(index)) edgePixels.delete(index);
    else edgePixels.add(index);
    return button.setAttribute("aria-pressed",String(edgePixels.has(index)));
  }
  if (name==="edge-stop") return post("edge",{action:"stop"});
  if (name==="edge-import") return $("edge-map-file").click();
  if (name==="edge-export") {
    const map={format:"akko-studio.edge-map",version:1,device:1495,map:edgeInfo.map};
    const url=URL.createObjectURL(new Blob([JSON.stringify(map,null,2)],{type:"application/json"}));
    const anchor=document.createElement("a");
    anchor.href=url; anchor.download="Akko-Studio-edge-map.json"; anchor.click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
    return;
  }
  if (name==="edge-select") {
    edgeColumn=Number(button.dataset.column);
    edgePixels=new Set(edgeInfo.map[edgeColumn]??[]);
    showEdgeMap();
    return stepEdge("edge-probe");
  }
  if (name==="edge-probe") {
    edgeInfo=await post("edge",{action:"probe",column:edgeColumn});
    return renderEdgeStatus();
  }
  if (name==="edge-record" || name==="edge-unlit") {
    if (name==="edge-record"&&!edgePixels.size) throw new Error("Отметь диоды или выбери «Ничего не загорелось».");
    await post("edge",{action:"stop"});
    edgeInfo=await post("edge",{action:"record",column:edgeColumn,pixels:name==="edge-unlit"?[]:[...edgePixels]});
    if (Object.keys(edgeInfo.map).length===edgeInfo.columns.length) {
      showEdgeMap();
      return alertText("Все 12 позиций записаны.");
    }
    edgeColumn=nextUnrecorded();
    edgePixels=new Set(edgeInfo.map[edgeColumn]??[]);
    showEdgeMap();
    return stepEdge("edge-probe");
  }
  if (name==="edge-enable") {
    edgeInfo=await post("edge",{action:"enable",on:!edgeInfo.enabled});
    showEdgeMap();
  }
}

function selectGroup(name) {
  const layer=selected();
  if (!layer||layer.locked) return;
  const source=editMode==="sources"||(!["custom","pick"].includes(layer.scope)&&["custom","pick"].includes(layer.trigger));
  const field=source?"sources":"targets", bound=source?layout.length:lights.length;
  layer[field]=name==="invert"?Array.from({length:bound},(_,i)=>i).filter(i=>!layer[field].includes(i)):groups[name].filter(i=>i<bound);
  if (source) layer.trigger="custom"; else layer.scope="custom";
  editMode=field; change(); refreshEditMode(); renderProperties();
}

function shapeStart(event) {
  if (!["rectangle","lasso"].includes(editMode)||event.button!==0||!selected()||selected().locked) return;
  event.preventDefault();
  const stage=$("stage"), bounds=stage.getBoundingClientRect(), canvas=document.createElement("canvas");
  canvas.width=stage.clientWidth; canvas.height=stage.clientHeight; canvas.className="shape-guide"; stage.append(canvas);
  selectShape={canvas,bounds,tool:editMode,points:[[event.clientX-bounds.left,event.clientY-bounds.top]]};
}

function shapeMove(event) {
  if (!selectShape) return;
  const {canvas,bounds,tool,points}=selectShape;
  const point=[event.clientX-bounds.left,event.clientY-bounds.top];
  if (tool==="lasso") points.push(point); else points[1]=point;
  const ctx=canvas.getContext("2d");
  ctx.clearRect(0,0,canvas.width,canvas.height); ctx.strokeStyle="#B3F4CF"; ctx.fillStyle="#7FE3CB33"; ctx.setLineDash([5,4]);
  ctx.beginPath();
  if (tool==="rectangle") ctx.rect(points[0][0],points[0][1],point[0]-points[0][0],point[1]-points[0][1]);
  else { ctx.moveTo(...points[0]); for (const next of points.slice(1)) ctx.lineTo(...next); ctx.closePath(); }
  ctx.fill(); ctx.stroke();
}

function shapeEnd(event) {
  if (heldPointer!==undefined) { const key=heldPointer; heldPointer=undefined; safely(()=>post("press",{key,release:true})); }
  if (!selectShape) return;
  if (event?.type==="pointerup") shapeMove(event);
  const {canvas,bounds,points}=selectShape;
  selectShape=undefined;
  if (event?.type==="pointerup"&&points.length>=2&&selected()) {
    const ctx=canvas.getContext("2d");
    const picked=keys.map((key,index)=>{
      const rect=key.getBoundingClientRect();
      return ctx.isPointInPath(rect.left+rect.width/2-bounds.left,rect.top+rect.height/2-bounds.top)?index:-1;
    }).filter(index=>index>=0);
    if (picked.length) {
      selected().scope="custom"; selected().targets=picked; editMode="targets"; change(); refreshEditMode(); renderProperties();
    }
  }
  canvas.remove();
}

function sampleImage(source,width,height) {
  const canvas=document.createElement("canvas");
  canvas.width=96; canvas.height=36;
  const ctx=canvas.getContext("2d",{willReadFrequently:true});
  ctx.drawImage(source,0,0,width,height,0,0,96,36);
  const pixels=ctx.getImageData(0,0,96,36).data;
  const positions=coordinates.slice(0,layout.length), u=positions.map(([x])=>x), v=positions.map(([,y])=>y);
  const left=Math.min(...u),right=Math.max(...u),top=Math.min(...v),bottom=Math.max(...v);
  const bytes=coordinates.flatMap(([x,y])=>{
    const cx=Math.round(Math.max(1,Math.min(94,(x-left)/(right-left)*95)));
    const cy=Math.round(Math.max(1,Math.min(34,(y-top)/(bottom-top)*35)));
    const rgb=[0,0,0];
    for (let dy=-1;dy<=1;dy++) for(let dx=-1;dx<=1;dx++) {
      const at=((cy+dy)*96+cx+dx)*4;
      rgb.forEach((_,i)=>rgb[i]+=pixels[at+i]*pixels[at+3]/255);
    }
    return rgb.map(value=>Math.round(value/9));
  });
  return btoa(String.fromCharCode(...bytes));
}

function galleryStop() {
  clearTimeout(galleryTimer); clearInterval(galleryAnimation);
  if (galleryItem) $("preset-preview").hidden=true;
  galleryItem=undefined;
}

function galleryStart(item) {
  galleryStop(); galleryItem=item;
  galleryTimer=setTimeout(()=>safely(async()=>{
    const result=await fetch("/api/preview?id="+encodeURIComponent(item.dataset.scene));
    if(!result.ok||galleryItem!==item||!item.isConnected) return;
    const {frames}=await result.json(), canvas=$("preset-preview"), bounds=item.getBoundingClientRect();
    if(galleryItem!==item) return;
    canvas.style.left=Math.min(window.innerWidth-canvas.width-10,bounds.right+10)+"px";
    canvas.style.top=Math.max(12,Math.min(window.innerHeight-canvas.height-12,bounds.top))+"px";
    canvas.hidden=false;
    const context=canvas.getContext("2d");
    let frame=0;
    function paint() {
      if(!item.isConnected) return galleryStop();
      context.fillStyle="#11191f";
      context.fillRect(0,0,canvas.width,canvas.height);
      const bytes=Uint8Array.from(atob(frames[frame++%frames.length]),char=>char.charCodeAt(0));
      layout.forEach((key,n)=>{
        const [r,g,b]=bytes.slice(n*3,n*3+3);
        context.fillStyle="rgb("+r+","+g+","+b+")";
        context.fillRect(10+key.x*.3,10+key.y*.3,key.w*.3,key.h*.3);
        context.strokeStyle="#d9faff44"; context.lineWidth=.5;
        context.strokeRect(10+key.x*.3,10+key.y*.3,key.w*.3,key.h*.3);
      });
      for(let n=0;n<24;n++) {
        context.fillStyle="rgb("+bytes.slice((layout.length+n)*3,(layout.length+n)*3+3).join(",")+")";
        context.fillRect(n<12?3:221,10+(n%12)*6,3,4);
      }
    }
    paint(); galleryAnimation=setInterval(paint,150);
  }),300);
}

function stopShader(key) {
  const task=shaders.get(key);
  if (!task) return;
  shaders.delete(key);
  clearTimeout(task.deadline);
  task.worker.terminate();
  return post("media",{kind:"shader",id:key,scene:task.scene,run:task.run,rgb:null});
}

async function runShader(layer) {
  await stopShader(layer.id);
  if (!layer.shader?.trim()) throw new Error("Сначала введи функцию render.");
  const sceneId=scene.id, run=id(), source=layer.shader;
  await post("media",{kind:"shader",id:layer.id,scene:sceneId,run,start:true,source});
  const worker=new Worker("/shader-worker.js");
  const current={worker,scene:sceneId,run,ready:false,last:-Infinity,deadline:null,pump:render};
  shaders.set(layer.id,current);
  const xValues=coordinates.slice(0,layout.length).map(item=>item[0]);
  const yValues=coordinates.slice(0,layout.length).map(item=>item[1]);
  const norm=(value,values)=>(value-Math.min(...values))/(Math.max(...values)-Math.min(...values));
  const positions=coordinates.map(([x,y],n)=>[norm(x,xValues),norm(y,yValues),lights[n].strip_pos??0]);
  const fail=message=>{ safely(()=>stopShader(layer.id)); alertText(message,true); };
  function send(data) {
    current.deadline=setTimeout(()=>fail("JS-шейдер остановлен по тайм-ауту."),600);
    worker.postMessage(data);
  }
  function render() {
    if (shaders.get(layer.id)!==current) return;
    const selected=layerEntry(layer.id)?.layer;
    if (!selected||scene.id!==sceneId||selected.shader_language!=="js"||selected.shader!==source)
      return safely(()=>stopShader(layer.id));
    if (!current.ready || performance.now()-current.last<50 || !Object.hasOwn(sourceTimes,layer.id)) return;
    current.ready=false; current.last=performance.now();
    send({kind:"frame",positions,time:sourceTimes[layer.id],state:shaderSignals});
  }
  worker.onerror=()=>fail("Браузер не запустил JS-шейдер.");
  worker.onmessage=async ({data})=>{
    if (shaders.get(layer.id)!==current) return;
    clearTimeout(current.deadline);
    if (data?.kind==="ready") { current.ready=true; return render(); }
    if (data?.kind==="error") return fail(new String(data.message).toString());
    if (data?.kind!=="frame"||!(data.bytes instanceof Uint8Array)||data.bytes.length!==4*lights.length)
      return fail("Неверный результат JS-шейдера.");
    try {
      await post("media",{kind:"shader",id:layer.id,scene:sceneId,run,rgb:btoa(String.fromCharCode(...data.bytes))});
    } catch (error) { return fail(error.message); }
    current.ready=true;
  };
  send({kind:"compile",code:layer.shader});
}

const sendCapture=(key,rgb)=>post("media",{kind:key==="screen"?"screen":"media",id:key,rgb});

function frameDragStart(event) {
  const marker=event.target.closest("[data-track-frame]"), surface=marker?.parentElement;
  if (!marker||event.button!==0) return;
  const {layer}=layerEntry(marker.dataset.trackLayer);
  if (layer.locked) return;
  const from=Number(marker.dataset.trackFrame), origin=event.clientX, bounds=surface.getBoundingClientRect();
  let next=from, moved=false;
  function positionAt(clientX) {
    const value=(clientX-bounds.left)/bounds.width*scene.duration;
    return Math.min(scene.duration-1,Math.max(0,Math.round(value/25)*25));
  }
  function move(e) {
    if (!moved&&Math.abs(e.clientX-origin)<4) return;
    moved=true; next=positionAt(e.clientX); marker.style.left=(100*next/scene.duration)+"%";
  }
  function end(e) {
    document.removeEventListener("pointermove",move); document.removeEventListener("pointerup",end);
    document.removeEventListener("pointercancel",end);
    if (!moved) return;
    if (e.type==="pointerup"&&next!==from&&!layer.frames.some(frame=>frame.at===next)) {
      layer.frames.find(frame=>frame.at===from).at=next;
      layer.frames.sort((a,b)=>a.at-b.at); chooseLayer(layer.id,false); change(); selectFrame(next);
    } else renderTimeline();
  }
  document.addEventListener("pointermove",move); document.addEventListener("pointerup",end);
  document.addEventListener("pointercancel",end);
}

async function stopCapture(key) {
  const capture=captures.get(key);
  if (!capture) return;
  captures.delete(key); capture.stop(); await sendCapture(key,null);
}

async function playSource(key,video,stop,params=()=>null) {
  const capture={stop(){video.pause(); stop();}};
  captures.set(key,capture);
  try { await video.play(); } catch(error) { await stopCapture(key); throw error; }
  const tick=async()=>{
    if(captures.get(key)!==capture) return;
    const layer=params();
    if(layer) { video.playbackRate=layer.speed; video.loop=layer.loop!==false; }
    if(video.videoWidth) await sendCapture(key,sampleImage(video,video.videoWidth,video.videoHeight));
    if(!video.ended) setTimeout(()=>safely(tick),55);
  };
  return tick();
}

function mediaPhase(layer) {
  if (layer.loop===false || layer.clock==="continuous") return null;
  const t=sourceTimes[layer.id];
  return Number.isFinite(t) ? t-Math.floor(t) : undefined;
}

function mediaPump(key,stop,update) {
  let busy=false, last=-Infinity;
  const capture={stop,pump(){
    if (busy || performance.now()-last<45) return;
    last=performance.now(); busy=true;
    safely(async()=>{
      try { await update(()=>captures.get(key)===capture); }
      finally { busy=false; }
    });
  }};
  captures.set(key,capture);
  return capture;
}

async function startScreen() {
  if (!navigator.mediaDevices?.getDisplayMedia) throw new Error("Захват экрана доступен в Chrome или Edge.");
  const stream=await navigator.mediaDevices.getDisplayMedia({video:{frameRate:{max:20}},audio:false});
  await post("desktop",{on:false});
  await stopCapture("screen"); screenStream=stream;
  const video=document.createElement("video");
  video.srcObject=stream; video.muted=true; video.playsInline=true;
  stream.getVideoTracks()[0].onended=()=>{if(screenStream===stream) safely(()=>stopCapture("screen"));};
  return playSource("screen",video,()=>{screenStream=null; stream.getTracks().forEach(track=>track.stop());});
}

async function loadMedia(file,layer) {
  if (file.size>70_000_000) throw new Error("Медиафайл должен весить меньше 70 МБ.");
  const key=layer.media??layer.id, sceneId=scene.id, params=()=>scene.id===sceneId && layerEntry(layer.id)?.layer;
  await stopCapture(key);
  if (file.type==="video/mp4"||file.name.toLowerCase().endsWith(".mp4")) {
    const video=document.createElement("video"), url=URL.createObjectURL(file);
    video.muted=true; video.playsInline=true; video.src=url;
    video.preload="auto";
    let lastTarget;
    mediaPump(key,()=>{video.pause(); URL.revokeObjectURL(url);},async current=>{
      const config=params();
      if (!config || !video.videoWidth || !Number.isFinite(video.duration) || video.seeking) return;
      const phase=mediaPhase(config);
      if (phase===undefined) return;
      if (phase===null) {
        video.loop=config.loop!==false; video.playbackRate=config.speed;
        if (video.paused && !video.ended) await video.play();
        lastTarget=undefined;
      } else {
        video.pause();
        const target=phase*video.duration;
        if (lastTarget===target && video.readyState>=2) return;
        if (Math.abs(video.currentTime-target)>.008) {
          await new Promise(resolve=>{
            const done=()=>{video.removeEventListener("seeked",done); clearTimeout(timer); resolve();};
            const timer=setTimeout(done,1000);
            video.addEventListener("seeked",done); video.currentTime=target;
          });
        }
        if (video.seeking || video.readyState<2) return;
        lastTarget=target;
      }
      if (current()) await sendCapture(key,sampleImage(video,video.videoWidth,video.videoHeight));
    });
    return;
  }
  if (["image/gif","image/webp"].includes(file.type)&&window.ImageDecoder&&await ImageDecoder.isTypeSupported(file.type)) {
    const decoder=new ImageDecoder({data:await file.arrayBuffer(),type:file.type,preferAnimation:true});
    const frames=[], ends=[];
    let duration=0, ready=false, last=-1, started=0;
    const capture=mediaPump(key,()=>decoder.close(),async current=>{
      const config=params();
      if (!ready || !config) return;
      const phase=mediaPhase(config);
      if (phase===undefined) return;
      const elapsed=(performance.now()-started)*config.speed;
      const at=phase!==null ? phase*duration : config.loop===false ? Math.min(duration-1,elapsed) : elapsed%duration;
      let lo=0,hi=ends.length-1;
      while (lo<hi) { const mid=(lo+hi)>>1; if (at<ends[mid]) hi=mid; else lo=mid+1; }
      if (lo!==last && current()) { await sendCapture(key,frames[lo]); last=lo; }
    });
    try {
      await decoder.tracks.ready;
      for (let i=0;i<decoder.tracks.selectedTrack.frameCount;i++) {
        if (captures.get(key)!==capture) return;
        const {image}=await decoder.decode({frameIndex:i});
        try {
          frames.push(sampleImage(image,image.displayWidth,image.displayHeight));
          duration+=Math.max(1,(image.duration||100000)/1000); ends.push(duration);
        } finally { image.close(); }
      }
      ready=frames.length>0; started=performance.now(); capture.pump();
    } catch(error) {
      if (captures.get(key)===capture) { await stopCapture(key); throw error; }
    }
    return;
  }
  const image=await createImageBitmap(file);
  try { captures.set(key,{stop(){}}); await sendCapture(key,sampleImage(image,image.width,image.height)); }
  finally { image.close(); }
}
