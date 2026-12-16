/* Fn / Base keymap editor for KD98 Studio */
(() => {
  const $ = (id) => document.getElementById(id);
  let token = null;
  let layer = "fn";
  let selectedHw = null;
  let snapshot = null;
  let saving = Promise.resolve();
  let saveError = null;
  function changeDraft(path, data) {
    const operation = saving.then(async () => {
      snapshot = await api(path, data);
      saveError = null;
      renderBoard();
      if (layer === data.layer && (selectedHw === data.hw_index || path === "keymap-clear")) {
        fillForm(snapshot.bindings[layer][selectedHw]);
      }
      notice("Черновик сохранён. Для переноса на KD98 нажми «Записать».");
    });
    saving = operation.catch(error => {
      saveError = error;
      notice(error.message,false);
    });
  }

  async function checkDraft() {
    await saving;
    if (saveError) throw saveError;
    return api("keymap-write",{layer,dryRun:true});
  }


  async function api(path, data) {
    const opts = data === undefined
      ? {}
      : { method: "POST", headers: { "Content-Type": "application/json", "X-KD98-Token": token }, body: JSON.stringify(data) };
    const response = await fetch(path.startsWith("/api/") ? path : "/api/" + path, opts);
    const body = await response.json();
    if (!response.ok) throw new Error(body.error || "Ошибка запроса");
    return body;
  }

  function notice(text, ok = true) {
    const el = $("fn-dialog").open ? $("fn-status") : $("notice");
    if (!el) return;
    el.hidden = false;
    el.textContent = text;
    el.classList.toggle("error", !ok);
    if (el.id === "fn-status") return;
    clearTimeout(notice._t);
    notice._t = setTimeout(() => { el.hidden = true; }, 4200);
  }

  function actionLabel(action) {
    // Show the plain name of a known action instead of a key code.
    const same = other => other.kind === action?.kind && other.code === action.code && other.usage === action.usage &&
      ["ctrl","shift","alt","win"].every(name => !!other[name] === !!action[name]);
    const found = Object.values(presets).find(([,other]) => same(other));
    if (found) return found[0];
    if (!action || action.kind === "default") return "по умолчанию";
    if (action.kind === "disabled") return "выкл";
    if (action.kind === "key") {
      const name = (snapshot.catalog.hidKeys.find((k) => k.code === action.code) || {}).name || ("0x" + Number(action.code).toString(16));
      const mods = [action.ctrl && "Ctrl", action.shift && "Shift", action.alt && "Alt", action.win && "Win"].filter(Boolean);
      return [...mods, name].join("+");
    }
    if (action.kind === "media") {
      return (snapshot.catalog.media.find((m) => m.usage === action.usage) || {}).name || ("media " + action.usage);
    }
    if (action.kind === "mouse") return "мышь:" + (action.mouse || "?");
    return action.kind;
  }

  function renderBoard() {
    const board = $("fn-board");
    $("fn-write").textContent = layer === "fn" ? "Записать Fn" : "Записать Base";
    $("fn-advanced").inert = selectedHw == null;
    $("fn-reset-key").disabled = selectedHw == null;
    for (const button of $("fn-quick").children) {
      button.disabled = selectedHw == null;
      const current = snapshot.bindings[layer][selectedHw];
      button.setAttribute("aria-pressed", !!current && actionLabel(current) === actionLabel(presets[button.dataset.preset][1]));
    }
    if (!board || !snapshot) return;
    board.innerHTML = "";
    const bindings = snapshot.bindings[layer] || {};
    const list = $("fn-list");
    list.replaceChildren();
    for (const key of snapshot.catalog.keys) {
      const action = bindings[key.hw_index];
      if (!action) continue;
      const chip = document.createElement("button");
      chip.textContent = (layer === "fn" ? "Fn + " : "") + key.label + " → " + actionLabel(action);
      chip.title = "Изменить назначение";
      chip.onclick = () => board.querySelector('[data-hw="' + key.hw_index + '"]').click();
      // Removing needs no selection on the board first.
      const drop = document.createElement("button");
      drop.className = "fn-drop";
      drop.textContent = "×";
      drop.title = "Убрать это назначение из черновика";
      drop.setAttribute("aria-label", "Убрать " + chip.textContent);
      drop.onclick = () => changeDraft("keymap-bind", {layer, hw_index:key.hw_index, action:{kind:"default"}});
      const item = document.createElement("span");
      item.className = "fn-item";
      item.append(chip, drop);
      list.append(item);
    }
    if (list.childElementCount) {
      const note = document.createElement("small");
      note.textContent = "× убирает назначение. После правок нажми «Записать» — без этого клавиатура останется прежней.";
      list.append(note);
    }
    if (!list.childElementCount) list.textContent = "Пустой слой · выбери клавишу на схеме";
    $("fn-log").textContent = "";
    $("fn-status").textContent = "";
    for (const key of snapshot.catalog.keys) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "fn-key";
      btn.style.left = key.x + "px";
      btn.style.top = key.y + "px";
      btn.style.width = key.w + "px";
      btn.style.height = key.h + "px";
      btn.dataset.hw = key.hw_index;
      btn.title = `${key.label} · hw ${key.hw_index}`;
      const bound = bindings[String(key.hw_index)];
      btn.textContent = key.label;
      if (bound) {
        const small = document.createElement("small");
        small.textContent = actionLabel(bound);
        btn.title += " · " + small.textContent;
        btn.append(small);
      }
      if (bound) btn.classList.add("mapped");
      if (selectedHw === key.hw_index) btn.classList.add("sel");
      btn.onclick = () => {
        selectedHw = key.hw_index;
        $("fn-selected").textContent = (layer === "fn" ? "Fn + " : "") + key.label;
        renderBoard();
        fillForm(bound);
      };
      board.appendChild(btn);
    }
  }

  function fillForm(action) {
    const kind = (action && action.kind) || "default";
    $("fn-kind").value = kind;
    // An empty choice is never saved: switching the action type must not bind a default key.
    $("fn-code").value = action && action.code != null ? String(action.code) : "";
    $("fn-media").value = action && action.usage != null ? String(action.usage) : "";
    $("fn-mouse").value = (action && action.mouse) || "";
    $("fn-ctrl").checked = !!(action && action.ctrl);
    $("fn-shift").checked = !!(action && action.shift);
    $("fn-alt").checked = !!(action && action.alt);
    $("fn-win").checked = !!(action && action.win);
    syncKindVisibility();
  }

  function syncKindVisibility() {
    const kind = $("fn-kind").value;
    $("fn-key-opts").hidden = kind !== "key";
    $("fn-media-opts").hidden = kind !== "media";
    $("fn-mouse-opts").hidden = kind !== "mouse";
  }

  function currentAction() {
    const kind = $("fn-kind").value;
    if (kind === "default") return { kind: "default" };
    if (kind === "disabled") return { kind: "disabled" };
    if ($({key:"fn-code", media:"fn-media", mouse:"fn-mouse"}[kind])?.value === "") return null;
    if (kind === "key") {
      return {
        kind: "key",
        code: Number($("fn-code").value),
        ctrl: $("fn-ctrl").checked,
        shift: $("fn-shift").checked,
        alt: $("fn-alt").checked,
        win: $("fn-win").checked,
      };
    }
    if (kind === "media") return { kind: "media", usage: Number($("fn-media").value) };
    if (kind === "mouse") return { kind: "mouse", mouse: $("fn-mouse").value };
    return { kind: "default" };
  }

  async function refresh() {
    snapshot = await api("/api/keymap");
    token = token || (await api("/api/state")).token;
    $("fn-layer").value = layer;
    $("fn-notes").textContent = snapshot.catalog.notes;
    const hid = $("fn-code");
    if (snapshot.recovered) notice(snapshot.recovered, false);
    if (!hid.options.length) {
      hid.add(new Option("— выбери клавишу —", ""));
      for (const item of snapshot.catalog.hidKeys) {
        const opt = document.createElement("option");
        opt.value = item.code;
        opt.textContent = item.name;
        hid.appendChild(opt);
      }
    }
    const media = $("fn-media");
    if (!media.options.length) {
      media.add(new Option("— выбери команду —", ""));
      for (const item of snapshot.catalog.media) {
        const opt = document.createElement("option");
        opt.value = item.usage;
        opt.textContent = item.name;
        media.appendChild(opt);
      }
    }
    renderBoard();
  }

  async function openPanel() {
    await saving;
    saveError = null;
    const state = await api("/api/state");
    token = state.token;
    await refresh();
    fillForm(snapshot.bindings[layer][selectedHw]);
    $("fn-dialog").showModal();
  }

  function summary(bindings, target) {
    return snapshot.catalog.keys.filter(k => bindings[k.hw_index])
      .map(k => (target === "fn" ? "Fn + " : "") + k.label + " → " + actionLabel(bindings[k.hw_index]))
      .join("  ·  ") || "Пустой слой — сброс всех назначений";
  }

  async function commit(preview) {
    const {layer, revision, bindings} = preview;
    const empty = !Object.keys(bindings).length;
    if (!confirm("Перезаписать весь слой " + layer + " на KD98?\n" + summary(bindings, layer) +
      "\nНазначения вне списка будут сброшены. Прежний слой с клавиатуры не читается, его копии нет." +
      "\nЗапись занимает около десяти секунд: клавиатуре нужна пауза после потока RGB. Подсветка вернётся сама.")) return false;
    // Proven on a KD98: plain keys and launcher keys in slots below 64. One entry outside that
    // (Fn + L -> Win + E, slot 64) switched the whole layer off, and the cause is not known.
    const unproven = Object.entries(bindings).some(([slot, a]) => Number(slot) >= 64 ||
      a.kind === "key" && (a.ctrl || a.shift || a.alt || a.win || a.code >= 0xE0));
    if (unproven && !confirm("В слое есть назначения, которые на KD98 не проверены: сочетания с Ctrl, Shift, Alt, Win " +
      "или клавиши правой и нижней части клавиатуры. Одно такое назначение (Fn + L → Win + E) отключило все " +
      "назначения слоя, пока его не убрали. Если после записи Fn перестанет работать, убери их и запиши слой снова. Продолжить?")) return false;
    if (empty && !confirm("Слой пуст. Запись сбросит все назначения этого слоя на клавиатуре. Продолжить?")) return false;
    if (layer === "base" && !confirm("Base — это обычные клавиши без Fn. Их прежние назначения будут заменены, " +
      "а восстановить их из Studio нельзя. Продолжить?")) return false;
    return api("keymap-write", {layer, revision, confirm:preview.confirm, dryRun:false,
      confirmEmpty:empty, confirmBase:layer === "base"});
  }

  const modes = {
    off:["Отключено",""],
    light:["Яркость RGB","Темнее / ярче   ·   Нажатие — выключить или вернуть свет"],
    music:["Музыка","Предыдущий / следующий трек   ·   Нажатие — пауза"],
    scenes:["Сменить сцену","Листать избранное (от двух сцен) или все   ·   Нажатие — пауза"],
    timeline:["Позиция в сцене","Назад / вперёд на 0,25 с   ·   Нажатие — пауза"],
    menu:["Меню функций","Поворот — текущая функция   ·   Нажатие — следующая, название появится на экране. Если колесо не нажимается, поставь на Ctrl «Выбор функции колеса»"],
    tabs:["Вкладки","Предыдущая / следующая вкладка в активном окне"],
    zoom:["Масштаб","Мельче / крупнее в активном окне   ·   Нажатие — 100%"],
    hscroll:["Прокрутка вбок","Влево / вправо под курсором: таблицы, монтаж, широкие страницы"],
    seek:["Перемотка","Стрелки влево / вправо в активном окне: видео, плеер   ·   Нажатие — пробел, пуск / пауза"],
    undo:["Отмена и повтор","Назад — отменить (Ctrl+Z), вперёд — повторить (Ctrl+Y)"],
    desktops:["Рабочие столы","Предыдущий / следующий рабочий стол Windows   ·   Нажатие — все окна"],
    tv:["Громкость ТВ (Flingport)","Тише / громче на телевизоре через запущенный Flingport   ·   Нажатие — пуск / пауза"],
    pick:["Выбор функции колеса","Для колеса, которое не нажимается: держи клавишу и крути — выбираешь функцию, отпусти — колесо без клавиш выполняет её"]
  };
  // Mirrors ALLOWED in studio_dial.py: a mode that sends keys is offered only where the held key does not change its meaning.
  const basic = ["off","light","music","timeline","scenes","menu","tv","pick"];
  const rows = {Wheel:Object.keys(modes).filter(mode => mode !== "pick"), Ctrl:[...basic,"tabs","zoom","undo"], Shift:[...basic,"hscroll"], Alt:basic, Tab:["off","tabs"]};
  const allowed = name => rows[name];
  const menuNames = {volume:"Громкость",light:"Яркость RGB",scenes:"Сцены",tabs:"Вкладки",music:"Музыка",zoom:"Масштаб",
    hscroll:"Прокрутка вбок",seek:"Перемотка",undo:"Отмена и повтор",desktops:"Рабочие столы",tv:"Громкость ТВ"};
  const menuDefault = ["volume","light","scenes","tabs","music"];
  const presets = {
    print:["Print Screen",{kind:"key",code:70}],
    calc:["Калькулятор",{kind:"media",usage:402}],
    home:["Home · начало строки",{kind:"key",code:74}],
    end:["End · конец строки",{kind:"key",code:77}],
    shot:["Снимок области",{kind:"key",code:22,shift:true,win:true}],
    clip:["История буфера",{kind:"key",code:25,win:true}],
    explorer:["Проводник",{kind:"media",usage:404}],
    task:["Диспетчер задач",{kind:"key",code:41,ctrl:true,shift:true}],
    reopen:["Вернуть вкладку",{kind:"key",code:23,ctrl:true,shift:true}],
    search:["Поиск Windows",{kind:"key",code:22,win:true}],
    desktop:["Показать рабочий стол",{kind:"key",code:7,win:true}],
    lock:["Заблокировать ПК",{kind:"key",code:15,win:true}]
  };

  function dialControls(settings) {
    const fields = {};
    const panel = $("setup-dial");
    panel.replaceChildren();
    for (const name of ["Wheel","Shift","Ctrl","Alt","Tab"]) {
      const row = document.createElement("label");
      const key = document.createElement("kbd");
      key.textContent = name === "Wheel" ? "Колесо без клавиш" : name + " + колесо";
      const field = fields[name] = document.createElement("select");
      const hint = document.createElement("small");
      for (const value of allowed(name)) field.add(new Option(modes[value][0],value));
      field.onchange = () => {
        hint.textContent = modes[field.value][1] + (name === "Wheel" && field.value !== "off"
          ? "   ·   Пока режим включён, клавиши громкости других устройств не работают" +
            (field.value === "menu" ? " (в пункте «Громкость» — только их Mute)" : "") : "");
        hint.hidden = !hint.textContent;
        showMenu();
      };
      row.append(key,field,hint);
      panel.append(row);
    }
    // What the menu mode cycles through. Shown only while some row uses the menu.
    const menu = $("dial-menu"), boxes = {};
    menu.replaceChildren(Object.assign(document.createElement("span"),{textContent:"В меню функций:"}));
    for (const [value,title] of Object.entries(menuNames)) {
      const chip = document.createElement("label");
      const box = boxes[value] = Object.assign(document.createElement("input"),{type:"checkbox"});
      box.dataset.dialMenu = value;
      chip.append(box,title);
      menu.append(chip);
    }
    function showMenu() { menu.hidden = !Object.values(fields).some(field => field.value === "menu"); }
    function fill(values) {
      const chosen = values.menu || menuDefault;
      for (const [value,box] of Object.entries(boxes)) box.checked = chosen.includes(value);
      for (const [name,field] of Object.entries(fields)) {
        field.value = values[name] || "off";
        field.onchange();
      }
    }
    function describe(values) {
      const active = Object.entries(values || {}).filter(([name,mode]) => name !== "menu" && mode && mode !== "off")
        .map(([name,mode]) => (name === "Wheel" ? "колесо без клавиш" : name) + " — " + modes[mode][0].toLowerCase());
      return active.length ? "Сейчас работает: " + active.join(", ") + "." : "Все режимы колеса отключены. Колесо меняет только громкость.";
    }
    fill(settings);
    $("dial-status").textContent = describe(settings);
    $("dial-default").onclick = () => {
      fill({Shift:"light",Ctrl:"off",Alt:"scenes"});
      $("dial-status").textContent = "Выбраны рекомендуемые режимы. Нажми «Применить».";
    };
    const save = async () => {
      const dial = Object.fromEntries(Object.entries(fields).map(([name,field]) => [name,field.value]));
      const chosen = Object.keys(boxes).filter(value => boxes[value].checked);
      if (!chosen.length) { $("dial-status").textContent = "Оставь в меню хотя бы одну функцию."; return; }
      if (chosen.join() !== menuDefault.join()) dial.menu = chosen;
      snapshot = await api("keymap-dial",{dial});
      fill(snapshot.bindings.dial || {});
      $("dial-status").textContent = describe(snapshot.bindings.dial);
    };
    // Switching everything off is always safe, so it is applied at once.
    return {save, off: () => { fill({}); return save(); }};
  }

  async function wizard(auto = false, initial = 0) {
    await saving;
    const dialog = $("setup");
    const draft = await api("keymap");
    if (auto && (draft.bindings.wizardDone || document.querySelector("dialog[open]"))) return;
    const state = await api("state");
    token = state.token;
    snapshot = draft;
    const rgb = $("setup-rgb");
    rgb.replaceChildren(new Option("Оставить как есть", ""));
    for (const item of state.library) rgb.add(new Option(item.name, item.id));
    let animation, generation = 0;
    async function showPreview() {
      const current = ++generation;
      clearInterval(animation);
      const canvas = $("setup-preview");
      const ctx = canvas.getContext("2d");
      ctx.clearRect(0,0,canvas.width,canvas.height);
      const id = rgb.value || state.active;
      try {
        const {frames} = await api("preview?id=" + encodeURIComponent(id));
        if (current !== generation || step !== 1 || !dialog.open) return;
        let n = 0;
        const draw = () => {
          const data = atob(frames[n++ % frames.length]);
          draft.catalog.keys.forEach((k,i) => {
            const color = [0,1,2].map(j=>data.charCodeAt(3*i+j));
            ctx.fillStyle = "rgb(" + color.join(",") + ")";
            ctx.beginPath();
            ctx.roundRect(k.x+9,k.y+8,k.w,k.h,5);
            ctx.fill();
          });
        };
        draw();
        if (!matchMedia("(prefers-reduced-motion: reduce)").matches) animation = setInterval(draw,220);
      } catch (e) { if (step === 1) status.textContent = e.message; }
    }
    rgb.onchange = () => {
      const palette = $("setup-palette");
      palette.replaceChildren();
      for (const color of state.library.find(item => item.id === (rgb.value || state.active))?.palette || []) {
        const part = document.createElement("span");
        part.style.backgroundColor = color;
        palette.append(part);
      }
      showPreview();
    };
    const saveDial = dialControls(draft.bindings.dial || {});
    const combos = $("setup-combos");
    combos.replaceChildren();
    const suggestions = [
      ["KeyJ","calc"], ["KeyP","print"], ["KeyE","explorer"]
    ];
    const applied = new Set();
    for (const [code, choice] of suggestions) {
      const key = draft.catalog.keys.find(k => k.code === code);
      const old = draft.bindings.fn[key.hw_index];
      const label = document.createElement("label");
      const check = document.createElement("input");
      check.type = "checkbox";
      check.dataset.hw = key.hw_index;
      check.value = choice;
      check.disabled = check.checked = !!old;
      const cap = document.createElement("kbd");
      cap.textContent = "Fn + " + key.label;
      const title = document.createElement("span");
      title.textContent = old ? actionLabel(old) : presets[choice][0];
      if (old) { label.title = "Уже назначено. Изменить или убрать можно кнопкой «Fn-клавиши»."; title.textContent += " · уже назначено, убрать — в «Fn-клавиши»"; }
      label.append(check, cap, title);
      combos.append(label);
    }
    function hasChoices() {
      return !!combos.querySelector("input:checked:not(:disabled)") || applied.size > 0;
    }
    let step = initial, preview, busy = false, written = false;
    const next = $("setup-next"), back = $("setup-back"), status = $("setup-status");
    function render() {
      [...dialog.querySelectorAll("section")].forEach((el,i) => el.hidden = i !== step);
      $("setup-count").textContent = "Шаг " + (step + 1) + " из 6";
      next.textContent = ["Проверить USB","Далее","Далее","Сохранить и проверить","Записать Fn","Закрыть"][step];
      if (step === 3 && !hasChoices()) next.textContent = "Оставить как есть";
      back.hidden = step === 0 || step === 5;
      [...$("setup-steps").children].forEach((el,i) => {
        el.classList.toggle("passed",i < step && initial === 0);
        if (i === step) el.setAttribute("aria-current","step");
        else el.removeAttribute("aria-current");
      });
      if (step === 1) rgb.onchange();
      else clearInterval(animation);
      dialog.scrollTop = 0;
      $("setup-skip").hidden = step > 0;
      $("setup-close").hidden = step === 5;
      status.textContent = "";
    }
    for (const [id, action] of [["dial-save", saveDial.save], ["dial-off", saveDial.off]]) {
      $(id).onclick = async () => {
        if (busy) return;
        busy = true;
        status.textContent = "";
        try { await action(); }
        catch (e) { status.textContent = e.message; }
        finally { busy = false; }
      };
    }
    let last = null;
    const timer = setInterval(async () => {
      if (step !== 2 || !dialog.open) return;
      try {
        const info = await api("dial");
        const message = info.error || info.last;
        // The first answer only sets the baseline, so the summary of modes stays visible.
        if (last !== null && message && message !== last) $("dial-status").textContent = message;
        last = message || "";
      } catch {}
    },500);
    dialog.onclose = () => {clearInterval(timer); clearInterval(animation);};
    $("setup-local").onclick = $("setup-skip").onclick = async () => {
      if (busy) return;
      busy = true;
      next.disabled = $("setup-skip").disabled = true;
      try {
        await api("keymap-complete", {});
        if (step === 4) {
          $("setup-finish").textContent = "Черновик сохранён на ПК. Записи в память не было.";
          step = 5;
          render();
        } else dialog.close();
      } catch (e) { status.textContent = e.message; }
      finally { busy = false; next.disabled = $("setup-skip").disabled = false; }
    };
    combos.onchange = () => { next.textContent = hasChoices() ? "Сохранить и проверить" : "Оставить как есть"; };
    back.onclick = () => {
      step--;
      render();
    };
    dialog.oncancel = e => { if (busy) e.preventDefault(); };
    $("setup-close").onclick = () => dialog.close();
    next.onclick = async () => {
      if (busy) return;
      busy = true;
      next.disabled = back.disabled = $("setup-close").disabled = true;
      status.textContent = "Подожди…";
      try {
        if (step === 0) await api("keymap-probe",{});
        if (step === 1 && rgb.value) {
          await save();
          loadScene(await post("select",{id:rgb.value}));
          rgb.value = "";
        }
        if (step === 3) {
          for (const el of combos.querySelectorAll("input:not(:disabled)")) {
            if (el.checked === applied.has(el.dataset.hw)) continue;
            snapshot = await api("keymap-bind", {layer:"fn", hw_index:Number(el.dataset.hw),
              action:el.checked ? presets[el.value][1] : {kind:"default"}});
            if (el.checked) applied.add(el.dataset.hw);
            else applied.delete(el.dataset.hw);
          }
          if (!applied.size) {
            await api("keymap-complete", {});
            $("setup-finish").textContent = "Назначения Fn оставлены без изменений.";
            step = 5;
            render();
            return;
          }
          preview = await api("keymap-write",{layer:"fn",dryRun:true});
          $("setup-list").textContent = summary(preview.bindings,"fn").split("  ·  ").join("\n");
          $("setup-log").textContent = preview.packets.join("\n");
        }
        if (step === 4) {
          if (!written && !(written = await commit(preview))) { status.textContent = "Запись отменена."; return; }
          await api("keymap-complete",{});
        }
        if (step === 4) $("setup-finish").textContent = "Слой Fn записан. Проверь сочетания на клавиатуре.";
        if (step === 5) return dialog.close();
        step++;
        render();
      } catch (e) {
        status.textContent = (written ? "Слой записан. Не удалось сохранить отметку мастера. " : "") + e.message;
        if (written) back.disabled = true;
      } finally {
        busy = false;
        next.disabled = $("setup-close").disabled = false;
        back.disabled = written;
      }
    };
    back.disabled = false;
    render();
    dialog.showModal();
  }

  function wire() {
    const report = e => notice(e.message, false);
    $("setup-button").onclick = () => wizard().catch(report);
    $("dial-button").onclick = () => {
      $("app-menu").open = false;
      wizard(false,2).catch(report);
    };
    wizard(true).catch(report);
    const btn = $("fn-button");
    if (!btn) return;
    btn.onclick = () => openPanel().catch((e) => notice(e.message, false));

    $("fn-layer").onchange = (e) => {
      layer = e.target.value;
      selectedHw = null;
      $("fn-selected").textContent = "клавиша не выбрана";
      fillForm(null);
      renderBoard();
    };
    $("fn-kind").onchange = syncKindVisibility;
    $("fn-dialog").addEventListener("keydown", event => {
      if (event.repeat || event.ctrlKey || event.altKey || event.metaKey ||
          event.target.matches("input,select,textarea") || !/^(Key[A-Z]|Digit[0-9])$/.test(event.code)) return;
      const key = snapshot.catalog.keys.find(item => item.code === event.code);
      if (key) {
        event.preventDefault();
        event.stopPropagation();
        $("fn-board").querySelector('[data-hw="' + key.hw_index + '"]').click();
      }
    });

    for (const [id,[title,action]] of Object.entries(presets)) {
      const button = document.createElement("button");
      button.className = "button";
      button.dataset.preset = id;
      button.textContent = title;
      button.onclick = () => {
        fillForm(action);
        changeDraft("keymap-bind", {layer,hw_index:selectedHw,action});
      };
      $("fn-quick").append(button);
    }
    $("fn-advanced").addEventListener("change", () => {
      const action = currentAction();
      if (selectedHw != null && action) changeDraft("keymap-bind", {layer,hw_index:selectedHw,action});
    });
    $("fn-reset-key").onclick = () => {
      if (selectedHw != null) changeDraft("keymap-bind", {layer,hw_index:selectedHw,action:{kind:"default"}});
    };
    $("fn-clear-layer").onclick = () => {
      if (confirm("Очистить весь слой " + layer + " в локальном черновике?")) changeDraft("keymap-clear",{layer});
    };
    $("fn-probe").onclick = () => {
      api("keymap-probe", {})
        .then((r) => notice(r.message || "OK"))
        .catch((e) => notice(e.message, false));
    };
    $("fn-dry").onclick = () => {
      checkDraft()
        .then((r) => {
          $("fn-log").textContent = (r.packets || []).join("\n");
          notice("Dry-run: пакеты собраны, на клавиатуру ничего не ушло");
        })
        .catch((e) => notice(e.message, false));
    };
    $("fn-write").onclick = async () => {
      $("fn-write").disabled = true;
      try {
        const preview = await checkDraft();
        $("fn-log").textContent = "";
        const result = await commit(preview);
        if (result) notice("Слой " + preview.layer + " записан. Проверь клавиши." +
          (result.rgbResumed === false ? " RGB не возобновился: " + result.rgbError : ""), result.rgbResumed !== false);
      } catch (e) { report(e); }
      finally { $("fn-write").disabled = false; }
    };
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", wire);
  else wire();
})();
