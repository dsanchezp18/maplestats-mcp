/* The Payroll page (payroll.html) as a dashboard. The page arrives with the
 * latest fiscal year drawn by scripts/build_site.py; this script redraws the
 * tiles and charts for any year and in either kind of dollars, from the JSON
 * in #pay-data (the recorded MapleStats calls), and runs the employee search
 * live against the MapleStats server: salary_search, include_names false,
 * so no name ever reaches the page. The Alberta and Ontario section redraws
 * from D.prov the same way. No dependencies, no modules. */
(function () {
  "use strict";

  var node = document.getElementById("pay-data");
  if (!node || !window.fetch) return;
  var D = JSON.parse(node.textContent);
  var T = D.t;
  var FR = D.lang === "fr";
  var LOCALE = FR ? "fr-CA" : "en-CA";
  var W = 640;
  var state = { year: D.latest, real: false, metric: "n" };

  // ---------------------------------------------------------------- format
  var nf = new Intl.NumberFormat(LOCALE, { maximumFractionDigits: 0 });
  var nf1 = new Intl.NumberFormat(LOCALE, { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  var nf2 = new Intl.NumberFormat(LOCALE, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  var NNBSP = " ";
  var NBSP = " ";
  function count(v) {
    return nf.format(v).replace(/[\s ]/g, NNBSP);
  }
  function money(v) {
    var s = count(Math.round(v));
    return FR ? s + NBSP + "$" : "$" + s;
  }
  function big(v) {
    if (v >= 1e9) {
      var b = nf2.format(v / 1e9);
      return FR ? b + NBSP + "G$" : "$" + b + " billion";
    }
    var m = nf1.format(v / 1e6);
    return FR ? m + NBSP + "M$" : "$" + m + " million";
  }
  function kd(v) {
    if (v === 0) return FR ? "0" + NBSP + "$" : "$0";
    var k = count(v / 1000);
    return FR ? k + NNBSP + "k$" : "$" + k + "k";
  }
  function axisMoney(v) {
    if (v >= 1e9) return FR ? nf1.format(v / 1e9) + NNBSP + "G$" : "$" + nf1.format(v / 1e9) + "B";
    if (v >= 1e6) return FR ? count(v / 1e6) + NNBSP + "M$" : "$" + count(v / 1e6) + "M";
    return kd(v);
  }
  function pct(v) {
    return nf1.format(v).replace(/[\s ]/g, NNBSP) + (FR ? NNBSP + "%" : "%");
  }
  function signed(v) {
    var r = Math.round(v * 10) / 10;
    var s = pct(Math.abs(v));
    return r > 0 ? "+" + s : r < 0 ? "−" + s : s;
  }
  function fye(y) {
    return FR ? y - 1 + "-" + y : "FYE" + NBSP + y;
  }
  function fill(s, vars) {
    return s.replace(/\{(\w+)\}/g, function (_, k) {
      return vars[k];
    });
  }
  function esc(s) {
    return String(s).replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  }
  function label(key) {
    return D.labels[key] || key;
  }
  function group(key) {
    var i = D.top.indexOf(key);
    return i < 0 ? 8 : i + 1;
  }
  function dollarsNote() {
    return state.real ? fill(T.real_note, { latest: fye(D.latest) }) : T.nominal_note;
  }
  // A dollar figure of year y, in the dollars the reader chose.
  function inDollars(v, y) {
    return state.real ? v * D.y[y].f : v;
  }

  // ---------------------------------------------------------------- svg
  function n(x) {
    return Math.round(x * 10) / 10;
  }
  function ticks(max) {
    if (max <= 0) return [0];
    var raw = max / 5;
    var mag = Math.pow(10, Math.floor(Math.log10(raw)));
    var step = [1, 2, 2.5, 5, 10].map(function (m) {
      return m * mag;
    }).find(function (s) {
      return s >= raw;
    });
    var out = [];
    for (var v = 0; v <= max + step * 0.001; v += step) out.push(v);
    if (out[out.length - 1] < max) out.push(out[out.length - 1] + step);
    return out;
  }
  function open(h, title) {
    return (
      '<svg class="chart play pay-chart" viewBox="0 0 ' + W + " " + h +
      '" role="img" aria-label="' + esc(title) + '"><title>' + esc(title) + "</title>"
    );
  }
  function text(x, y, s, cls, anchor) {
    return (
      '<text class="' + cls + '" x="' + n(x) + '" y="' + n(y) + '"' +
      (anchor ? ' text-anchor="' + anchor + '"' : "") + ">" + esc(s) + "</text>"
    );
  }
  function yGrid(tk, left, right, y, fmt) {
    return tk
      .map(function (v, i) {
        return (
          '<line class="c-grid' + (i === 0 ? " c-base" : "") + '" x1="' + left + '" y1="' + n(y(v)) +
          '" x2="' + right + '" y2="' + n(y(v)) + '"/>' + text(left - 8, y(v) + 3.8, fmt(v), "c-axis", "end")
        );
      })
      .join("");
  }
  function table(id, caption, head, rows) {
    return (
      '<details class="chart-data" id="' + id + '"><summary>' + esc(T.show_data) +
      '</summary><div class="table-wrap" role="region" tabindex="0" aria-label="' + esc(caption) +
      '"><table class="chart-table"><caption>' + esc(caption) + "</caption><thead><tr>" +
      head.map(function (h) {
        return '<th scope="col">' + esc(h) + "</th>";
      }).join("") + "</tr></thead><tbody>" +
      rows.map(function (r) {
        return "<tr>" + r.map(function (c, i) {
          return i === 0 ? '<th scope="row">' + esc(c) + "</th>" : '<td class="num">' + esc(c) + "</td>";
        }).join("") + "</tr>";
      }).join("") + "</tbody></table></div></details>"
    );
  }
  function legend(items) {
    return (
      '<ul class="pay-legend">' +
      items.map(function (it) {
        return '<li><i class="' + it[0] + '" aria-hidden="true"></i>' + esc(it[1]) + "</li>";
      }).join("") + "</ul>"
    );
  }
  function slot(key) {
    return document.querySelector('[data-pay="' + key + '"]');
  }
  function put(key, title, html) {
    var fig = slot(key);
    if (!fig) return;
    var t = fig.querySelector("[data-pay-title]");
    if (t && title) t.textContent = title;
    fig.querySelector("[data-pay-slot]").innerHTML = html;
  }

  // ---------------------------------------------------------------- tiles
  function tiles() {
    var y = state.year;
    var now = D.y[y];
    var before = D.y[y - 1];
    var vs = " " + T.vs + " " + fye(y - 1);
    function change(key, dollars) {
      if (!before) return "";
      var a = dollars ? inDollars(now[key], y) : now[key];
      var b = dollars ? inDollars(before[key], y - 1) : before[key];
      return signed((a / b - 1) * 100) + vs;
    }
    var set = {
      n: [count(now.n), change("n")],
      total: [big(inDollars(now.total, y)), change("total", true)],
      median: [money(inDollars(now.median, y)), change("median", true)],
      mean: [money(inDollars(now.mean, y)), change("mean", true)],
      n_adj: [count(now.n_adj), (FR ? "seuil de " : "bar ") + money(inDollars(now.bar, y))],
      max: [money(inDollars(now.max, y)), null],
    };
    Object.keys(set).forEach(function (k) {
      var li = document.querySelector('[data-tile="' + k + '"]');
      if (!li) return;
      li.querySelector("[data-v]").textContent = set[k][0];
      var p = li.querySelector("[data-p]");
      if (k === "max") {
        p.textContent = now.top || T.no_title;
        if (now.top) p.setAttribute("lang", "en");
        else p.removeAttribute("lang");
      } else {
        p.textContent = set[k][1];
      }
    });
  }

  // ---------------------------------------------------------------- histogram
  function hist() {
    var y = state.year;
    var bars = [];
    var over = 0;
    D.bands[y].forEach(function (b) {
      if (b[0] >= D.cap) over += b[1];
      else bars.push([b[0], b[1]]);
    });
    bars.push([D.cap, over]);
    var title = fill(T.hist_label, { year: fye(y) });
    var h = 300, top = 14, bottom = 270, left = 52, right = W - 6;
    var max = Math.max.apply(null, bars.map(function (b) { return b[1]; }));
    var tk = ticks(max);
    var hi = tk[tk.length - 1];
    var yv = function (v) { return bottom - (v / hi) * (bottom - top); };
    var step = (right - left) / bars.length;
    var bw = Math.max(step - 2, 2);
    var svg = open(h, title) + yGrid(tk, left, right, yv, count);
    bars.forEach(function (b, i) {
      var x = left + i * step + 1;
      var last = i === bars.length - 1;
      var name = last ? kd(b[0]) + " " + T.and_up : kd(Math.max(b[0], 75000)) + "–" + kd(b[0] + 10000);
      svg +=
        '<rect class="c-bar" x="' + n(x) + '" y="' + n(yv(b[1])) + '" width="' + n(bw) + '" height="' +
        n(bottom - yv(b[1])) + '" data-tip="' + esc(name + ": " + count(b[1])) + '"></rect>';
      if (i % 3 === 0 || last) {
        svg += text(x + bw / 2, bottom + 16, last ? kd(b[0]) + "+" : kd(Math.max(b[0], 75000)), "c-axis", "middle");
      }
    });
    svg += "</svg>";
    var rows = bars.map(function (b, i) {
      var last = i === bars.length - 1;
      return [last ? kd(b[0]) + " " + T.and_up : kd(Math.max(b[0], 75000)) + "–" + kd(b[0] + 10000), count(b[1])];
    });
    put("hist", title, svg + table("data-pay-hist-" + y, title, [T.hist_head_band, T.hist_head_n], rows));
  }

  // ---------------------------------------------------------------- categories
  function cats() {
    var y = state.year;
    var rows = D.cats[y];
    var shown = rows.slice(0, 14);
    var title = fill(T.cat_label, { year: fye(y) });
    var rowH = 22, top = 6, labelW = 214, left = labelW + 8, right = W - 70;
    var h = top + shown.length * rowH + 22;
    var max = Math.max.apply(null, shown.map(function (r) { return r[1]; }));
    var tk = ticks(max);
    var hi = tk[tk.length - 1];
    var x = function (v) { return left + (v / hi) * (right - left); };
    var bottom = top + shown.length * rowH;
    var svg = open(h, title);
    tk.forEach(function (v, i) {
      svg += '<line class="c-grid' + (i === 0 ? " c-base" : "") + '" x1="' + n(x(v)) + '" y1="' + top +
        '" x2="' + n(x(v)) + '" y2="' + bottom + '"/>' + text(x(v), bottom + 15, count(v), "c-axis", "middle");
    });
    shown.forEach(function (r, i) {
      var yy = top + i * rowH;
      var name = label(r[0]);
      var short = name.length > 32 ? name.slice(0, 31) + "…" : name;
      svg += text(labelW, yy + rowH / 2 + 4, short, "c-label", "end");
      svg += '<rect class="pc-' + group(r[0]) + '" x="' + left + '" y="' + n(yy + 3) + '" width="' +
        n(Math.max(x(r[1]) - left, 1)) + '" height="' + (rowH - 6) + '" data-tip="' +
        esc(name + ": " + count(r[1]) + " · " + T.cat_head_median.toLowerCase() + " " + money(inDollars(r[2], y))) + '"></rect>';
      svg += text(x(r[1]) + 6, yy + rowH / 2 + 4, count(r[1]), "c-value");
    });
    svg += "</svg>";
    var data = rows.map(function (r) {
      return [label(r[0]), count(r[1]), money(inDollars(r[2], y))];
    });
    put("cat", title, svg + table("data-pay-cat-" + y, title, [T.cat_head, T.cat_head_n, T.cat_head_median + " (" + dollarsNote() + ")"], data));
  }

  // ---------------------------------------------------------------- trend
  var METRIC = {
    n: { name: T.employees, money: false },
    median: { name: T.median, money: true },
    mean: { name: T.mean, money: true },
    total: { name: T.total, money: true },
  };
  function trend() {
    var m = METRIC[state.metric];
    var years = D.years;
    var lines = [years.map(function (y) {
      var v = D.y[y][state.metric];
      return m.money ? inDollars(v, y) : v;
    })];
    if (state.metric === "n") lines.push(years.map(function (y) { return D.y[y].n_adj; }));
    var title = fill(T.trend_label, { metric: m.name, year: fye(D.latest) }) + (m.money ? ", " + dollarsNote() : "");
    var h = 290, top = 12, bottom = 262, left = 64, right = W - 14;
    var max = Math.max.apply(null, lines[0].concat(lines[1] || []));
    var tk = ticks(max);
    var hi = tk[tk.length - 1];
    var fmtAxis = m.money ? axisMoney : count;
    var fmtVal = state.metric === "total" ? big : m.money ? money : count;
    var yv = function (v) { return bottom - (v / hi) * (bottom - top); };
    var xv = function (i) { return left + 10 + (i / (years.length - 1)) * (right - left - 20); };
    var svg = open(h, title) + yGrid(tk, left, right, yv, fmtAxis);
    years.forEach(function (y, i) {
      if ((D.latest - y) % 3 === 0) svg += text(xv(i), bottom + 17, String(y), "c-axis", "middle");
    });
    lines.forEach(function (vals, li) {
      svg += '<path class="' + (li ? "pay-line-2" : "pay-line") + '" d="' + vals.map(function (v, i) {
        return (i ? "L" : "M") + n(xv(i)) + " " + n(yv(v));
      }).join("") + '"/>';
    });
    years.forEach(function (y, i) {
      var on = y === state.year;
      var tip = fye(y) + ": " + fmtVal(lines[0][i]) + (lines[1] ? " · " + T.adj_bar + ": " + count(lines[1][i]) : "");
      svg += '<circle class="pay-dot' + (on ? " pay-mark-on" : "") + '" cx="' + n(xv(i)) + '" cy="' + n(yv(lines[0][i])) +
        '" r="' + (on ? 5.5 : 3.5) + '" data-tip="' + esc(tip) + '" data-year="' + y + '"></circle>';
    });
    svg += "</svg>";
    var key = lines[1]
      ? legend([["pay-key-line pc-1", T.fixed_bar], ["pay-key-line pay-key-line-2", T.adj_bar]])
      : "";
    var head = [T.trend_head, m.name].concat(lines[1] ? [T.adj_bar] : []);
    var rows = years.slice().reverse().map(function (y) {
      var i = years.indexOf(y);
      return [fye(y), fmtVal(lines[0][i])].concat(lines[1] ? [count(lines[1][i])] : []);
    });
    put("trend", m.money ? m.name + " (" + dollarsNote() + ")" : m.name, key + svg + table("data-pay-trend-" + state.metric, title, head, rows));
  }

  // ---------------------------------------------------------------- role mix
  function mix() {
    var years = D.years.filter(function (y) { return y >= D.firstTitled; });
    var names = D.top.map(label).concat([D.rest]);
    var shares = years.map(function (y) {
      var t = [0, 0, 0, 0, 0, 0, 0, 0];
      D.cats[y].forEach(function (r) { t[group(r[0]) - 1] += r[1]; });
      var whole = t.reduce(function (a, b) { return a + b; }, 0);
      return t.map(function (v) { return (v / whole) * 100; });
    });
    var title = fill(T.mix_label, { year: fye(D.latest) });
    var h = 300, top = 8, bottom = 272, left = 40, right = W - 6;
    var step = (right - left) / years.length;
    var bw = step - 4;
    var yv = function (v) { return bottom - (v / 100) * (bottom - top); };
    var svg = open(h, title) + yGrid([0, 25, 50, 75, 100], left, right, yv, function (v) { return pct(v).replace(/[.,]0/, ""); });
    years.forEach(function (y, i) {
      var x = left + i * step + 2;
      var acc = 0;
      shares[i].forEach(function (s, g) {
        var y0 = yv(acc), y1 = yv(acc + s);
        acc += s;
        if (s <= 0) return;
        // A 1-unit surface gap between stacked segments.
        svg += '<rect class="pc-' + (g + 1) + (y === state.year ? " pay-mark-on" : "") + '" x="' + n(x) + '" y="' + n(y1 + 0.5) +
          '" width="' + n(bw) + '" height="' + n(Math.max(y0 - y1 - 1, 0.5)) + '" data-tip="' +
          esc(fye(y) + " · " + names[g] + ": " + pct(s)) + '" data-year="' + y + '"></rect>';
      });
      if ((D.latest - y) % 3 === 0) svg += text(x + bw / 2, bottom + 16, String(y), "c-axis", "middle");
    });
    svg += "</svg>";
    var key = legend(names.map(function (nm, g) { return ["pc-" + (g + 1), nm]; }));
    var rows = years.slice().reverse().map(function (y) {
      var i = years.indexOf(y);
      return [fye(y)].concat(shares[i].map(pct));
    });
    put("mix", null, key + svg + table("data-pay-mix", title, [T.mix_head].concat(names), rows));
  }

  // ---------------------------------------------------------------- tooltip
  var tip = document.createElement("div");
  tip.className = "pay-tip";
  tip.hidden = true;
  tip.setAttribute("aria-hidden", "true");
  document.body.appendChild(tip);
  document.addEventListener("pointermove", function (e) {
    var el = e.target.closest && e.target.closest(".pay-chart [data-tip]");
    if (!el) {
      tip.hidden = true;
      return;
    }
    tip.textContent = el.getAttribute("data-tip");
    tip.hidden = false;
    var x = Math.min(e.clientX + 14, window.innerWidth - tip.offsetWidth - 8);
    tip.style.left = x + "px";
    tip.style.top = e.clientY + 16 + "px";
  });
  // Choosing a year on the trend or mix chart chooses it for the whole page.
  document.addEventListener("click", function (e) {
    var el = e.target.closest && e.target.closest(".pay-chart [data-year]");
    if (!el) return;
    var picker = document.querySelector("[data-pay-year]");
    picker.value = el.getAttribute("data-year");
    picker.dispatchEvent(new Event("change"));
  });

  function draw() {
    tiles();
    hist();
    cats();
    trend();
    mix();
  }

  var picker = document.querySelector("[data-pay-year]");
  picker.addEventListener("change", function () {
    state.year = Number(picker.value);
    draw();
  });
  document.querySelectorAll('input[name="pay-dollars"]').forEach(function (r) {
    r.addEventListener("change", function () {
      state.real = r.value === "real" && r.checked;
      draw();
    });
  });
  document.querySelectorAll('input[name="pay-metric"]').forEach(function (r) {
    r.addEventListener("change", function () {
      if (r.checked) state.metric = r.value;
      trend();
    });
  });
  draw();

  // ---------------------------------------------------------------- other provinces
  var prov = { key: Object.keys(D.prov)[0], year: null };
  function provSlot(key) {
    return document.querySelector('[data-prov="' + key + '"]');
  }
  function provPut(key, title, html) {
    var fig = provSlot(key);
    if (!fig) return;
    var t = fig.querySelector("[data-pay-title]");
    if (t && title) t.textContent = title;
    fig.querySelector("[data-pay-slot]").innerHTML = html;
    var src = fig.querySelector("[data-prov-source]");
    if (src) src.innerHTML = D.prov[prov.key].source;
  }
  function provTiles() {
    var P = D.prov[prov.key];
    var y = prov.year;
    var now = P.y[y];
    var before = P.y[y - 1];
    var vs = " " + T.vs + " " + (y - 1);
    function change(k) {
      return before ? signed((now[k] / before[k] - 1) * 100) + vs : "";
    }
    var set = {
      n: [count(now.n), change("n")],
      total: [big(now.total), change("total")],
      median: [money(now.median), change("median")],
      max: [money(now.max), [now.top, now.where].filter(Boolean).join(" · ")],
    };
    Object.keys(set).forEach(function (k) {
      var li = document.querySelector('[data-prov-tile="' + k + '"]');
      if (!li) return;
      li.querySelector("[data-v]").textContent = set[k][0];
      var p = li.querySelector("[data-p]");
      p.textContent = set[k][1];
      if (k === "max") p.setAttribute("lang", "en");
    });
  }
  function provSectors() {
    var P = D.prov[prov.key];
    var y = prov.year;
    var rows = P.sectors[y] || [];
    var shown = rows.slice(0, 14);
    var title = fill(T.prov_sector, { who: P.who, groups: P.groups, year: y });
    var rowH = 22, top = 6, labelW = 250, left = labelW + 8, right = W - 70;
    var h = top + shown.length * rowH + 22;
    var max = Math.max.apply(null, shown.map(function (r) { return r[1]; }).concat([1]));
    var tk = ticks(max);
    var hi = tk[tk.length - 1];
    var x = function (v) { return left + (v / hi) * (right - left); };
    var bottom = top + shown.length * rowH;
    var svg = open(h, title);
    tk.forEach(function (v, i) {
      svg += '<line class="c-grid' + (i === 0 ? " c-base" : "") + '" x1="' + n(x(v)) + '" y1="' + top +
        '" x2="' + n(x(v)) + '" y2="' + bottom + '"/>' + text(x(v), bottom + 15, count(v), "c-axis", "middle");
    });
    shown.forEach(function (r, i) {
      var yy = top + i * rowH;
      var short = r[0].length > 38 ? r[0].slice(0, 37) + "…" : r[0];
      svg += text(labelW, yy + rowH / 2 + 4, short, "c-label", "end");
      svg += '<rect class="pc-1" x="' + left + '" y="' + n(yy + 3) + '" width="' +
        n(Math.max(x(r[1]) - left, 1)) + '" height="' + (rowH - 6) + '" data-tip="' +
        esc(r[0] + ": " + count(r[1]) + " · " + T.median.toLowerCase() + " " + money(r[2])) + '"></rect>';
      svg += text(x(r[1]) + 6, yy + rowH / 2 + 4, count(r[1]), "c-value");
    });
    svg += "</svg>";
    var data = rows.map(function (r) { return [r[0], count(r[1]), money(r[2])]; });
    provPut("sector", title, svg + table("data-pay-prov-sector-" + prov.key + "-" + y, title, [T.prov_head_group, T.prov_n, T.median], data));
  }
  function provTrend() {
    var P = D.prov[prov.key];
    var years = P.years;
    var vals = years.map(function (y) { return P.y[y].n; });
    var title = fill(T.prov_trend, { who: P.who, first: years[0], year: P.latest });
    var h = 260, top = 12, bottom = 232, left = 64, right = W - 14;
    var tk = ticks(Math.max.apply(null, vals));
    var hi = tk[tk.length - 1];
    var yv = function (v) { return bottom - (v / hi) * (bottom - top); };
    var xv = function (i) { return left + 10 + (i / Math.max(years.length - 1, 1)) * (right - left - 20); };
    var svg = open(h, title) + yGrid(tk, left, right, yv, count);
    years.forEach(function (y, i) {
      svg += text(xv(i), bottom + 17, String(y), "c-axis", "middle");
    });
    svg += '<path class="pay-line" d="' + vals.map(function (v, i) {
      return (i ? "L" : "M") + n(xv(i)) + " " + n(yv(v));
    }).join("") + '"/>';
    years.forEach(function (y, i) {
      var on = y === prov.year;
      svg += '<circle class="pay-dot' + (on ? " pay-mark-on" : "") + '" cx="' + n(xv(i)) + '" cy="' + n(yv(vals[i])) +
        '" r="' + (on ? 5.5 : 3.5) + '" data-tip="' + esc(y + ": " + count(vals[i])) + '" data-prov-year="' + y + '"></circle>';
    });
    svg += "</svg>";
    var rows = years.slice().reverse().map(function (y) {
      return [String(y), count(P.y[y].n), money(P.y[y].median), money(P.y[y].max)];
    });
    provPut("trend", title, svg + table("data-pay-prov-trend-" + prov.key, title, [T.prov_head_year, T.prov_n, T.median, T.max], rows));
  }
  var provYear = document.querySelector("[data-prov-year]");
  function provDraw() {
    provTiles();
    provSectors();
    provTrend();
  }
  function provChoose(key) {
    var P = D.prov[key];
    prov.key = key;
    if (!P.y[prov.year]) prov.year = P.latest;
    provYear.innerHTML = P.years.slice().reverse().map(function (y) {
      return '<option value="' + y + '"' + (y === prov.year ? " selected" : "") + ">" + y + "</option>";
    }).join("");
    provDraw();
  }
  if (provYear && D.prov) {
    prov.year = Number(provYear.value);
    document.querySelectorAll('input[name="pay-prov"]').forEach(function (r) {
      r.addEventListener("change", function () {
        if (r.checked) provChoose(r.value);
      });
    });
    provYear.addEventListener("change", function () {
      prov.year = Number(provYear.value);
      provDraw();
    });
    document.addEventListener("click", function (e) {
      var el = e.target.closest && e.target.closest(".pay-chart [data-prov-year]");
      if (!el) return;
      prov.year = Number(el.getAttribute("data-prov-year"));
      provYear.value = String(prov.year);
      provDraw();
    });
    provDraw();
  }

  // ---------------------------------------------------------------- live search
  // A minimal MCP client: initialize once, then tools/call through call_tool.
  var session = null;
  var rpcId = 0;
  async function post(body, sid) {
    var headers = {
      "Content-Type": "application/json",
      Accept: "application/json, text/event-stream",
      "MCP-Protocol-Version": "2025-06-18",
    };
    if (sid) headers["Mcp-Session-Id"] = sid;
    var r = await fetch(D.mcp, { method: "POST", headers: headers, body: JSON.stringify(body) });
    return r;
  }
  function parse(text, id) {
    var messages = [];
    if (text.trim().charAt(0) === "{") messages.push(JSON.parse(text));
    text.split("\n").forEach(function (line) {
      if (line.indexOf("data:") === 0) {
        try {
          messages.push(JSON.parse(line.slice(5)));
        } catch (_) {
          /* a keep-alive or partial line */
        }
      }
    });
    return messages.find(function (m) { return m.id === id; });
  }
  async function connect() {
    var r = await post({
      jsonrpc: "2.0",
      id: ++rpcId,
      method: "initialize",
      params: { protocolVersion: "2025-06-18", capabilities: {}, clientInfo: { name: "maplestats-site", version: "1" } },
    });
    if (!r.ok) throw new Error("HTTP " + r.status);
    var sid = r.headers.get("Mcp-Session-Id");
    await r.text();
    await post({ jsonrpc: "2.0", method: "notifications/initialized" }, sid);
    return sid;
  }
  async function callTool(name, args, retried) {
    if (!session) session = await connect();
    var id = ++rpcId;
    var r = await post(
      { jsonrpc: "2.0", id: id, method: "tools/call", params: { name: "call_tool", arguments: { name: name, arguments: args, detail: "full" } } },
      session
    );
    if ((r.status === 404 || r.status === 400) && !retried) {
      session = null;
      return callTool(name, args, true);
    }
    if (!r.ok) throw new Error("HTTP " + r.status);
    var msg = parse(await r.text(), id);
    if (!msg) throw new Error("no answer");
    if (msg.error) throw new Error(msg.error.message);
    var res = msg.result;
    if (res.isError) throw new Error(((res.content || [])[0] || {}).text || "error");
    var data = res.structuredContent || JSON.parse(res.content[0].text);
    return data.result || data;
  }

  var form = document.querySelector("[data-pay-ledger-form]");
  var body = document.querySelector("[data-pay-ledger]");
  var status = document.querySelector("[data-pay-status]");
  var ledger = body.closest("table");
  var prev = document.querySelector("[data-pay-prev]");
  var next = document.querySelector("[data-pay-next]");
  var pageLabel = document.querySelector("[data-pay-page]");
  var LIMIT = 25;
  var offset = 0;
  var pager = document.querySelector("[data-pay-pager]");
  pager.hidden = true;

  // Ontario's search service pages no deeper than 10,000 rows.
  var WINDOW = { on: 10000 };
  var provinceSelect = form.querySelector("[data-pay-province]");
  var yearSelect = form.querySelector('select[name="year"]');
  var bcYearOptions = yearSelect.innerHTML;
  var captionNode = document.querySelector("[data-pay-caption]");
  var bcCaption = captionNode.textContent;
  function province() {
    return provinceSelect ? provinceSelect.value : "bc";
  }
  function setProvince() {
    var key = province();
    form.querySelectorAll("[data-pay-only]").forEach(function (el) {
      el.hidden = el.getAttribute("data-pay-only").split(" ").indexOf(key) < 0;
    });
    if (key === "bc") {
      yearSelect.innerHTML = bcYearOptions;
      yearSelect.value = "";
      captionNode.textContent = bcCaption;
    } else {
      var P = D.prov[key];
      yearSelect.innerHTML = '<option value="">' + esc(T.all_years) + "</option>" +
        P.years.slice().reverse().map(function (y) { return '<option value="' + y + '">' + y + "</option>"; }).join("");
      captionNode.textContent = P.who + " · " + T.col_employer + ", " + T.col_cal_year.toLowerCase();
    }
    document.querySelector("[data-pay-col-group]").textContent = key === "bc" ? T.col_category : T.col_employer;
    document.querySelector("[data-pay-col-year]").textContent = key === "bc" ? T.col_year : T.col_cal_year;
    document.querySelector("[data-pay-year-name]").textContent = key === "bc" ? T.col_year : T.col_cal_year;
  }
  if (provinceSelect) {
    provinceSelect.addEventListener("change", function () {
      setProvince();
    });
  }

  function query() {
    var f = new FormData(form);
    var key = province();
    var args = { jurisdiction: key, include_names: false, limit: LIMIT, offset: offset, sort: f.get("sort") || "amount_desc", lang: D.lang };
    if (f.get("year")) args.fiscal_year = Number(f.get("year"));
    if (key === "bc" && f.get("category")) args.inferred_category = f.get("category");
    var employer = String(f.get("employer") || "").trim();
    if (key !== "bc" && employer) args.employer = employer.slice(0, 100);
    var title = String(f.get("title") || "").trim();
    if (title) args.position_title = title.slice(0, 100);
    var min = Number(f.get("min"));
    if (min > 0) args.min_amount = min;
    return args;
  }
  function rowHtml(r) {
    var title = r.position_title
      ? '<td lang="en">' + esc(r.position_title) + "</td>"
      : "<td>" + esc(T.untitled) + "</td>";
    var bc = province() === "bc";
    var group = bc ? "<td>" + esc(label(r.inferred_category)) + "</td>" : '<td lang="en">' + esc(r.employer || "") + "</td>";
    return "<tr>" + title + group + '<td class="num">' + (bc ? fye(r.fiscal_year) : r.fiscal_year) +
      '</td><td class="num">' + money(r.amount) + "</td></tr>";
  }
  async function search() {
    ledger.setAttribute("aria-busy", "true");
    status.classList.remove("is-down");
    status.textContent = T.ledger_wait;
    try {
      var res = await callTool("salary_search", query());
      // The server was asked for no names; drop any that came anyway.
      var rows = (res.rows || []).map(function (r) {
        return { position_title: r.position_title, inferred_category: r.inferred_category, employer: r.employer, fiscal_year: r.fiscal_year, amount: r.amount };
      });
      body.innerHTML = rows.length ? rows.map(rowHtml).join("") : '<tr><td colspan="4">' + esc(T.ledger_none) + "</td></tr>";
      var total = res.total_matches || 0;
      status.textContent = fill(T.ledger_live, { n: count(total) });
      var reach = Math.min(total, WINDOW[province()] || total);
      var pages = Math.max(1, Math.ceil(reach / LIMIT));
      pageLabel.textContent = fill(T.page, { page: count(offset / LIMIT + 1), pages: count(pages) });
      prev.disabled = offset === 0;
      next.disabled = offset + LIMIT >= reach;
      pager.hidden = false;
    } catch (err) {
      status.classList.add("is-down");
      var why = String(err.message || err);
      // A server without the salary_ tools yet answers "Unknown tool".
      why = /unknown.tool/i.test(why) ? T.not_deployed : why.slice(0, 120);
      status.textContent = fill(T.ledger_down, { why: why, year: fye(D.latest) });
      pager.hidden = true;
    } finally {
      ledger.removeAttribute("aria-busy");
    }
  }
  form.addEventListener("submit", function (e) {
    e.preventDefault();
    offset = 0;
    search();
  });
  form.querySelectorAll("select").forEach(function (s) {
    s.addEventListener("change", function () {
      offset = 0;
      search();
    });
  });
  prev.addEventListener("click", function () {
    offset = Math.max(0, offset - LIMIT);
    search();
  });
  next.addEventListener("click", function () {
    offset += LIMIT;
    search();
  });
})();
