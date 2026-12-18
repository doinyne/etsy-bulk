/* Trends: what people are searching for. There's no real source of numbers yet, so this opens only in
   the practice shop, with made-up example numbers that say so on screen. Everywhere else it's "coming soon".
   To use a real source later, replace examples() with rows of the same shape. */
(function () {
  "use strict";
  const { el } = LOS;
  const WEEK = 7 * 86400000, PERIODS = [["week", "This week"], ["month", "This month"], ["year", "This year"]];
  const RANGES = [[13, "3M", "3 months"], [26, "6M", "6 months"], [52, "12M", "12 months"], [104, "24M", "24 months"]];
  const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

  // ---------------------------------------------------------------- example numbers
  // [search, how much it grows in a year, busiest month (1-12, or 0 for none), how big the season is, recent jump]
  const IDEAS = [
    ["leopard print wall art", 0.7, 0, 0, 0.35], ["japandi prints", 0.45, 1, 0.15, 0.05], ["mushroom print", 0.2, 10, 0.5, 0],
    ["birth flower print", 0.3, 5, 0.4, 0.1], ["star map print", -0.1, 2, 0.6, 0], ["vintage botanical print", 0.25, 4, 0.25, 0],
    ["cherry print", 0.9, 0, 0, 0.2], ["bow wall art", 0.6, 2, 0.2, 0], ["bathroom quotes", 0.1, 1, 0.15, 0],
    ["nursery animal prints", 0.05, 0, 0, 0.03], ["christmas wall art", 0.15, 12, 4, 0], ["halloween prints", 0.2, 10, 5, 0],
    ["mothers day print", 0.1, 3, 3, 0], ["retro kitchen prints", 0.4, 0, 0, 0.12], ["abstract line art", -0.35, 0, 0, 0],
    ["boho rainbow print", -0.5, 0, 0, 0], ["woodblock print", 0.5, 11, 0.2, 0.1], ["pet portrait print", 0.15, 12, 0.9, 0],
    ["new home print", 0.1, 8, 0.3, 0], ["coastal wall art", 0.2, 6, 0.9, 0], ["disco ball print", -0.25, 12, 0.4, 0],
    ["zodiac print", 0.05, 1, 0.2, 0], ["gallery wall set", 0.18, 1, 0.5, 0.04], ["mountain print", 0.08, 1, 0.2, 0]];

  /** Two years of weekly numbers for each idea, where 100 is its busiest week. */
  function examples() {
    const now = new Date(), monday = new Date(now.getFullYear(), now.getMonth(), now.getDate() - ((now.getDay() + 6) % 7));
    const dates = Array.from({ length: 105 }, (_, i) => new Date(+monday - (104 - i) * WEEK));
    return IDEAS.map(([name, grow, peak, season, jump], n) => {
      const raw = dates.map((d, i) => {
        const month = d.getMonth() + 1 + (d.getDate() - 1) / 31, gap = Math.abs(month - (peak + 0.5));
        const near = peak ? Math.exp(-((Math.min(gap, 12 - gap) / 1.1) ** 2)) : 0;
        const wobble = 1 + 0.025 * Math.sin(i * 1.7 + n * 2.3) + 0.02 * Math.sin(i * 0.6 + n);
        return (1 + (grow * Math.max(0, i - 40)) / 52) * (1 + season * near) * (1 + jump / (1 + Math.exp(101 - i))) * wobble;
      });
      const top = Math.max(...raw);
      return row(name, dates, raw.map((v) => Math.round((v / top) * 100)));
    });
  }

  /** Everything shown about a search comes from its weekly numbers, so the figures always match the chart. */
  function row(name, dates, values) {
    const mean = (a) => a.reduce((x, y) => x + y, 0) / a.length;
    const change = (now, then) => (then ? Math.round((now / then - 1) * 100) : 0);
    const last = values.length - 1;
    const year = values.slice(-53);
    const r = { name, dates, values, week: change(values[last], values[last - 1]),
      month: change(mean(values.slice(-4)), mean(values.slice(-8, -4))), year: change(mean(values.slice(-4)), mean(values.slice(-53, -49))),
      busiest: MONTHS[dates[values.length - year.length + year.indexOf(Math.max(...year))].getMonth()], now: values[last] };
    // growth over each of the chart's time ranges: the last 4 weeks against the first 4 of the range
    r.growth = Object.fromEntries(RANGES.map(([weeks]) => [weeks, change(mean(values.slice(-4)), mean(values.slice(-weeks - 1, -weeks + 3)))]));
    r.badge = r.month >= 12 ? "popular" : r.year <= -15 ? "fading" : r.year >= 20 && r.month >= 0 ? "growing" : "";
    return r;
  }
  const BADGE = { popular: "Popular now", growing: "Growing", fading: "Fading" };
  const badge = (r) => (r.badge ? el("span", { class: "chip trend-" + r.badge },
    BADGE[r.badge], el("span", { class: "arrow", "aria-hidden": "true", text: r.badge === "fading" ? " ↓" : " ↑" })) : null);
  const changeEl = (n) => el("span", { class: "change-by " + (n > 0 ? "up" : n < 0 ? "down" : "") },
    n ? el("span", { class: "arrow", "aria-hidden": "true", text: n > 0 ? "▲" : "▼" }) : null, `${n > 0 ? "+" : n < 0 ? "−" : ""}${Math.abs(n)}%`);
  const day = (d) => d.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });

  // ---------------------------------------------------------------- charts
  const path = (values, x, y) => values.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join("");

  function spark(r) {
    const values = r.values.slice(-53), x = (i) => 3 + (i / (values.length - 1)) * 94, y = (v) => 25 - (v / 100) * 21;
    return el("span", { class: "spark", html: `<svg viewBox="0 0 100 28" aria-hidden="true"><path d="${path(values, x, y)}"/></svg>` });
  }
  /** A gently curved line through the points (it never overshoots between weeks by much). */
  function curve(values, x, y) {
    const p = values.map((v, i) => [x(i), y(v)]);
    return p.map(([px, py], i) => {
      if (!i) return `M${px.toFixed(1)} ${py.toFixed(1)}`;
      const [a, b, c, d] = [p[Math.max(0, i - 2)], p[i - 1], p[i], p[Math.min(p.length - 1, i + 1)]];
      const k = 1 / 6;
      return `C${(b[0] + (c[0] - a[0]) * k).toFixed(1)} ${(b[1] + (c[1] - a[1]) * k).toFixed(1)} ${(c[0] - (d[0] - b[0]) * k).toFixed(1)} ${(c[1] - (d[1] - b[1]) * k).toFixed(1)} ${c[0].toFixed(1)} ${c[1].toFixed(1)}`;
    }).join("");
  }

  function chart(whole, weeks) {
    const r = { values: whole.values.slice(-weeks - 1), dates: whole.dates.slice(-weeks - 1) };
    const W = 320, H = 170, L = 30, R = 10, T = 12, B = 144, last = r.values.length - 1;
    const x = (i) => L + (i / last) * (W - L - R), y = (v) => B - (v / 100) * (B - T);
    const grid = [0, 50, 100].map((v) => `<line class="grid" x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}"/><text x="${L - 7}" y="${y(v) + 4}" text-anchor="end">${v}</text>`).join("");
    const every = weeks <= 26 ? 1 : weeks <= 52 ? 3 : 6; // months between labels
    const months = r.dates.map((d, i) => (i && d.getDate() <= 7 && d.getMonth() % every === 0 && x(i) < W - R - 12
      ? `<text x="${x(i)}" y="${H - 8}" text-anchor="middle">${MONTHS[d.getMonth()].slice(0, 3)}${weeks > 52 ? " " + String(d.getFullYear()).slice(2) : ""}</text>` : "")).join("");
    const line = curve(r.values, x, y);
    const tip = el("div", { class: "trend-tip hidden" }, el("b"), el("span"));
    const box = el("div", { class: "trend-chart", tabindex: "0", role: "img",
      "aria-label": `Searches for ${whole.name} over the last ${RANGES.find(([n]) => n === weeks)[2]}. Use the left and right arrow keys to read each week.`,
      html: `<svg viewBox="0 0 ${W} ${H}">${grid}${months}<path class="area" d="${line}L${x(last)} ${B}L${L} ${B}Z"/><path class="line" d="${line}"/><line class="cross hidden" y1="${T}" y2="${B}"/><circle r="4.5" cx="${x(last)}" cy="${y(r.values[last])}"/></svg>` });
    box.append(tip);
    const svg = box.querySelector("svg"), cross = box.querySelector(".cross"), dot = box.querySelector("circle");
    let at = last;
    function point(i, on) {
      at = Math.max(0, Math.min(last, i));
      const px = x(at);
      cross.setAttribute("x1", px); cross.setAttribute("x2", px);
      dot.setAttribute("cx", px); dot.setAttribute("cy", y(r.values[at]));
      cross.classList.toggle("hidden", !on);
      tip.classList.toggle("hidden", !on);
      tip.firstChild.textContent = r.values[at];
      tip.lastChild.textContent = "Week of " + day(r.dates[at]);
      const room = box.clientWidth - tip.offsetWidth;
      tip.style.left = Math.max(0, Math.min(room, (px / W) * box.clientWidth - tip.offsetWidth / 2)) + "px";
    }
    const follow = (e) => {
      const b = svg.getBoundingClientRect();
      point(Math.round((((e.clientX - b.left) / b.width) * W - L) / (W - L - R) * last), true);
    };
    const leave = () => point(last, false);
    box.addEventListener("pointermove", follow);
    box.addEventListener("pointerdown", follow);
    box.addEventListener("pointerleave", leave);
    box.addEventListener("blur", leave);
    box.addEventListener("keydown", (e) => {
      const step = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
      if (step) { e.preventDefault(); point(at + step, true); }
    });
    return box;
  }

  /** The same numbers by month, for reading instead of looking. */
  function monthTable(r) {
    const by = new Map();
    r.dates.forEach((d, i) => { const k = `${MONTHS[d.getMonth()]} ${d.getFullYear()}`; by.set(k, [...(by.get(k) || []), r.values[i]]); });
    return el("details", { class: "trend-months" }, el("summary", { text: "See the numbers by month" }),
      el("table", {}, el("thead", {}, el("tr", {}, el("th", { text: "Month" }), el("th", { text: "Average" }))),
        el("tbody", {}, ...[...by].reverse().map(([k, v]) => el("tr", {}, el("td", { text: k }), el("td", { text: Math.round(v.reduce((a, b) => a + b, 0) / v.length) }))))));
  }

  // ---------------------------------------------------------------- the window
  LOS.openTrends = function () {
    if (LOS.WM.get("trends")) return LOS.WM.get("trends").restore();
    const all = examples();
    const view = { q: "", show: "", period: "month", sort: "month", dir: -1, open: null,
      range: RANGES.some(([n]) => n === LOS.prefs.trendsRange) ? LOS.prefs.trendsRange : 52 };
    const search = el("input", { type: "search", placeholder: "Find a search...", "aria-label": "Find a search", oninput: () => { view.q = search.value.trim().toLowerCase(); render(); } });
    const show = el("select", { "aria-label": "Show", onchange: () => { view.show = show.value; render(); } },
      ...[["", "All searches"], ...Object.entries(BADGE)].map(([value, text]) => el("option", { value, text })));
    const period = el("select", { "aria-label": "Biggest rise", onchange: () => sortBy(period.value, -1) }, ...PERIODS.map(([value, text]) => el("option", { value, text })));
    period.value = view.period;
    const head = el("tr"), body = el("tbody"), empty = el("div", { class: "empty hidden", text: "No searches match what you're looking for." });
    const list = el("div", { class: "listview trend-list" }, el("table", {}, el("thead", {}, head), body), empty);
    const side = el("section", { class: "trend-side hidden", "aria-label": "Search details" });
    const main = el("div", { class: "trends" },
      el("div", { class: "note warn", text: "Example numbers, to show how Trends will look. They're made up, so don't use them to choose what to make." }),
      el("div", { class: "trend-filters" }, search, el("label", {}, el("span", { text: "Show:" }), show), el("label", {}, el("span", { text: "Biggest rise:" }), period)),
      el("div", { class: "trend-main" }, list, side));
    const w = LOS.WM.open({ id: "trends", title: "Trends (example)", icon: "trends", width: 980, height: 640, body: main, status: [""] });

    function sortBy(key, dir) {
      view.dir = dir || (view.sort === key ? -view.dir : key === "name" ? 1 : -1);
      view.sort = key;
      if (key !== "name") period.value = view.period = key;
      render();
    }
    function render() {
      const rows = all.filter((r) => r.name.includes(view.q) && (!view.show || r.badge === view.show))
        .sort((a, b) => (view.sort === "name" ? a.name.localeCompare(b.name) : a[view.sort] - b[view.sort]) * view.dir || a.name.localeCompare(b.name));
      main.dataset.period = view.period;
      head.replaceChildren(...[["name", "Search"], ...PERIODS].map(([k, text]) => el("th", { class: "sortable p-" + k + (k === view.period ? " on" : ""), "aria-sort": view.sort === k ? (view.dir > 0 ? "ascending" : "descending") : "none" },
        el("button", { onclick: () => sortBy(k) }, text, el("span", { class: "arrow", text: view.sort === k ? (view.dir > 0 ? "▲" : "▼") : "" })))), el("th", { class: "p-line", text: "Last 12 months" }));
      body.replaceChildren(...rows.map((r) => el("tr", { class: r === view.open ? "sel" : "", onclick: () => details(r) },
        el("td", { class: "p-name" }, el("button", { class: "trend-name", "aria-expanded": String(r === view.open), text: r.name }), badge(r)),
        ...PERIODS.map(([k]) => el("td", { class: "p-" + k + (k === view.period ? " on" : "") }, changeEl(r[k]))),
        el("td", { class: "p-line" }, spark(r)))));
      empty.classList.toggle("hidden", !!rows.length);
      w.status([LOS.plural(rows.length, "search", "searches"), "Example numbers"]);
    }
    function close() {
      const name = view.open && view.open.name;
      view.open = null;
      side.classList.add("hidden");
      main.classList.remove("reading");
      render();
      const back = [...body.querySelectorAll(".trend-name")].find((b) => b.textContent === name);
      if (back) back.focus();
    }
    function details(r) {
      view.open = r;
      render();
      const title = r.name[0].toUpperCase() + r.name.slice(1);
      const closeBtn = el("button", { class: "btn small", text: "Close", onclick: close });
      const weeks = view.range;
      const growth = r.growth[weeks];
      const ranges = el("div", { class: "trend-ranges", role: "group", "aria-label": "Time range" },
        ...RANGES.map(([n, short, long]) => el("button", { class: "btn small" + (n === weeks ? " on" : ""), "aria-pressed": String(n === weeks), "aria-label": long, text: short,
          onclick: () => { view.range = LOS.prefs.trendsRange = n; LOS.savePrefs(); details(r); side.querySelector(".trend-ranges .on").focus(); } })));
      side.replaceChildren(
        el("div", { class: "trend-head" }, el("div", {}, el("span", { class: "hint", text: "Example numbers" }), el("h2", { text: title })), closeBtn),
        ranges,
        el("div", { class: "trend-growth" },
          el("div", {}, el("div", { class: "big " + (growth > 0 ? "up" : growth < 0 ? "down" : ""), text: `${growth > 0 ? "+" : growth < 0 ? "−" : ""}${Math.abs(growth)}%` }),
            el("div", { class: "hint", text: `Change in searches over the last ${RANGES.find(([n]) => n === weeks)[2]}` })),
          badge(r)),
        el("dl", { class: "trend-tiles" },
          el("div", {}, el("dt", { text: "Interest now" }), el("dd", {}, String(r.now), el("small", { text: " of 100" }))),
          el("div", {}, el("dt", { text: "Busiest month" }), el("dd", { text: r.busiest }))),
        el("div", { class: "trend-figure" }, chart(r, weeks),
          el("p", { class: "hint", text: "100 is the busiest week in the last two years. The chart shows how interest changes, not how many people searched." }), monthTable(r)),
        el("div", { class: "trend-next" },
          el("button", { class: "btn default", text: "Start a listing", onclick: () => LOS.open("wizard", { title, tags: r.name.length <= 20 ? [r.name] : [] }) }),
          el("button", { class: "btn", text: "Make a picture", onclick: () => LOS.open("studio", `Artwork for a wall print. The idea: ${r.name}.`) })));
      side.classList.remove("hidden");
      main.classList.add("reading");
      LOS.toTop(side);
      closeBtn.focus({ preventScroll: true }); // the row was redrawn, so keyboard users carry on from here
    }
    render();
    return w;
  };
})();
