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
const backend = spawn(process.env.KD98_PYTHON || "python", [path.join(__dirname,"../studio/studio.py"), "--no-browser", "--port", portNumber,
  "--profile", path.join(profile, "studio.json")], {windowsHide:true});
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
  assert.equal(await evaluate("document.querySelectorAll('.scene-button').length"),31);
  assert.equal(await evaluate("document.querySelector('#color-mode').value"),"smooth");
  assert.equal(await evaluate("document.documentElement.scrollWidth <= window.innerWidth"),true);
  assert.equal(await evaluate("document.querySelector('.keyboard').getBoundingClientRect().width > 640"),true);

  const original = await state();
  assert.equal((await fetch(base + "/kd98-studio.ico")).ok,true);
  assert.equal(original.library.filter(scene => scene.tags.includes("90 FPS")).length,5);
  assert.equal(original.library.filter(scene => scene.tags.includes("60 FPS")).length,26);
  await click('[data-scene="boreal-light"]');
  await until(async () => (await state()).usbFps === 60);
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
  const screenshot = await cdp("Page.captureScreenshot",{format:"png",fromSurface:true,captureBeyondViewport:false});
  if (process.env.KD98_SCREENSHOT) fs.writeFileSync(process.env.KD98_SCREENSHOT,Buffer.from(screenshot.data,"base64"));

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
  console.log("PASS: Chrome UI, overlap, layer clocks, nested keyframe resizing, JS shader, PNG/GIF/MP4 media, and local GSI.");
}

test().catch(error => { console.error(error); process.exitCode = 1; }).finally(() => {
  processUnderTest.kill();
  if (process.exitCode) backend.kill();
});
