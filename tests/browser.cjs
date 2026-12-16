const http = require("node:http");
function fetch(url, options={}) {
  return new Promise((resolve,reject) => {
    const request = http.request(url, {method: options.method ?? "GET", headers: {...options.headers,
      ...(options.body ? {"Content-Length":Buffer.byteLength(options.body)} : {})}}, response => {
      const parts = []; response.on("data", chunk=>parts.push(chunk));
      response.on("error",reject); response.on("end",()=>resolve({ok:response.statusCode<400,json:async()=>JSON.parse(Buffer.concat(parts).toString("utf8"))}));
    });
    request.on("error",reject); request.end(options.body);
  });
}
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const {spawn} = require("node:child_process");
const {setTimeout: pause} = require("node:timers/promises");

const portNumber = process.env.KD98_TEST_PORT || "52755";
const base = "http://127.0.0.1:" + portNumber;
const chrome = process.env.KD98_CHROME || path.join(process.env.ProgramFiles || "C:/Program Files","Google/Chrome/Application/chrome.exe");
const profile = fs.mkdtempSync(path.join(os.tmpdir(),"kd98-studio-browser-"));
// Studio runs against the simulated keyboard from fake_usb.py. Reports it would send are logged here.
const usbLog = path.join(profile, "usb.log");
const backend = spawn(process.env.KD98_PYTHON || "python", [path.join(__dirname,"fake_usb.py"), "--no-browser", "--port", portNumber,
  "--profile", path.join(profile, "studio.json")], {windowsHide:true, env:{...process.env, KD98_FAKE_USB_LOG:usbLog}});
const processUnderTest = spawn(chrome, ["--headless", "--disable-gpu", "--no-first-run",
  "--disable-background-networking", "--disable-extensions", "--remote-debugging-port=0", "--window-size=1440,900",
  "--user-data-dir=" + profile, "about:blank"], {windowsHide: true});
let chromeError = "";
processUnderTest.stderr.setEncoding("utf8").on("data", text => { chromeError += text; });
backend.stderr.setEncoding("utf8").on("data", text => { chromeError += text; });

async function until(action, timeout = 6000) {
  const deadline = Date.now() + timeout;
  do {
    try { const value = await action(); if (value) return value; } catch {}
    await pause(100);
  } while (Date.now() < deadline);
  throw new Error("Timed out waiting for browser or UI. " + chromeError.slice(-1800));
}

