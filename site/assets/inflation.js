/* The calculator on the household inflation page. The sum is the one
 * cpi_personal_index does (modules/cpi/compute.py): today's purchases priced a
 * year ago. Nothing typed here is sent, stored or put in the address. */
(function (root) {
  "use strict";

  // amounts: {category: dollars now}; index: {category: [latest, year ago]}.
  // null when nothing is spent; else the 12-month rate and what each adds, in points.
  function personalRate(amounts, index) {
    var now = 0;
    var before = 0;
    Object.keys(amounts).forEach(function (k) {
      now += amounts[k];
      before += (amounts[k] * index[k][1]) / index[k][0];
    });
    if (!(now > 0)) return null;
    var adds = {};
    Object.keys(amounts).forEach(function (k) {
      adds[k] = ((amounts[k] * (1 - index[k][1] / index[k][0])) / before) * 100;
    });
    return { rate: (now / before - 1) * 100, adds: adds };
  }

  // "1,234.50", "1 234,50", "$80": a number, null when empty, NaN when not an amount.
  function readAmount(text, lang) {
    var s = String(text).replace(/[\s\u00a0\u202f$]/g, "");
    if (!s) return null;
    // In English a comma groups thousands; in French it is the decimal sign.
    s = lang === "fr" ? s.replace(",", ".") : s.replace(/,(?=\d{3}(\D|$))/g, "");
    // Three decimals are a thousands separator of the other language: "1,200" in French.
    return /^\d+(\.\d{0,2})?$|^\.\d{1,2}$/.test(s) ? Number(s) : NaN;
  }

  if (typeof module !== "undefined" && module.exports) {
    module.exports = { personalRate: personalRate, readAmount: readAmount };
    return;
  }

  var D = JSON.parse(document.getElementById("inf-data").textContent);
  var T = D.t;
  var FR = D.lang === "fr";
  var calc = document.querySelector("[data-inf-calc]");
  var inputs = Array.prototype.slice.call(calc.querySelectorAll("[data-inf]"));
  var start = document.getElementById("inf-start");
  var out = {
    rate: calc.querySelector("[data-inf-rate]"),
    text: calc.querySelector("[data-inf-text]"),
    adds: calc.querySelector("[data-inf-adds]"),
  };
  calc.hidden = false;

  function num(v, digits) {
    return new Intl.NumberFormat(FR ? "fr-CA" : "en-CA", {
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
    }).format(v).replace("-", "\u2212");
  }
  function show(rate, text, adds) {
    // Unchanged text is left alone, so a screen reader does not repeat it.
    if (out.rate.textContent !== rate) out.rate.textContent = rate;
    if (out.text.textContent !== text) out.text.textContent = text;
    out.adds.textContent = adds || "";
  }
  function draw() {
    var amounts = {};
    var bad = [];
    inputs.forEach(function (el) {
      var v = readAmount(el.value, D.lang);
      var wrong = v !== null && isNaN(v);
      if (wrong) {
        el.setAttribute("aria-invalid", "true");
        bad.push(D.labels[el.dataset.inf]);
      } else el.removeAttribute("aria-invalid");
      if (v) amounts[el.dataset.inf] = v;
    });
    if (bad.length) return show("\u2013", T.bad.replace("{what}", bad.join(", ")));
    var r = personalRate(amounts, D.index);
    if (!r) return show("\u2013", T.none);
    // Compared as shown, to one decimal, so the sentence matches the two figures.
    var gap = Math.round(r.rate * 10) / 10 - Math.round(D.official * 10) / 10;
    gap = Math.round(gap * 10) / 10;
    var size = Math.abs(gap);
    // French takes the plural from 2; English, except at exactly 1.
    var unit = FR ? (size >= 2 ? " points" : " point") : size === 1 ? " point" : " points";
    var words = size < D.margin ? T.same : (gap > 0 ? T.higher : T.lower).replace("{gap}", num(size, 1) + unit);
    var top = Object.keys(r.adds)
      .filter(function (k) { return r.adds[k] > 0; })
      .sort(function (a, b) { return r.adds[b] - r.adds[a]; })
      .slice(0, 3)
      .map(function (k) { return D.labels[k]; });
    show(
      num(r.rate, 1) + (FR ? "\u202f%" : "%"),
      words.charAt(0).toUpperCase() + words.slice(1) + ".",
      top.length ? T.adds.replace("{what}", top.join("; ")) : ""
    );
  }
  var timer;
  inputs.forEach(function (el) {
    el.addEventListener("input", function () {
      clearTimeout(timer);
      timer = setTimeout(draw, 500);
    });
  });
  function fill() {
    var from = D.start[start.value];
    inputs.forEach(function (el) {
      el.value = from && from[el.dataset.inf] ? String(from[el.dataset.inf]) : "";
    });
    draw();
  }
  // On request only: choosing in the list must not erase what was typed.
  calc.querySelector("[data-inf-fill]").addEventListener("click", fill);
  // A browser can restore typed values on reload; read what is there.
  draw();
})(this);
