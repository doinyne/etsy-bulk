/* A listing's photos (in its Photos tab), and roughly what a buyer sees (the last check in Add Listings). */
(function () {
  "use strict";
  const { el, iconEl, money } = LOS;

  /** One big photo, with the rest below to choose from. photos: array or promise of { small, big, alt } */
  LOS.listingPhotos = function (photos, type) {
    const main = el("div", { class: "pv-main" });
    const strip = el("div", { class: "pv-strip" });
    const say = (text) => main.replaceChildren(el("div", { class: "pv-none" }, iconEl(type === "download" ? "floppy" : "frame"), el("div", { text })));
    const choose = (all, i) => {
      main.replaceChildren(el("img", { src: all[i].big, alt: all[i].alt || `Photo ${i + 1}`, referrerpolicy: "no-referrer",
        onerror: () => say("This photo couldn't be shown.") }));
      [...strip.children].forEach((b, n) => b.classList.toggle("on", n === i));
    };
    say("Getting the photos...");
    Promise.resolve(photos).then((all) => {
      if (!all.length) return say("No photos yet. Etsy needs at least one before a listing can go live.");
      if (all.length > 1) strip.replaceChildren(...all.map((p, i) => el("button", { "aria-label": `Show photo ${i + 1}`, onclick: () => choose(all, i) },
        el("img", { src: p.small, alt: "", loading: "lazy", referrerpolicy: "no-referrer" }))));
      choose(all, 0);
    }).catch((e) => say("The photos couldn't be fetched. " + e.message));
    return el("div", { class: "pv-photos" }, main, strip);
  };

  /** { title, description, type, shop, sizes: [{ name, price, quantity }], photos } */
  LOS.listingPreview = function (l) {
    // "Size: A4 | Frame: Black" is shown as "A4, Black", under "Size, Frame"
    const parts = (name) => String(name || "").split(" | ").map((p) => p.split(": "));
    const price = el("div", { class: "pv-price" });
    const stock = el("div", { class: "hint" });
    const real = l.sizes.filter((s) => isFinite(s.price) && s.price > 0);
    const low = Math.min(...real.map((s) => +s.price)), high = Math.max(...real.map((s) => +s.price));
    const pick = el("select", { "aria-label": "Option", onchange: () => show(l.sizes[pick.value]) },
      el("option", { value: "", text: "Choose an option" }),
      ...l.sizes.map((s, i) => el("option", { value: i, disabled: !+s.quantity,
        text: parts(s.name).map((p) => p[p.length - 1]).join(", ") + ` (${money(s.price || 0)})` + (+s.quantity ? "" : ", sold out") })));
    function show(s) {
      price.textContent = s ? money(s.price || 0) : !real.length ? "No price yet" : money(low) + (high > low ? "+" : "");
      const left = s ? +s.quantity : l.sizes.reduce((a, x) => a + (+x.quantity || 0), 0);
      stock.textContent = !left ? "Sold out" : l.type === "download" ? "Digital download" : left < 10 ? `Only ${left} left` : "In stock";
    }
    const named = l.sizes.some((s) => s.name);
    show(named ? null : l.sizes[0]);
    return el("div", { class: "preview" },
      LOS.listingPhotos(l.photos, l.type),
      el("div", { class: "pv-info" }, price, stock,
        el("div", { class: "pv-title", text: l.title || "(no title yet)" }),
        l.shop ? el("div", { class: "hint", text: l.shop }) : null,
        named ? el("label", { class: "pv-pick" }, el("span", { text: parts(l.sizes.find((s) => s.name).name).map((p) => p.length > 1 ? p[0] : "Size").join(", ") }), pick) : null),
      el("div", { class: "pv-desc" }, el("b", { text: "Description" }), el("div", { class: "pv-words", text: l.description || "(no description yet)" })));
  };
})();