// First-run wizard, wheel settings and the Fn editor. Leaves the wizard closed and marked as done.
async function setupAndFn({cdp,evaluate,click,state}) {
  const text = selector => evaluate(`document.querySelector(${JSON.stringify(selector)}).textContent`);
  const keymap = async () => (await (await fetch(base + "/api/keymap")).json());
  const sent = () => fs.existsSync(usbLog) ? fs.readFileSync(usbLog,"utf8").trim().split(/\r?\n/).filter(Boolean) : [];
  const flag = (name,on) => on ? fs.writeFileSync(usbLog.replace(/\.log$/,"." + name),"") : fs.rmSync(usbLog.replace(/\.log$/,"." + name));
  const step = n => until(async () => (await text("#setup-count")) === `Шаг ${n} из 6`);
  const change = (selector,value) => evaluate(`(()=>{const el=document.querySelector(${JSON.stringify(selector)});
    el.value=${JSON.stringify(value)};el.dispatchEvent(new Event('change',{bubbles:true}));return true;})()`);
  const token = (await state()).token;
  const api = (name,data) => fetch(base + "/api/" + name,{method:"POST",
    headers:{"Content-Type":"application/json","X-KD98-Token":token},body:JSON.stringify(data)});
  const catalog = (await keymap()).catalog.keys;
  const hw = code => catalog.find(key => key.code === code).hw_index;
  // Every important control stays inside the window, also at 125% and 150% scaling.
  const sizes = [[1280,720,1],[1366,768,1],[1920,1080,1],[1280,720,1.25],[1920,1080,1.5],[1366,768,1.5]];
  const fits = async (dialog,controls) => {
    for (const [width,height,scale] of sizes) {
      await cdp("Emulation.setDeviceMetricsOverride",{width:Math.round(width/scale),height:Math.round(height/scale),deviceScaleFactor:scale,mobile:false});
      await pause(60);
      const problem = await evaluate(`(()=>{const inside=(r)=>r.width>0&&r.left>=0&&r.top>=0&&r.right<=innerWidth+.5&&r.bottom<=innerHeight+.5;
        const dialog=document.querySelector(${JSON.stringify(dialog)});
        if(!inside(dialog.getBoundingClientRect())) return 'dialog';
        if(document.documentElement.scrollWidth>innerWidth) return 'page width';
        for(const selector of ${JSON.stringify(controls)}){const el=document.querySelector(selector);
          if(el.hidden) continue; el.scrollIntoView({block:'nearest'});
          if(!inside(el.getBoundingClientRect())) return selector;
          const r=el.getBoundingClientRect(),top=document.elementFromPoint(r.left+r.width/2,r.top+r.height/2);
          if(top!==el&&!el.contains(top)) return selector+' is covered';}
        return '';})()`);
      assert.equal(problem,"",`${dialog} at ${width}x${height} scale ${scale}`);
    }
    await cdp("Emulation.setDeviceMetricsOverride",{width:1440,height:900,deviceScaleFactor:1,mobile:false});
  };
  await evaluate("window.asked=[];window.answer=false;window.confirm=text=>{window.asked.push(text);return window.answer};true");

  await step(1);
  await fits("#setup",["#setup-next","#setup-close","#setup-skip"]);
  await click("#setup-next");                                 // USB check against the simulated keyboard
  await step(2);
  assert.equal(await evaluate("document.querySelector('#setup-rgb').value"),"");
  const active = (await state()).active;
  await click("#setup-next");                                 // "leave as is" keeps the scene
  await step(3);
  assert.equal((await state()).active,active);

  // Wheel: nothing is on until the user applies it, and music is never preselected.
  assert.deepEqual(await evaluate("[...document.querySelectorAll('#setup-dial select')].map(el=>el.value)"),["off","off","off","off","off"]);
  assert.deepEqual(await evaluate("[...document.querySelectorAll('#setup-dial select')].map(el=>el.options.length)"),[13,9,11,8,2]);
  assert.match(await text("#dial-status"),/отключены/);
  await fits("#setup",["#dial-save","#dial-off","#dial-default","#setup-next","#setup-back"]);
  await click("#dial-default");
  assert.deepEqual(await evaluate("[...document.querySelectorAll('#setup-dial select')].map(el=>el.value)"),["off","light","off","scenes","off"]);
  await pause(150);
  assert.deepEqual((await keymap()).bindings.dial,{});
  await click("#dial-save");
  await until(async () => JSON.stringify((await keymap()).bindings.dial) === JSON.stringify({Shift:"light",Alt:"scenes"}));
  await until(async () => /Shift — яркость rgb, Alt — сменить сцену/.test(await text("#dial-status")));
  await click("#dial-off");                                   // "Отключить" takes effect at once
  await until(async () => JSON.stringify((await keymap()).bindings.dial) === "{}");
  await until(async () => /отключены/.test(await text("#dial-status")));
  // The menu list appears with the menu mode, is saved only when it differs from the default one, and is validated.
  assert.equal(await evaluate("document.querySelector('#dial-menu').hidden"),true);
  await evaluate("(()=>{const s=document.querySelector('#setup-dial select');s.value='menu';s.onchange();document.querySelector('[data-dial-menu=zoom]').checked=true;document.querySelector('[data-dial-menu=music]').checked=false;return true})()");
  assert.equal(await evaluate("document.querySelector('#dial-menu').hidden"),false);
  await fits("#setup",["#dial-save","#dial-off","#dial-default"]);
  await click("#dial-save");
  await until(async () => JSON.stringify((await keymap()).bindings.dial) === JSON.stringify({Wheel:"menu",menu:["volume","light","scenes","tabs","zoom"]}));
  await until(async () => /колесо без клавиш — меню функций\./.test(await text("#dial-status")));
  await click("#dial-off");
  await until(async () => JSON.stringify((await keymap()).bindings.dial) === "{}");
  assert.equal((await api("keymap-dial",{dial:{Wheel:"menu",menu:[]}})).ok,false);
  assert.equal((await api("keymap-dial",{dial:{Wheel:"menu",menu:["light","light"]}})).ok,false);
  assert.equal((await api("keymap-dial",{dial:{Wheel:"menu",menu:["off"]}})).ok,false);
  assert.equal((await api("keymap-dial",{dial:{Alt:"zoom"}})).ok,false);
  assert.equal((await api("keymap-dial",{dial:{Shift:"undo"}})).ok,false);
  assert.equal((await api("keymap-dial",{dial:{Shift:"volume"}})).ok,false);
  assert.equal((await api("keymap-dial",{dial:{Win:"light"}})).ok,false);
  assert.equal((await api("keymap-dial",{dial:{Tab:"light"}})).ok,false);
  assert.equal((await api("keymap-dial",{dial:{Shift:"tabs"}})).ok,false);
  await click("#setup-back");
  await step(2);
  await click("#setup-next");
  await step(3);
  await click("#setup-next");
  await step(4);

  // Fn suggestions are optional. With none chosen the wizard offers to leave the layer alone.
  assert.equal(await evaluate("document.querySelectorAll('#setup-combos input').length"),3);
  assert.equal(await evaluate("document.querySelectorAll('#setup-combos input:checked').length"),0);
  assert.equal(await text("#setup-next"),"Оставить как есть");
  for (const code of ["KeyJ","KeyP"]) await click(`#setup-combos input[data-hw="${hw(code)}"]`);
  assert.equal(await text("#setup-next"),"Сохранить и проверить");
  await click("#setup-next");
  await step(5);
  assert.match(await text("#setup-list"),/Fn \+ J → Калькулятор/);
  assert.match(await text("#setup-list"),/Fn \+ P → Print Screen/);
  await fits("#setup",["#setup-next","#setup-back","#setup-local"]);
  assert.deepEqual(sent(),[]);                                // the dry run sent nothing
  await click("#setup-next");                                 // user says no in the confirmation
  await until(async () => (await text("#setup-status")) === "Запись отменена.");
  assert.equal(await evaluate("window.asked.length"),1);
  assert.match(await evaluate("window.asked[0]"),/вне списка будут сброшены/);
  assert.deepEqual(sent(),[]);
  await evaluate("window.answer=true");
  await click("#setup-next");
  await step(6);
  let reports = sent();
  assert.equal(reports.length,13);
  assert.deepEqual([reports[0].slice(0,4),reports[1].slice(0,4),reports[11].slice(0,4),reports[12].slice(0,4)],["0418","0427","0402","04f0"]);
  let table = reports.slice(2,11).join("");
  assert.equal(table.length,576*2);
  assert.equal(table.substr(hw("KeyJ")*8,8),"03920100");
  assert.equal(table.substr(hw("KeyP")*8,8),"02004600");
  assert.equal(table.slice(-4),"aa55");
  assert.equal(table.replace(/0/g,"").length,"392124655".length + 2); // nothing else in the layer
  assert.match(await text("#setup-finish"),/Слой Fn записан/);
  await click("#setup-next");
  await until(() => evaluate("!document.querySelector('#setup').open"));
  assert.equal((await keymap()).bindings.wizardDone,true);

  // Started again from the header: saved combinations are shown and cannot be replaced here.
  await click("#setup-button");
  await step(1);
  await click("#setup-next"); await step(2);
  await click("#setup-next"); await step(3);
  await click("#setup-next"); await step(4);
  assert.equal(await evaluate(`[...document.querySelectorAll('#setup-combos input:disabled:checked')].map(el=>+el.dataset.hw).sort().join()`),
    [hw("KeyJ"),hw("KeyP")].sort().join());
  await click("#setup-next");                                 // nothing new chosen: finish without a write
  await step(6);
  assert.match(await text("#setup-finish"),/без изменений/);
  await click("#setup-next");
  await until(() => evaluate("!document.querySelector('#setup').open"));
  assert.equal(sent().length,13);

  // Fn editor.
  await click("#fn-button");
  await until(() => evaluate("document.querySelector('#fn-dialog').open"));
  assert.equal(await evaluate("document.querySelectorAll('#fn-list .fn-item').length"),2);
  // The cross removes a binding from the draft without selecting the key first, and it can be put back.
  const listed = (await keymap()).bindings.fn;
  await evaluate("document.querySelector('#fn-list .fn-drop').click()");
  await until(async () => Object.keys((await keymap()).bindings.fn).length === 1);
  await until(() => evaluate("document.querySelectorAll('#fn-list .fn-item').length === 1"));
  for (const [hw,action] of Object.entries(listed)) await api("keymap-bind",{layer:"fn",hw_index:Number(hw),action});
  await click(".fn-close-row button"); await click("#fn-button");
  await until(() => evaluate("document.querySelectorAll('#fn-list .fn-item').length === 2"));
  await fits("#fn-dialog",["#fn-write","#fn-dry","#fn-clear-layer","#fn-layer",".fn-close-row button"]);
  await cdp("Input.dispatchKeyEvent",{type:"rawKeyDown",code:"KeyS",key:"s",windowsVirtualKeyCode:83});
  await cdp("Input.dispatchKeyEvent",{type:"keyUp",code:"KeyS",key:"s",windowsVirtualKeyCode:83});
  await until(async () => (await text("#fn-selected")) === "Fn + S");
  // Typing inside a field does not pick another key.
  await evaluate(`document.querySelector('#fn-code').dispatchEvent(new KeyboardEvent('keydown',{code:'KeyP',key:'p',bubbles:true}));true`);
  assert.equal(await text("#fn-selected"),"Fn + S");
  // Switching the action type alone must not bind anything (it used to save "A").
  await evaluate("document.querySelector('#fn-advanced').open=true");
  await change("#fn-kind","key");
  await change("#fn-kind","media");
  await change("#fn-kind","mouse");
  await change("#fn-kind","key");
  await pause(300);
  assert.equal((await keymap()).bindings.fn[hw("KeyS")],undefined);
  await change("#fn-code","74");
  await until(async () => (await keymap()).bindings.fn[hw("KeyS")]?.code === 74);
  await change("#fn-kind","default");
  await until(async () => (await keymap()).bindings.fn[hw("KeyS")] === undefined);

  // Quick changes followed at once by "Записать": the write carries the last choice.
  await evaluate(`for (const id of ['print','calc','home','shot']) document.querySelector('[data-preset='+id+']').click();
    document.querySelector('#fn-write').click(); true`);
  await until(() => sent().length === 26);
  await until(async () => /Слой fn записан/.test(await text("#fn-status")));
  table = sent().slice(15,24).join("");
  assert.equal(table.substr(hw("KeyS")*8,8),"020a1600");
  assert.equal(table.substr(hw("KeyJ")*8,8),"03920100");
  assert.deepEqual((await keymap()).bindings.fn[hw("KeyS")],{kind:"key",code:22,shift:true,win:true});

  // The keyboard rejects commit: apply is not sent and the user is told where it stopped.
  flag("nak",true);
  await click("#fn-write");
  await until(async () => /шаге «commit»/.test(await text("#fn-status")));
  flag("nak",false);
  reports = sent();
  assert.equal(reports.length,38);
  assert.equal(reports.at(-1).slice(0,4),"0402");
  // HID owned by another program: nothing is sent.
  flag("busy",true);
  await click("#fn-write");
  await until(async () => /ничего не отправлено/.test(await text("#fn-status")));
  flag("busy",false);
  assert.equal(sent().length,38);

  // One confirmation, one transaction. A changed draft cancels a confirmation as well.
  let preview = await (await api("keymap-write",{layer:"fn",dryRun:true})).json();
  const write = {layer:"fn",dryRun:false,revision:preview.revision,confirm:preview.confirm};
  assert.equal((await api("keymap-write",{...write,confirm:undefined})).ok,false);
  preview = await (await api("keymap-write",{layer:"fn",dryRun:true})).json();
  Object.assign(write,{revision:preview.revision,confirm:preview.confirm});
  const twice = await Promise.all([api("keymap-write",write),api("keymap-write",write)]);
  assert.deepEqual(twice.map(answer => answer.ok).sort(),[false,true]);
  assert.equal(sent().length,51);
  preview = await (await api("keymap-write",{layer:"fn",dryRun:true})).json();
  assert.equal((await api("keymap-bind",{layer:"fn",hw_index:hw("KeyE"),action:{kind:"key",code:8,win:true}})).ok,true);
  assert.equal((await api("keymap-write",{layer:"fn",dryRun:false,revision:preview.revision,confirm:preview.confirm})).ok,false);
  assert.equal((await api("keymap-bind",{layer:"fn",hw_index:hw("KeyE"),action:{kind:"key",code:3}})).ok,false);
  assert.equal((await api("keymap-bind",{layer:"fn",hw_index:0,action:{kind:"disabled"}})).ok,false);
  assert.equal((await api("keymap-bind",{layer:"fn",hw_index:hw("KeyE"),action:"x"})).ok,false);
  assert.equal((await fetch(base + "/api/keymap-write",{method:"POST",headers:{"Content-Type":"application/json"},
    body:JSON.stringify({layer:"fn",dryRun:true})})).ok,false);
  assert.equal(sent().length,51);

  // Base asks one more question and stays unwritten when the user declines it.
  await change("#fn-layer","base");
  assert.equal(await text("#fn-write"),"Записать Base");
  await evaluate("window.asked=[];window.answer=true;window.confirm=text=>{window.asked.push(text);return !/Base — это/.test(text)};true");
  await click("#fn-write");
  await until(() => evaluate("window.asked.length === 3"));   // whole layer, empty layer, Base
  assert.match(await evaluate("window.asked[1]"),/Слой пуст/);
  await pause(200);
  assert.equal(sent().length,51);
  await change("#fn-layer","fn");
  await evaluate("document.querySelector('#fn-dialog').close();true");
  assert.equal((await (await fetch(base + "/docs/fn-remap.md")).ok),true);
}

