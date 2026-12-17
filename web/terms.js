/* The terms of use: accepted once for each version, before anything else opens. */
(function () {
  "use strict";
  const { el } = LOS;
  LOS.SUPPORT = "deanalexanderlewis@gmail.com";
  // Etsy asks every app that uses its API to show this, word for word
  LOS.ETSY_NOTICE = "The term 'Etsy' is a trademark of Etsy, Inc. This Application uses Etsy's API, but is not endorsed or certified by Etsy.";
  const link = (href, text) => el("a", { href, target: "_blank", rel: "noopener", text });
  LOS.supportLink = () => el("a", { href: `mailto:${LOS.SUPPORT}?subject=BatchwiseLab%20support`, text: LOS.SUPPORT });

  LOS.askTerms = () => new Promise((resolve) => {
    const agree = el("input", { type: "checkbox", onchange: () => (go.disabled = !agree.checked) });
    const go = el("button", { class: "btn default", text: "Agree and continue", disabled: true, onclick: async () => {
      go.disabled = true;
      try {
        await LOS.api("/api/terms", { version: LOS.state.terms_version });
        LOS.state.terms_accepted = true;
        w.close(true);
        resolve();
      } catch (e) { go.disabled = false; LOS.error(e, "Terms of use"); }
    } });
    const w = LOS.WM.open({ title: "Before you start", icon: "logo", modal: true, width: 520, resizable: false, onClose: () => false,
      body: el("div", { class: "page roomy terms" },
        el("p", { text: "Please read and accept the terms for using BatchwiseLab. In short: you check every change before it goes to your shop, you follow Etsy's rules, and you're responsible for your own shop and accounts." }),
        el("p", {}, link("/terms", "Terms of use"), " and ", link("/privacy", "Privacy policy")),
        el("p", { class: "small", text: 'DISCLAIMER: THIS APPLICATION IS SOLELY PROVIDED BY DEAN LEWIS (THE "APPLICATION DEVELOPER"). YOU ACKNOWLEDGE THAT ETSY, INC. AND ITS AFFILIATES ARE NOT THE APPLICATION DEVELOPER, DO NOT PROVIDE THE APPLICATION SERVICE, AND MAKE NO WARRANTIES OF ANY KIND WITH RESPECT TO THE APPLICATION OR DATA ACCESSED THROUGH IT.' }),
        el("p", { class: "small", text: LOS.ETSY_NOTICE }),
        el("label", { class: "agree" }, agree, el("span", { text: "I have read and accept the terms of use, and I'm 18 or over." })),
        el("div", { class: "buttons" }, el("button", { class: "btn", text: "I don't agree", onclick: () => LOS.open("shutdown") }), go)) });
  });
})();
