/* Design Studio: make pictures and text with the AI account the user connects, then save them to the Library. */
(function () {
  "use strict";
  const { el, iconEl, plural } = LOS;
  const SHAPE = { "1:1": "Square", "2:3": "Tall 2:3 (like 20 x 30 cm)", "3:4": "Tall 3:4 (like 30 x 40 cm)", "4:5": "Tall 4:5 (like 40 x 50 cm)",
    "3:2": "Wide 3:2 (like 30 x 20 cm)", "4:3": "Wide 4:3 (like 40 x 30 cm)", "5:4": "Wide 5:4 (like 50 x 40 cm)" };
  const SIZE = { "1K": "Standard: for trying ideas", "2K": "Large: prints up to about A5", "4K": "Extra large: up to about A4", "8K": "Biggest: up to about A2" };
  const url = (p) => "/studio/" + p.id;
  const cost = (p) => p.cost ? `$${p.cost < 0.01 ? p.cost.toFixed(4) : p.cost.toFixed(2)}` : "";
  let ai = null;          // what the server last said
  let redraw = () => {};  // the open Studio window

  LOS.register("studio", { title: "Design Studio", icon: "studio", start: true, tool: true, owns: (id) => id === "studio", open: openStudio });

  const take = (next) => { ai = next; redraw(); if (accounts) accounts(); return ai; };
  const able = (what) => (ai ? ai.providers.filter((p) => p.connected && p[what]) : []);
  const isText = (x) => x.kind === "text";
  const KINDS = { quote: "A quote or saying", poem: "A poem or verse", title: "A title or name", description: "A listing description", other: "Something else" };

  // ---------------------------------------------------------------- the accounts
  let accounts = null; // redraws the accounts window while it's open
  LOS.openAiAccounts = async function () {
    if (LOS.WM.get("ai-accounts")) return LOS.WM.get("ai-accounts").restore();
    try { take(await LOS.api("/api/ai")); } catch (e) { return LOS.error(e, "AI Accounts"); }
    const list = el("div", { class: "ai-list" });
    const w = LOS.WM.open({ id: "ai-accounts", title: "AI Accounts", icon: "key", width: 560, resizable: false,
      body: el("div", { class: "page roomy" },
        el("p", { class: "ai-intro", text: ai.can_connect
          ? "Connect an account you have with an AI company, and use it in Design Studio. They charge you directly for what you make."
          : "AI accounts can't be connected on this website yet, because everyone here shares one password. You can try Design Studio with pretend results." }),
        list,
        el("p", { class: "hint", text: "A ChatGPT Plus, Gemini or Claude subscription usually can't be used here. You need a key, which is set up and paid for separately on the company's website." }),
        el("div", { class: "buttons" }, el("button", { class: "btn default", text: "OK", onclick: () => w.close() }))) });
    accounts = () => {
      if (!LOS.WM.get("ai-accounts")) { accounts = null; return; }
      list.replaceChildren(...ai.providers.filter((p) => !p.practice).map((p) => el("div", { class: "ai-account" },
        el("div", { class: "grow" }, el("b", { text: p.name }),
          el("div", { class: "hint", text: p.connected ? `Connected: ${!p.draws ? "ready to write" : p.id === "custom" ? p.model : plural(p.models.length, "AI") + " to choose from"}` : p.about })),
        el("div", { class: "row" }, ...(p.connected ? [
          el("button", { class: "btn small", text: "Check again", "aria-label": `Check ${p.name} again`, onclick: (e) => again(p, e.currentTarget) }),
          el("button", { class: "btn small", text: "Disconnect", "aria-label": `Disconnect ${p.name}`, onclick: () => disconnect(p) })]
          : [el("button", { class: "btn", text: "Connect", "aria-label": `Connect ${p.name}`, disabled: !ai.can_connect, onclick: () => connect(p) })])))));
    };
    accounts();
    return w;
  };

  async function again(p, button) {
    button.disabled = true;
    try { take(await LOS.api("/api/ai/connect", { provider: p.id })); LOS.sound("ding"); }
    catch (e) { button.disabled = false; LOS.error(e, p.name); }
  }
  async function disconnect(p) {
    if (!await LOS.confirm(`Disconnect ${p.name}?\n\nIts key is deleted from this computer. The pictures you've made are kept.`, { ok: "Disconnect", title: p.name })) return;
    try { take(await LOS.api("/api/ai/disconnect", { provider: p.id })); } catch (e) { LOS.error(e, p.name); }
  }

  function connect(p) {
    const custom = p.id === "custom";
    const key = el("input", { type: "password", autocomplete: "off", "aria-label": "Key", autofocus: !custom });
    const address = el("input", { type: "text", inputmode: "url", autocapitalize: "off", placeholder: "https://api.example.com/v1", "aria-label": "Web address", autofocus: custom });
    const model = el("input", { type: "text", autocapitalize: "off", "aria-label": "Model name" });
    const problem = el("div", { class: "note bad hidden", role: "alert" });
    const go = el("button", { class: "btn default", text: "Connect", onclick: async () => {
      go.disabled = true;
      go.textContent = "Checking...";
      problem.classList.add("hidden");
      try {
        take(await LOS.api("/api/ai/connect", { provider: p.id, key: key.value, url: address.value, model: model.value }));
        d.close(true);
        LOS.sound("ding");
      } catch (e) {
        problem.textContent = e.message;
        problem.classList.remove("hidden");
        go.disabled = false;
        go.textContent = "Connect";
      }
    } });
    const steps = custom ? el("p", { text: "This works with any AI that copies OpenAI's way of making pictures. The company's help pages will give you these details." })
      : el("ol", { class: "ai-steps" },
        el("li", {}, "Open ", el("a", { href: p.keys, target: "_blank", rel: "noopener noreferrer", text: `the keys page on ${p.name}'s website` }), " and sign in."),
        el("li", { text: "Add some credit there if your account has none. Set a spending limit too, if they offer one." }),
        el("li", { text: "Make a new key, copy it, and paste it here." }));
    const d = LOS.WM.open({ title: `Connect ${p.name}`, icon: "key", modal: true, width: 480, resizable: false,
      body: el("div", { class: "page roomy" }, steps,
        el("div", { class: "form" },
          ...(custom ? [el("label", { text: "Web address:" }), address, el("label", { text: "Model name:" }), model] : []),
          el("label", { text: custom ? "Key (leave empty if it doesn't need one):" : "Your key:" }), key),
        el("p", { class: "hint", text: "The key is like a bank card, so don't share it. It's kept on this computer, only ever sent to the AI you're connecting, and never shown again. Checking it is free." }),
        el("p", { class: "hint" }, custom ? "That AI" : p.name, " receives what you type in Design Studio, but nothing from your Etsy shop. ",
          p.id === "gemini" ? "In the UK and Europe, Google asks for an account with billing turned on. " : null,
          el("a", { href: "/privacy#ai", target: "_blank", rel: "noopener", text: "How your information is used" })),
        problem,
        el("div", { class: "buttons" }, el("button", { class: "btn", text: "Cancel", onclick: () => d.close(true) }), go)) });
    if (d.el) LOS.focus(custom ? address : key);
  }

  // ---------------------------------------------------------------- the Studio
  /** idea: words to start a picture with (Trends). */
  function openStudio(idea) {
    if (LOS.WM.get("studio")) {
      const open = LOS.WM.get("studio");
      open.restore();
      if (idea) open.startWith(idea);
      return open;
    }
    const last = Object.assign({}, LOS.prefs.studio);
    let mode = last.mode === "text" ? "text" : "picture";
    const ideas = { picture: "", text: "" }; // what's typed for each, kept when they switch
    const ASK = { picture: "Describe the picture you want:", text: "What should it be about?" };
    const words = el("textarea", { rows: 4, maxlength: 4000, "aria-label": ASK[mode] });
    const ask = el("label");
    const modes = el("div", { class: "row kinds studio-modes", role: "radiogroup", "aria-label": "What do you want to make?" },
      ...[["picture", "A picture"], ["text", "Some text"]].map(([v, t]) => el("label", {},
        el("input", { type: "radio", name: "studio-mode", value: v, checked: v === mode, onchange: () => setMode(v) }), t)));
    function setMode(v, text) {
      ideas[mode] = words.value;
      mode = last.mode = v;
      words.value = text === undefined ? ideas[v] : text;
      mine = null;
      for (const i of modes.querySelectorAll("input")) i.checked = i.value === v;
      remember();
      draw(true);
    }
    const remember = () => { LOS.prefs.studio = Object.assign({}, last); LOS.savePrefs(); };
    const who = el("select", { "aria-label": "AI", onchange: () => { if (mode === "text") last.writer = who.value; else { last.provider = who.value; last.model = ""; } choices(); } });
    const kind = el("select", { "aria-label": "Kind", onchange: () => { last.kind = kind.value; } }, ...Object.entries(KINDS).map(([value, text]) => el("option", { value, text })));
    if (KINDS[last.kind]) kind.value = last.kind;
    const model = el("select", { "aria-label": "Version", onchange: () => { last.model = model.value; choices(); } });
    const shape = el("select", { "aria-label": "Shape", onchange: () => { last.shape = shape.value; } });
    const size = el("select", { "aria-label": "Size", onchange: () => { last.size = size.value; } });
    const count = el("select", { "aria-label": "How many", onchange: choices }, ...[1, 2, 3, 4].map((n) => el("option", { value: n, text: n })));
    const go = el("button", { class: "btn default", onclick: make });
    const price = el("span", { class: "hint" });
    const grid = el("div", { class: "studio-grid" });
    let mine = null; // their own words, while Claude's are showing
    const better = el("button", { class: "btn small", onclick: improve });
    const undo = el("button", { class: "btn small", text: "Put my words back", onclick: () => { words.value = mine; mine = null; helper(); } });
    const help = el("div", { class: "row studio-help" }, better, undo, el("span", { class: "hint", text: "" }));
    const form = el("div", { class: "studio-form" },
      el("div", { class: "form" }, ask, words), help,
      el("div", { class: "studio-choices" }, ...[["AI:", who], ["Kind:", kind], ["Version:", model], ["Shape:", shape], ["Size:", size], ["How many:", count]]
        .map(([t, s]) => el("label", { "data-for": s === kind ? "text" : [model, shape, size].includes(s) ? "picture" : null }, el("span", { text: t }), s))),
      el("div", { class: "row studio-go" }, go, price));
    const first = el("div", { class: "studio-first" });
    const page = el("div", { class: "page roomy studio" }, el("div", { class: "studio-what" }, el("b", { text: "What do you want to make?" }), modes), first, form, grid);
    const w = LOS.WM.open({ id: "studio", title: "Design Studio", icon: "studio", width: 820, height: 640, body: page,
      toolbar: el("div", { class: "toolbar" }, el("button", { class: "btn", text: "AI Accounts", onclick: LOS.openAiAccounts }),
        el("button", { class: "btn", text: "Open Library", onclick: () => LOS.open("library") })), status: ["Opening..."] });

    const fill = (select, options, wanted) => {
      select.replaceChildren(...options.map(([value, text]) => el("option", { value, text })));
      select.value = options.some(([v]) => v === wanted) ? wanted : options.length ? options[0][0] : "";
      return select.value;
    };
    function choices() {
      const n = Number(count.value);
      ask.textContent = ASK[mode];
      words.setAttribute("aria-label", ASK[mode]);
      words.placeholder = mode === "text" ? "e.g. A calm saying about walking in the rain, for a bathroom print"
        : "e.g. A leopard resting on a branch at sunset, in a bold screen-print style with three colours";
      for (const f of form.querySelectorAll("[data-for]")) f.classList.toggle("hidden", f.dataset.for !== mode);
      helper();
      if (mode === "text") {
        const writers = able("writes");
        const p = writers.find((x) => x.id === fill(who, writers.map((x) => [x.id, x.name]), last.writer));
        go.textContent = n === 1 ? "Write it" : `Write ${n} versions`;
        price.textContent = !p || p.practice ? "Pretend text costs nothing." : `${p.name} charges your account a small amount each time.`;
        return;
      }
      const usable = able("draws");
      const p = usable.find((x) => x.id === fill(who, usable.map((x) => [x.id, x.name]), last.provider));
      const m = p && p.models.find((x) => x.id === fill(model, p.models.map((x) => [x.id, x.name]), last.model));
      fill(shape, m ? m.shapes.map((s) => [s, SHAPE[s] || s]) : [], last.shape || "2:3");
      fill(size, m ? m.sizes.map((s) => [s, SIZE[s] || s]) : [], last.size);
      go.textContent = `Make ${plural(n, "picture")}`;
      price.textContent = !p || p.practice ? "Pretend pictures cost nothing."
        : p.id === "custom" ? "Your AI may charge you for this, even if you don't keep it."
        : `${p.name} charges your account for ${n === 1 ? "it" : "each one"}, even if you don't keep ${n === 1 ? "it" : "them"}.`;
    }

    let improving = false;
    // the one last used for text, then a real one before the pretend one
    const writer = () => { const all = able("writes"); return all.find((p) => p.id === last.writer) || all.find((p) => !p.practice) || all[0]; };
    function helper() {
      const w = writer();
      help.classList.toggle("hidden", !w || mode === "text");
      help.lastChild.textContent = !w || w.practice ? "" : `${w.name} charges your account a small amount each time.`;
      better.disabled = improving;
      better.textContent = improving ? "Writing..." : "Improve my words";
      undo.classList.toggle("hidden", mine === null || improving);
      words.readOnly = improving;
    }
    async function improve() {
      const before = words.value;
      improving = true;
      helper();
      try {
        const { prompt } = await LOS.api("/api/ai/improve", { provider: writer().id, prompt: before, shape: shape.value });
        if (mode === "picture") { words.value = prompt; mine = before; }
        else ideas.picture = prompt; // they've moved on to some text
      } catch (e) { LOS.error(e, "Design Studio"); }
      improving = false;
      helper();
    }

    async function make() {
      go.disabled = true;
      const text = mode === "text";
      Object.assign(last, text ? { writer: who.value, kind: kind.value } : { provider: who.value, model: model.value, shape: shape.value, size: size.value });
      remember();
      try {
        take(await LOS.api("/api/ai/make", { provider: who.value, prompt: words.value, count: Number(count.value),
          ...(text ? { kind: "text", text_kind: kind.value } : { model: model.value, shape: shape.value, size: size.value }) }));
        grid.scrollIntoView({ block: "nearest", behavior: "smooth" });
      } catch (e) { LOS.error(e, "Design Studio"); }
      go.disabled = false;
    }

    // -- the pictures
    let drawn = "";
    function waiting(r) {
      return r.status === "making"
        ? el("div", { class: "studio-pic" }, el("div", { class: "libpic plain making" }, iconEl(isText(r) ? "text" : "studio"), el("span", { text: isText(r) ? "Writing it..." : "Making it..." })), el("div", { class: "words", text: r.prompt }))
        : el("div", { class: "studio-pic failed" }, el("div", { class: "note bad", role: "alert", text: r.error }), el("div", { class: "words", text: r.prompt }),
          el("div", { class: "row" }, el("button", { class: "btn small", text: "Use these words", onclick: () => reuse(r) }),
            el("button", { class: "btn small", text: "Dismiss", onclick: () => discard([r.id]) })));
    }
    function finished(p) {
      const save = el("button", { class: "btn small", text: "Save to Library", onclick: () => keep(p, {}, save) });
      return el("div", { class: "studio-pic" },
        el("button", { class: "open", "aria-label": (isText(p) ? "Open text: " : "Open picture: ") + (p.text || p.prompt).slice(0, 80), onclick: () => (isText(p) ? textDetails(p) : details(p)) },
          isText(p) ? el("div", { class: "libpic plain" }, el("div", { class: "saying", text: p.text }))
            : el("div", { class: "libpic" }, el("img", { src: url(p), alt: "", loading: "lazy" }))),
        el("div", { class: "words", text: p.prompt }), el("div", { class: "row" }, save));
    }
    function draw(changed) {
      if (!ai || !LOS.WM.get("studio")) return;
      const text = mode === "text", usable = able(text ? "writes" : "draws").length > 0;
      helper();
      first.classList.toggle("hidden", usable);
      form.classList.toggle("hidden", !usable);
      if (!usable) first.replaceChildren(el("h2", { text: text ? "Write with AI" : "Make artwork with AI" }),
        el("p", { text: !text && writer() ? `${writer().name} can write text, but doesn't make pictures. Connect one that does, such as OpenRouter, OpenAI or Google Gemini.`
          : text && ai.can_connect ? "Connect an account you have with an AI company to write sayings, poems, titles and descriptions, and save the ones you like to your Library."
          : ai.can_connect ? "Connect an account you have with an AI company, describe the picture you want, and save the ones you like to your Library."
          : "Design Studio isn't available on this website yet." }),
        ai.can_connect ? el("div", {}, el("button", { class: "btn default", text: "Connect an AI", onclick: LOS.openAiAccounts })) : null);
      const now = JSON.stringify([ai.providers, ai.runs, ai.pictures]);
      if (now === drawn && !changed) return; // nothing new: leave what they're choosing alone
      drawn = now;
      choices();
      grid.replaceChildren(...ai.runs.slice().reverse().map(waiting), ...ai.pictures.map(finished));
      w.status([ai.pictures.length ? `${plural(ai.pictures.length, "item")} not saved yet` : "What you make waits here until you save it or throw it away"]);
    }
    redraw = draw;

    function reuse(p) {
      if (isText(p)) { last.writer = p.provider; kind.value = last.kind = p.text_kind; }
      else Object.assign(last, { provider: p.provider, model: p.model, shape: p.shape, size: p.size });
      setMode(isText(p) ? "text" : "picture", p.prompt);
      LOS.toTop(page);
    }
    async function discard(ids) {
      try { take(await LOS.api("/api/ai/discard", { ids })); return true; } catch (e) { LOS.error(e, "Design Studio"); return false; }
    }
    async function keep(p, changes, button) {
      button.disabled = true;
      button.textContent = "Saving...";
      try {
        const blob = isText(p) ? null : await (await fetch(url(p))).blob();
        const { item } = await LOS.api("/api/ai/keep", { id: p.id, ...changes });
        if (blob) await LOS.libraryPreview(item, blob);
        take(await LOS.api("/api/ai"));
        LOS.emit("library");
        LOS.sound("ding");
        w.status([`Saved to the Library as ${item.name}`]);
        return true;
      } catch (e) {
        button.disabled = false;
        button.textContent = "Save to Library";
        LOS.error(e, "Design Studio");
        return false;
      }
    }
    function details(p) {
      const name = el("input", { type: "text", maxlength: 120, "aria-label": "Name", value: p.prompt.replace(/\s+/g, " ").slice(0, 50).trim() });
      const facts = [["Made with", p.made_with], ...(p.width ? [["Pixels", `${p.width} x ${p.height}`], ...LOS.printSizes(p)] : []),
        ...(cost(p) ? [["Cost", cost(p)]] : []), ["Your words", p.prompt]];
      const save = el("button", { class: "btn default", text: "Save to Library", onclick: async () => { if (await keep(p, { name: name.value }, save)) d.close(true); } });
      const d = LOS.WM.open({ title: "Your picture", icon: "frame", modal: true, width: 560, resizable: false,
        body: el("div", { class: "page roomy studio-detail" }, el("div", { class: "libpic" }, el("img", { src: url(p), alt: p.prompt })),
          el("div", { class: "form" }, el("label", { text: "Name:" }), name),
          el("dl", { class: "facts" }, ...facts.flatMap(([k, v]) => [el("dt", { text: k }), el("dd", { text: v })])),
          el("div", { class: "buttons" },
            el("button", { class: "btn", text: "Throw away", onclick: async () => {
              if (await LOS.confirm("Throw this picture away?\n\nThis can't be undone.", { ok: "Throw away", icon: "warn", title: "Your picture" }) && await discard([p.id])) d.close(true);
            } }),
            el("button", { class: "btn", text: "Use these words", onclick: () => { reuse(p); d.close(true); } }), save)) });
    }

    function textDetails(p) {
      const name = el("input", { type: "text", maxlength: 120, "aria-label": "Name", value: p.text.replace(/\s+/g, " ").slice(0, 40).trim() });
      const area = el("textarea", { "aria-label": "Text", rows: Math.min(12, Math.max(4, p.text.split("\n").length + Math.round(p.text.length / 60))) });
      area.value = p.text;
      const save = el("button", { class: "btn default", text: "Save to Library", onclick: async () => { if (await keep(p, { name: name.value, text: area.value }, save)) d.close(true); } });
      const d = LOS.WM.open({ title: "Your text", icon: "text", modal: true, width: 560, resizable: false,
        body: el("div", { class: "page roomy studio-detail" },
          el("div", { class: "form" }, el("label", { text: "Text (change anything you like):" }), area, el("label", { text: "Name:" }), name),
          el("dl", { class: "facts" }, ...[["Made with", p.made_with], ["Your idea", p.prompt]].flatMap(([k, v]) => [el("dt", { text: k }), el("dd", { text: v })])),
          p.text_kind === "description" ? null : el("div", {}, el("button", { class: "btn small", text: "Put it in a picture", onclick: () => {
            setMode("picture", `A typographic wall art print showing only these words, spelled exactly like this: "${area.value.trim()}". Simple, beautiful lettering with plenty of space around it.`);
            LOS.toTop(page);
            d.close(true);
          } })),
          el("div", { class: "buttons" },
            el("button", { class: "btn", text: "Throw away", onclick: async () => {
              if (await LOS.confirm("Throw this text away?\n\nThis can't be undone.", { ok: "Throw away", icon: "warn", title: "Your text" }) && await discard([p.id])) d.close(true);
            } }), save)) });
    }

    w.startWith = async (idea) => {
      const typed = (mode === "picture" ? words.value : ideas.picture).trim();
      if (typed && typed !== idea && !(await LOS.confirm("Replace the picture description you've already typed?", { ok: "Replace", icon: "question", title: "Design Studio" }))) return;
      setMode("picture", idea);
      LOS.toTop(page);
    };
    if (idea) w.startWith(idea);

    // ask how it's going while something is being made
    async function watch() {
      if (LOS.WM.get("studio") !== w) return;
      if (ai && ai.runs.some((r) => r.status === "making")) {
        const before = ai.pictures.length;
        try { take(await LOS.api("/api/ai")); if (ai.pictures.length > before) LOS.sound("ding"); } catch (e) { /* try again next time */ }
      }
      setTimeout(watch, 1500);
    }
    LOS.api("/api/ai").then((x) => { take(x); watch(); }).catch((e) => LOS.error(e, "Design Studio"));
    return w;
  }
})();