async function test() {
  const port = await until(() => fs.readFileSync(path.join(profile, "DevToolsActivePort"), "utf8").split("\n")[0]);
  const targets = await (await fetch("http://127.0.0.1:" + port + "/json/list")).json();
  const socket = new WebSocket(targets[0].webSocketDebuggerUrl);
  await new Promise((resolve,reject) => {
    socket.addEventListener("open",resolve,{once:true});
    socket.addEventListener("error",reject,{once:true});
  });
  const pending = new Map(), exceptions = [];
  let next = 0;
  socket.addEventListener("message", event => {
    const message = JSON.parse(event.data);
    if (message.method === "Runtime.exceptionThrown") exceptions.push(message.params.exceptionDetails);
    const entry = pending.get(message.id);
    if (entry) {
      pending.delete(message.id);
      if (message.error) entry.reject(message.error);
      else entry.resolve(message.result);
    }
  });
  const cdp = (method,params = {}) => new Promise((resolve,reject) => {
    const id = ++next;
    pending.set(id,{resolve,reject});
    socket.send(JSON.stringify({id,method,params}));
  });
  const evaluate = async expression => {
    const value = await cdp("Runtime.evaluate",{expression,returnByValue:true,awaitPromise:true});
    if (value.exceptionDetails) throw Error(value.exceptionDetails.text + " " + value.exceptionDetails.exception?.description);
    return value.result?.value;
  };
  const element = selector => `document.querySelector(${JSON.stringify(selector)})`;
  const click = selector => evaluate(element(selector) + ".click(); true");
  const state = async () => (await fetch(base + "/api/state")).json();

  await cdp("Runtime.enable");
  await cdp("Page.enable");
  await cdp("Emulation.setDeviceMetricsOverride",{width:1440,height:900,deviceScaleFactor:1,mobile:false});
  await until(async () => (await fetch(base+"/api/state")).ok);
  await cdp("Page.navigate",{url:base + "/"});
  try {
    await until(() => evaluate("document.querySelectorAll('.key').length === 98 && !!document.querySelector('.key').style.getPropertyValue('--cap')"));
  } catch (error) {
    console.error(await evaluate("location.href+' '+document.querySelector('#notice')?.textContent"),
      exceptions.map(detail=> detail.exception?.description));
    throw error;
  }
  assert.equal(await evaluate("document.querySelectorAll('.effect-menu-button').length"),93);
  assert.equal(await evaluate("document.querySelectorAll('.scene-button').length"),34);
  assert.equal(await evaluate("document.querySelector('#color-mode').value"),"smooth");
  assert.equal(await evaluate("document.documentElement.scrollWidth <= window.innerWidth"),true);
  assert.equal(await evaluate("document.querySelector('.keyboard').getBoundingClientRect().width > 640"),true);

  await until(() => evaluate("document.querySelector('#setup').open"));
  await setupAndFn({cdp,evaluate,click,state});
  const original = await state();
  assert.equal((await fetch(base + "/kd98-studio.ico")).ok,true);
  assert.equal(original.library.filter(scene => scene.tags.includes("90 FPS")).length,5);
  assert.equal(original.library.filter(scene => scene.tags.includes("60 FPS")).length,29);
  await click('[data-scene="boreal-light"]');
  await until(async () => (await state()).usbFps === 60);
  // Keyboard memory: asked first, then the stock light-mode and colour tables go out and are confirmed.
  await evaluate("window.asked=[];window.answer=false;window.confirm=text=>{window.asked.push(text);return window.answer};true");
  const sent = () => fs.existsSync(usbLog) ? fs.readFileSync(usbLog,"utf8").trim().split(/\r?\n/).filter(Boolean) : [];
  const beforeSave = sent().length;
  await click('[data-pro="onboard"]');
  await until(() => evaluate("window.asked.length === 1"));
  assert.match(await evaluate("window.asked[0]"),/в память клавиатуры/);
  assert.equal(sent().slice(beforeSave).filter(report => /^04(13|23)/.test(report)).length,0);   // "no" sends nothing
  await evaluate("window.answer=true");
  await click('[data-pro="onboard"]');
  await until(() => evaluate("/подтвердила/.test(document.querySelector('#pro-dialog-body').textContent)"),15000);
  const saved = sent().slice(beforeSave);
  assert.deepEqual(saved.filter(report => /^04(13|23)/.test(report)).map(report => report.slice(0,4)),["0413","0423"]);
  assert.equal(saved.find(report => report.startsWith("80")).slice(28,32),"aa55");
  const unasked = await fetch(base + "/api/onboard",{method:"POST",headers:{"Content-Type":"application/json","X-KD98-Token":original.token},body:"{}"});
  assert.equal(unasked.ok,false);                                                               // no consent, no write
  await click('[data-pro="dialog-close"]');

  // Indicators: off by default, saved through the dialog, wrong values refused by the server.
  assert.deepEqual(original.overlay,{caps:false,layout:false,mic:false,volume:false,load:false,idleMinutes:0});
  await click('[data-pro="overlay"]');
  await evaluate("document.querySelector('[data-overlay=caps]').checked=true;document.querySelector('#overlay-idle').value='7';true");
  await click('[data-pro="save-overlay"]');
  await until(async () => (await state()).overlay.caps === true);
  assert.deepEqual((await state()).overlay,{caps:true,layout:false,mic:false,volume:false,load:false,idleMinutes:7});
  const refused = await fetch(base + "/api/overlay",{method:"POST",headers:{"Content-Type":"application/json","X-KD98-Token":original.token},
    body:JSON.stringify({overlay:{caps:"yes"}})});
  assert.equal(refused.ok,false);
  // Automation: the button only fills the list, twice gives no duplicates, and every rule names a scene of the library.
  await click('[data-pro="rules"]');
  await click('[data-pro="game-rules"]');
  await click('[data-pro="game-rules"]');
  const gameRules = JSON.parse(await evaluate("document.querySelector('#pro-json').value"));
  const byGame = Object.fromEntries(gameRules.map(rule => [rule.when[0].value,rule.scene]));
  assert.equal(gameRules.length,Object.keys(byGame).length);
  assert.equal(byGame["cs2.exe"],"game-hud");
  assert.equal(byGame["RustClient.exe"],"survival-hotbar");
  assert.equal(gameRules.every(rule => original.library.some(entry => entry.id === rule.scene)),true);
  assert.deepEqual((await state()).rules,[]);
  await click('[data-pro="diagnostics"]');
  const limit = element("#usb-fps-limit");
  await until(() => evaluate(`[${limit}.min,${limit}.max,${limit}.value].join('/') === '15/90/60'`));
  assert.equal(await evaluate(`!/FPS из/.test(${element("#diagnostic-text")}.textContent)`),true);
  await evaluate(`${limit}.value=15; ${limit}.dispatchEvent(new Event('input')); ${limit}.dispatchEvent(new Event('change')); true`);
  await until(async () => (await state()).usbFps===15);
  assert.equal(JSON.parse(fs.readFileSync(path.join(profile,"studio.json"),"utf8")).usbFps,15);
  await click('[data-pro="dialog-close"]');
  const service = async (endpoint,data) => {
    const result = await fetch(base + "/api/" + endpoint,{method:"POST",
      headers:{"Content-Type":"application/json","X-KD98-Token":original.token},body:JSON.stringify(data)});
    assert.equal(result.ok,true);
  };
  const edited = (await state()).scene;
  await service("scene", {...edited, name:"Северное сияние · тест"});
  assert.equal((await state()).usbFps,15);
  await click('[data-scene="spectral-turbine"]');
  await until(async () => (await state()).usbFps === 90);
  assert.equal(JSON.parse(fs.readFileSync(path.join(profile,"studio.json"),"utf8")).usbFps,90);

  await service("scene", {id:"editor-fixture",name:"Световой контур",layers:[
    {id:"base",kind:"solid",color:"#FFFFFF"},
    {id:"edge",kind:"contour",rainbow:true,width:2.7},
    {id:"water",kind:"ripple",color:"#00FFFF",life:950,width:1.1},
    {id:"rebound",kind:"bounce",color:"#FF00FF",life:1150,width:.8},
  ]});
  await until(() => evaluate("document.querySelector('#scene-name').value === 'Световой контур'"));
  assert.equal(await evaluate("document.querySelectorAll('.layer-row').length"),4);
  assert.equal(await evaluate("document.querySelectorAll('.track-row').length"),4);
  assert.equal(await evaluate("document.querySelector('#color-mode').value"),"exact");
  await until(() => evaluate("getComputedStyle(document.querySelector('[data-key=\"56\"]')).backgroundColor === 'rgb(255, 255, 255)'"));
  await service("transport",{at:750,play:false});
  await pause(180);
  if (process.env.KD98_SCREENSHOT) {
    const screenshot = await cdp("Page.captureScreenshot",{format:"png",fromSurface:true,captureBeyondViewport:false});
    fs.writeFileSync(process.env.KD98_SCREENSHOT,Buffer.from(screenshot.data,"base64"));
  }

  await cdp("Page.setDownloadBehavior",{behavior:"allow",downloadPath:profile});
  await click("#json-menu summary");
  await click('[data-action="template"]');
  const template = await until(() => JSON.parse(fs.readFileSync(path.join(profile,"KD98-Studio-effect-template.json"),"utf8")));
  assert.equal(template.format,"kd98-studio.scene");
  assert.equal(template.colorMode,"exact");
  assert.equal(template._guide.keyIndices.KeyG,original.keys.findIndex(key => key.code === "KeyG"));
  assert.ok(Number.isInteger(template._guide.keyIndices.NumpadEnter));
  assert.equal(Object.keys(template._guide.keyIndices).length,98);
  await evaluate(`(() => {
    const transfer = new DataTransfer();
    transfer.items.add(new File([${JSON.stringify(JSON.stringify(template))}],"template.json",{type:"application/json"}));
    const input = document.querySelector('#scene-file');
    input.files = transfer.files;
    input.dispatchEvent(new Event('change'));
    return true;
  })()`);
  await until(async () => (await state()).library.length === original.library.length + 2);
  await until(() => evaluate("document.querySelector('#scene-name').value==='Шаблон эффектов'"));
  await click('[data-scene="editor-fixture"]');
  await until(() => evaluate("document.querySelector('#scene-name').value==='Световой контур'"));
  await service("transport",{at:750,play:false});
  await pause(220);

  const before = await evaluate("[...document.querySelectorAll('.key')].map(key=>key.style.getPropertyValue('--led'))");
  await click("#sample-key");
  await until(async () => {
    const now = await evaluate("[...document.querySelectorAll('.key')].map(key=>key.style.getPropertyValue('--led'))");
    return now.filter((value,i) => value !== before[i]).length > 7;
  });
  await click('[data-select-layer="rebound"]');
  await evaluate("const trigger=document.querySelector('[data-field=trigger]');trigger.value='pick';trigger.dispatchEvent(new Event('change',{bubbles:true}));true");
  await click('[data-key="56"]');
  await until(async () => (await state()).scene.layers.find(layer=>layer.id==="rebound").sources.includes(56));
  await click("#finish-edit");
  await click('[data-layer-action="duplicate"]');
  await until(async () => (await state()).scene.layers.length === 5);
  await click('[data-layer-action="down"]');
  await click('[data-layer-action="remove"]');
  await until(async () => (await state()).scene.layers.length === 4);
  await click('.effect-menu-button[data-add="frames"]');
  await click('[data-key="56"]');
  await until(async () => (await state()).scene.layers.at(-1).frames[0].colors["56"] === "#00FFFF");
  await click('[data-frame-action="copy"]');
  await until(async () => (await state()).scene.layers.at(-1).frames.length === 2);
  await click("#finish-edit");
  await click('[data-track-frame="0"]');
  await pause(160);
  await click("#play");
  await until(() => evaluate("parseFloat(document.querySelector('#timecode').textContent.replace(',','.')) > .12"));
  await evaluate("document.querySelector('#effect-filter').value='group';document.querySelector('#effect-filter').dispatchEvent(new Event('input'));true");
  await click('.effect-menu-button[data-add="group"]');
  await evaluate("document.querySelector('#effect-filter').value='contour_chase';document.querySelector('#effect-filter').dispatchEvent(new Event('input'));true");
  await click('.effect-menu-button[data-add="contour_chase"]');
  await until(async () => (await state()).scene.layers.at(-1)?.children?.[0]?.kind==="contour_chase");
  assert.equal(await evaluate("document.querySelectorAll('.layer-row[style*=\"--indent:1\"]').length"),1);
  await click('[data-pro="stop-add"]');
  await until(async () => (await state()).scene.layers.at(-1).children[0].palette.length===2);
  await evaluate("document.body.dispatchEvent(new KeyboardEvent('keydown',{bubbles:true,code:'KeyZ',ctrlKey:true}));true");
  await until(async () => !(await state()).scene.layers.at(-1).children[0].palette);
  await evaluate("document.body.dispatchEvent(new KeyboardEvent('keydown',{bubbles:true,code:'KeyY',ctrlKey:true}));true");
  await until(async () => (await state()).scene.layers.at(-1).children[0].palette.length===2);
  await click('#compare');
  await until(async () => !(await state()).scene.layers.at(-1).children[0].palette);
  await click('#compare');
  await until(async () => (await state()).scene.layers.at(-1).children[0].palette.length===2);
  await click('[data-pro="quick"]');
  assert.equal(await evaluate("document.querySelector('#pro-dialog').open"),true);
  await click('[data-pro="dialog-close"]');
  await evaluate("document.querySelector('#effect-filter').value='custom_shader';document.querySelector('#effect-filter').dispatchEvent(new Event('input'));true");
  await click('.effect-menu-button[data-add="custom_shader"]');
  await evaluate(`(() => {
    const field=document.querySelector('[data-field=shader_language]');field.value='js';field.dispatchEvent(new Event('change',{bubbles:true}));
    const code=document.querySelector('[data-pro-str=shader]');code.value='function render(x,y,_,t,state) { return [0,1,0,1]; }';
    code.dispatchEvent(new Event('change',{bubbles:true}));return true;
  })()`);
  await click('[data-pro="shader-run"]');
  await until(() => evaluate("getComputedStyle(document.querySelector('[data-key=\"56\"]')).backgroundColor === 'rgb(0, 255, 0)'"));
  await click('[data-pro="shader-stop"]');
  await evaluate("document.querySelector('#effect-filter').value='media_gif';document.querySelector('#effect-filter').dispatchEvent(new Event('input'));true");
  await click('.effect-menu-button[data-add="media_gif"]');
  await click('[data-pro="media"]');
  await evaluate(`(async () => {
    const canvas=document.createElement('canvas');canvas.width=20;canvas.height=20;
    const ctx=canvas.getContext('2d');ctx.fillStyle='#FF00FF';ctx.fillRect(0,0,20,20);
    const blob=await new Promise(resolve=>canvas.toBlob(resolve,'image/png'));
    const transfer=new DataTransfer();transfer.items.add(new File([blob],'t.png',{type:'image/png'}));
    const input=document.querySelector('#media-file');input.files=transfer.files;input.dispatchEvent(new Event('change'));return true;
  })()`);
  await until(() => evaluate("getComputedStyle(document.querySelector('[data-key=\"56\"]')).backgroundColor === 'rgb(255, 0, 255)'"));
  await click('[data-pro="media-stop"]');
  await service("transport",{at:0,play:false});
  const gif=Buffer.from("47494638396101000100800000ff000000ff0021f904000a0000002c000000000100010000020244010021f904001e0000002c00000000010001000002024c01003b","hex");
  const loadClip = async (bytes,type,name) => {
    await evaluate(`(async()=>{const bytes=Uint8Array.from(atob(${JSON.stringify(bytes.toString("base64"))}),v=>v.charCodeAt(0));
      await loadMedia(new File([bytes],${JSON.stringify(name)},{type:${JSON.stringify(type)}}),selected()); return true;})()`);
  };
  const keyColor=()=>evaluate("getComputedStyle(document.querySelector('[data-key=\x2256\x22]')).backgroundColor");
  await loadClip(gif,"image/gif","timing.gif");
  await until(async()=>await keyColor()==="rgb(255, 0, 0)");
  const duration=(await state()).scene.duration;
  await service("transport",{at:duration*.3,play:false});
  await until(async()=>await keyColor()==="rgb(0, 255, 0)");
  await service("transport",{at:duration*.1,play:false});
  await until(async()=>await keyColor()==="rgb(255, 0, 0)");
  await click('[data-pro="media-stop"]');
  if (process.env.KD98_TIMING_VIDEO) {
    await evaluate("window.testVideo=null;const originalCreate=document.createElement.bind(document);document.createElement=(...a)=>{const el=originalCreate(...a);if(a[0]==='video') window.testVideo=el;return el;};true");
    await loadClip(fs.readFileSync(process.env.KD98_TIMING_VIDEO),"video/mp4","timing.mp4");
    for (const at of [.3,.8,.15]) {
      await service("transport",{at:duration*at,play:false});
      await until(()=>evaluate(`testVideo && testVideo.readyState>=2 && !testVideo.seeking &&
        Math.abs(testVideo.currentTime/testVideo.duration-${at})<.01`));
    }
    await click('[data-pro="media-stop"]');
  }
  await evaluate(`(async()=>{
    loadScene(await post('scene',{id:id(),name:'Timing',duration:10000,layers:[
      {kind:'group',children:[{kind:'frames',frames:[0,9000,9001,9999].map(at=>({at,colors:{'0':'#FF0000'}}))}]},
      {kind:'wave'}]}));
    const el=document.querySelector('#duration');el.value=.5;el.dispatchEvent(new Event('change'));
    return true;})()`);
  await until(async()=>{
    const current=(await state()).scene;
    return current.name==="Timing" && current.duration===500 &&
      JSON.stringify(current.layers[0].children[0].frames.map(f=>f.at))==="[0,450,451,499]";
  });
  await evaluate(`(()=>{const el=document.querySelector('[data-field=clock]');el.value='continuous';
    el.dispatchEvent(new Event('change',{bubbles:true}));const seconds=document.querySelector('[data-period-seconds]');
    seconds.value=120;seconds.dispatchEvent(new Event('change',{bubbles:true}));return true;})()`);
  await until(async()=> (await state()).scene.layers[1].period_ms===120000);
  await evaluate(`(()=>{const el=document.querySelector('[data-field=blend]');el.value='replace';
    el.dispatchEvent(new Event('change',{bubbles:true}));return true;})()`);
  await until(async()=> (await state()).scene.layers[1].blend==="replace");
  assert.equal(await evaluate("document.querySelector('[data-range=opacity]').parentElement.textContent.includes('Яркость слоя')"),true);
  const gsi=await fetch(base + "/gsi",{method:"POST",headers:{"Content-Type":"application/json"},
    body:JSON.stringify({auth:{token:original.gameToken},player:{state:{health:65,armor:70}}})});
  assert.equal(gsi.ok,true);
  const form = await cdp("Emulation.setDeviceMetricsOverride",{width:780,height:780,deviceScaleFactor:1,mobile:false});
  await pause(100);
  assert.equal(await evaluate("document.documentElement.scrollWidth <= window.innerWidth"),true);
  assert.deepEqual(exceptions,[]);
  await service("scene",original.scene);
  await service("quit",{});
  socket.close();
  console.log("PASS: Chrome UI, setup wizard, wheel settings, Fn editor on a simulated keyboard, overlap, layer clocks, nested keyframe resizing, JS shader, PNG/GIF/MP4 media, and local GSI.");
}

test().catch(error => { console.error(error); process.exitCode = 1; }).finally(() => {
  processUnderTest.kill();
  if (process.exitCode) backend.kill();
});
