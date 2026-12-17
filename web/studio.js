/* Design Studio: make pictures with the AI account the user connects, then save them to the Library. */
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
  const ready = () => (ai ? ai.providers.filter((p) => p.connected) : []);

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
          : "AI accounts can't be connected on this website yet, because everyone here shares one password. You can try Design Studio with pretend pictures." }),
        list,
        el("p", { class: "hint", text: "A ChatGPT Plus, Gemini or Claude subscription usually can't be used here. You need a key, which is set up and paid for separately on the company's website. Claude isn't listed because it doesn't make pictures." }),
        el("div", { class: "buttons" }, el("button", { class: "btn default", text: "OK", onclick: () => w.close() }))) });
    accounts = () => {
      if (!LOS.WM.get("ai-accounts")) { accounts = null; return; }
      list.replaceChildren(...ai.providers.filter((p) => !p.practice).map((p) => el("div", { class: "ai-account" },
        el("div", { class: "grow" }, el("b", { text: p.name }),
          el("div", { class: "hint", text: p.connected ? `Connected: ${p.id === "custom" ? p.model : plural(p.models.length, "AI") + " to choose from"}` : p.about })),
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
        problem,
        el("div", { class: "buttons" }, el("button", { class: "btn", text: "Cancel", onclick: () => d.close(true) }), go)) });
    if (d.el) LOS.focus(custom ? address : key);
  }

  // ---------------------------------------------------------------- the Studio
  function openStudio() {
    if (LOS.WM.get("studio")) return LOS.WM.get("studio").restore();
    const last = Object.assign({}, LOS.prefs.studio);
    const words = el("textarea", { rows: 4, maxlength: 4000, "aria-label": "Describe your picture",
      placeholder: "e.g. A leopard resting on a branch at sunset, in a bold screen-print style with three colours" });
    const who = el("select", { "aria-label": "AI", onchange: () => { last.provider = who.value; last.model = ""; choices(); } });
    const model = el("select", { "aria-label": "Version", onchange: () => { last.model = model.value; choices(); } });
    const shape = el("select", { "aria-label": "Shape", onchange: () => { last.shape = shape.value; } });
    const size = el("select", { "aria-label": "Size", onchange: () => { last.size = size.value; } });
    const count = el("select", { "aria-label": "How many", onchange: choices }, ...[1, 2, 3, 4].map((n) => el("option", { value: n, text: n })));
    const go = el("button", { class: "btn default", onclick: make });
    const price = el("span", { class: "hint" });
    const grid = el("div", { class: "studio-grid" });
    const form = el("div", { class: "studio-form" },
      el("div", { class: "form" }, el("label", { text: "Describe the picture you want:" }), words),
      el("div", { class: "studio-choices" }, ...[["AI:", who], ["Version:", model], ["Shape:", shape], ["Size:", size], ["How many:", count]]
        .map(([t, s]) => el("label", {}, el("span", { text: t }), s))),
      el("div", { class: "row studio-go" }, go, price));
    const first = el("div", { class: "studio-first" });
    const page = el("div", { class: "page roomy studio" }, first, form, grid);
    const w = LOS.WM.open({ id: "studio", title: "Design Studio", icon: "studio", width: 820, height: 640, body: page,
      toolbar: el("div", { class: "toolbar" }, el("button", { class: "btn", text: "AI Accounts", onclick: LOS.openAiAccounts }),
        el("button", { class: "btn", text: "Open Library", onclick: () => LOS.open("library") })), status: ["Opening..."] });

    const fill = (select, options, wanted) => {
      select.replaceChildren(...options.map(([value, text]) => el("option", { value, text })));
      select.value = options.some(([v]) => v === wanted) ? wanted : options.length ? options[0][0] : "";
      return select.value;
    };
    function choices() {
      const usable = ready();
      const p = usable.find((x) => x.id === fill(who, usable.map((x) => [x.id, x.name]), last.provider));
      const m = p && p.models.find((x) => x.id === fill(model, p.models.map((x) => [x.id, x.name]), last.model));
      fill(shape, m ? m.shapes.map((s) => [s, SHAPE[s] || s]) : [], last.shape || "2:3");
      fill(size, m ? m.sizes.map((s) => [s, SIZE[s] || s]) : [], last.size);
      const n = Number(count.value);
      go.textContent = `Make ${plural(n, "picture")}`;
      price.textContent = !p || p.practice ? "Pretend pictures cost nothing."
        : p.id === "custom" ? "Your AI may charge you for this, even if you don't keep it."
        : `${p.name} charges your account for ${n === 1 ? "it" : "each one"}, even if you don't keep ${n === 1 ? "it" : "them"}.`;
    }

    async function make() {
      go.disabled = true;
      Object.assign(last, { provider: who.value, model: model.value, shape: shape.value, size: size.value });
      LOS.prefs.studio = { provider: last.provider, model: last.model, shape: last.shape, size: last.size };
      LOS.savePrefs();
      try {
        take(await LOS.api("/api/ai/make", { provider: who.value, model: model.value, shape: shape.value, size: size.value,
          prompt: words.value, count: Number(count.value) }));
        grid.scrollIntoView({ block: "nearest", behavior: "smooth" });
      } catch (e) { LOS.error(e, "Design Studio"); }
      go.disabled = false;
    }

    // -- the pictures
    let drawn = "";
    function waiting(r) {
      return r.status === "making"
        ? el("div", { class: "studio-pic" }, el("div", { class: "libpic plain making" }, iconEl("studio"), el("span", { text: "Making it..." })), el("div", { class: "words", text: r.prompt }))
        : el("div", { class: "studio-pic failed" }, el("div", { class: "note bad", role: "alert", text: r.error }), el("div", { class: "words", text: r.prompt }),
          el("div", { class: "row" }, el("button", { class: "btn small", text: "Use these words", onclick: () => reuse(r) }),
            el("button", { class: "btn small", text: "Dismiss", onclick: () => discard([r.id]) })));
    }
    function finished(p) {
      const save = el("button", { class: "btn small", text: "Save to Library", onclick: () => keep(p, "", save) });
      return el("div", { class: "studio-pic" },
        el("button", { class: "open", "aria-label": "Open picture: " + p.prompt.slice(0, 80), onclick: () => details(p) },
          el("div", { class: "libpic" }, el("img", { src: url(p), alt: "", loading: "lazy" }))),
        el("div", { class: "words", text: p.prompt }), el("div", { class: "row" }, save));
    }
    function draw() {
      if (!LOS.WM.get("studio")) return;
      const usable = ready().length > 0;
      first.classList.toggle("hidden", usable);
      form.classList.toggle("hidden", !usable);
      if (!usable) first.replaceChildren(el("h2", { text: "Make artwork with AI" }),
        el("p", { text: ai.can_connect ? "Connect an account you have with an AI company, describe the picture you want, and save the ones you like to your Library."
          : "Design Studio isn't available on this website yet." }),
        ai.can_connect ? el("div", {}, el("button", { class: "btn default", text: "Connect an AI", onclick: LOS.openAiAccounts })) : null);
      const now = JSON.stringify([ai.providers, ai.runs, ai.pictures]);
      if (now === drawn) return; // nothing new: leave what they're choosing alone
      drawn = now;
      choices();
      grid.replaceChildren(...ai.runs.slice().reverse().map(waiting), ...ai.pictures.map(finished));
      w.status([ai.pictures.length ? `${plural(ai.pictures.length, "picture")} not saved yet` : "Pictures wait here until you save them or throw them away"]);
    }
    redraw = draw;

    function reuse(p) {
      words.value = p.prompt;
      Object.assign(last, { provider: p.provider, model: p.model, shape: p.shape, size: p.size });
      choices();
      LOS.toTop(page);
    }
    async function discard(ids) {
      try { take(await LOS.api("/api/ai/discard", { ids })); return true; } catch (e) { LOS.error(e, "Design Studio"); return false; }
    }
    async function keep(p, name, button) {
      button.disabled = true;
      button.textContent = "Saving...";
      try {
        const blob = await (await fetch(url(p))).blob();
        const { item } = await LOS.api("/api/ai/keep", { id: p.id, name });
        await LOS.libraryPreview(item, blob);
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
      const save = el("button", { class: "btn default", text: "Save to Library", onclick: async () => { if (await keep(p, name.value, save)) d.close(true); } });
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
