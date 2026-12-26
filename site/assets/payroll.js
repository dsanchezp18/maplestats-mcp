/* The Payroll page (payroll.html) as a dashboard. The page arrives with the
 * latest fiscal year drawn by scripts/build_site.py; this script redraws the
 * tiles and charts for any year and in either kind of dollars, from the JSON
 * in #pay-data (the recorded MapleStats calls), and runs the employee search
 * live against the MapleStats server: salary_search, include_names false,
 * so no name ever reaches the page. Alberta and Ontario, chosen with the
 * province switch, redraw the same way from D.prov. No dependencies, no
 * modules. */
(function () {
  "use strict";

  var node = document.getElementById("pay-data");
  if (!node || !window.fetch) return;
  var D = JSON.parse(node.textContent);
  var T = D.t;
  var FR = D.lang === "fr";
  var LOCALE = FR ? "fr-CA" : "en-CA";
  var W = 640;
  // year: B.C.'s fiscal year; pyear: the other province's calendar year.
  // cat: B.C.'s role category; group and pbars: the other province's sector
  // picked for the trend, and what its sector bars show.
  var state = { prov: "bc", tab: "ledger", year: D.latest, pyear: null, real: false, metric: "n", cat: "", group: "", pbars: "n" };

  // The view lives in the address (?prov=on&tab=trends&year=2023&...), so a
  // link reopens it. Unknown or out-of-range values fall back to the defaults.
  var url = new URLSearchParams(location.search);
  function has(o, k) {
    return !!o && k !== null && Object.prototype.hasOwnProperty.call(o, k);
  }
  if (has(D.prov, url.get("prov"))) state.prov = url.get("prov");
  if (url.get("tab") === "trends") state.tab = "trends";
  if (state.prov === "bc" && has(D.y, url.get("year"))) state.year = Number(url.get("year"));
  if (state.prov !== "bc") {
    state.pyear = has(D.prov[state.prov].y, url.get("year")) ? Number(url.get("year")) : D.prov[state.prov].latest;
  }
  if (url.get("dollars") === "real") state.real = true;
  if (["n", "total", "median", "mean"].indexOf(url.get("metric")) >= 0) state.metric = url.get("metric");
  if (has(D.labels, url.get("cat"))) state.cat = url.get("cat");
  if (url.get("group")) state.group = url.get("group");
  if (url.get("bars") === "median") state.pbars = "median";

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
    var head = document.querySelector("[data-pay-year-head]");
    if (head) head.textContent = fill(T.year_head, { year: fye(y) });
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
  // One category's figure for year y: [category, employees, median, total].
  function catValue(y, metric) {
    var r = D.cats[y].find(function (row) { return row[0] === state.cat; });
    if (!r) return metric === "n" || metric === "total" ? 0 : null;
    return { n: r[1], median: r[2], total: r[3], mean: r[3] / r[1] }[metric];
  }
  function trend() {
    var m = METRIC[state.metric];
    // A category exists only from the first year with job titles.
    var years = state.cat
      ? D.years.filter(function (y) { return y >= D.firstTitled; })
      : D.years;
    var lines = [years.map(function (y) {
      var v = state.cat ? catValue(y, state.metric) : D.y[y][state.metric];
      return v === null ? null : m.money ? inDollars(v, y) : v;
    })];
    if (state.metric === "n" && !state.cat) lines.push(years.map(function (y) { return D.y[y].n_adj; }));
    var note = document.querySelector("[data-pay-trend-note]");
    if (note) {
      note.textContent = state.cat
        ? fill(T.trend_note_cat, { cat: label(state.cat), first: fye(D.firstTitled) })
        : state.metric === "n" ? T.trend_note_all : T.trend_note_fixed;
    }
    var name = state.cat ? m.name + " · " + label(state.cat) : m.name;
    var title = fill(T.trend_label, { metric: name, year: fye(D.latest) }) + (m.money ? ", " + dollarsNote() : "");
    var h = 290, top = 12, bottom = 262, left = 64, right = W - 14;
    var max = Math.max.apply(null, lines[0].concat(lines[1] || []).filter(function (v) { return v !== null; }));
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
      // A year without a value breaks the line rather than dropping to zero.
      var d = "";
      vals.forEach(function (v, i) {
        if (v === null) return;
        d += (i && vals[i - 1] !== null ? "L" : "M") + n(xv(i)) + " " + n(yv(v));
      });
      svg += '<path class="' + (li ? "pay-line-2" : "pay-line") + '" d="' + d + '"/>';
    });
    years.forEach(function (y, i) {
      if (lines[0][i] === null) return;
      var on = y === state.year;
      var tip = fye(y) + ": " + fmtVal(lines[0][i]) + (lines[1] ? " · " + T.adj_bar + ": " + count(lines[1][i]) : "");
      svg += '<circle class="pay-dot' + (on ? " pay-mark-on" : "") + '" cx="' + n(xv(i)) + '" cy="' + n(yv(lines[0][i])) +
        '" r="' + (on ? 5.5 : 3.5) + '" data-tip="' + esc(tip) + '" data-year="' + y + '"></circle>';
    });
    svg += "</svg>";
    var key = lines[1]
      ? legend([["pay-key-line pc-1", T.fixed_bar], ["pay-key-line pay-key-line-2", T.adj_bar]])
      : "";
    var head = [T.trend_head, name].concat(lines[1] ? [T.adj_bar] : []);
    var rows = years.slice().reverse().map(function (y) {
      var i = years.indexOf(y);
      return [fye(y), lines[0][i] === null ? "–" : fmtVal(lines[0][i])].concat(lines[1] ? [count(lines[1][i])] : []);
    });
    put("trend", m.money ? name + " (" + dollarsNote() + ")" : name, key + svg + table("data-pay-trend-" + state.metric, title, head, rows));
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

  // ---------------------------------------------------------------- Alberta and Ontario
  // The same dashboard from D.prov: calendar years, sectors (Ontario) or
  // ministries (Alberta) in place of role categories, each province's own
  // CPI for dollars of its latest year.
  function P() {
    return D.prov[state.prov];
  }
  function provPut(key, title, html) {
    var fig = document.querySelector('[data-prov="' + key + '"]');
    if (!fig) return;
    var t = fig.querySelector("[data-pay-title]");
    if (t && title) t.textContent = title;
    fig.querySelector("[data-pay-slot]").innerHTML = html;
  }
  function pDollars(v, y) {
    return state.real ? v * P().y[y].f : v;
  }
  function pNote() {
    return state.real ? fill(T.prov_real_note, { latest: P().latest }) : T.nominal_note;
  }
  function provTiles() {
    var p = P();
    var y = state.pyear;
    var now = p.y[y];
    var before = p.y[y - 1];
    var vs = " " + T.vs + " " + (y - 1);
    function change(k, dollars) {
      if (!before) return "";
      var a = dollars ? pDollars(now[k], y) : now[k];
      var b = dollars ? pDollars(before[k], y - 1) : before[k];
      return signed((a / b - 1) * 100) + vs;
    }
    var indexed = "n_adj" in now;
    var set = {
      n: [count(now.n), change("n")],
      total: [big(pDollars(now.total, y)), change("total", true)],
      median: [money(pDollars(now.median, y)), change("median", true)],
      mean: [money(pDollars(now.mean, y)), change("mean", true)],
      adj: indexed
        ? [count(now.n_adj), T.bar_word + " " + money(pDollars(now.adj_bar, y))]
        : [now.bar ? money(pDollars(now.bar, y)) : T.bar_unknown, T.prov_bar_note],
      max: [money(pDollars(now.max, y)), [now.top, now.where].filter(Boolean).join(" · ")],
    };
    Object.keys(set).forEach(function (k) {
      var li = document.querySelector('[data-prov-tile="' + k + '"]');
      if (!li) return;
      li.querySelector("[data-v]").textContent = set[k][0];
      var note = li.querySelector("[data-p]");
      note.textContent = set[k][1];
      if (k === "max") note.setAttribute("lang", "en");
      if (k === "adj") li.querySelector(".pulse-tile-label").textContent = indexed ? T.n_adj : T.prov_bar;
    });
    // Trends: the latest year against the first, as paid and after inflation.
    var last = p.y[p.latest];
    var first = p.y[p.first];
    var since = " " + T.since + " " + p.first;
    var after = " " + T.after_inflation;
    function grew(k) {
      return signed((last[k] / first[k] - 1) * 100);
    }
    function real(now, then) {
      return signed((now / (then * first.f) - 1) * 100);
    }
    // After inflation, only what is above the bar raised with prices is compared;
    // Alberta's bar moves by its own rule, so its amounts are not compared.
    var adj = "n_adj" in last;
    var big1 = (p.sectors[p.latest] || [])[0] || ["", 0];
    var trendSet = {
      t_n: [count(last.n), grew("n") + since],
      t_total: [big(last.total), grew("total") + since + "; " + (adj ? real(last.total_adj, first.total_adj) + " " + T.adj_after : T.bar_moved)],
      t_median: adj
        ? [money(last.median_adj), real(last.median_adj, first.median_adj) + since + after]
        : [money(last.median), T.bar_moved],
      t_mean: adj
        ? [money(last.total_adj / last.n_adj), real(last.total_adj / last.n_adj, first.total_adj / first.n_adj) + since + after]
        : [money(last.mean), T.bar_moved],
      t_top: [big1[0], pct((big1[1] / last.n) * 100) + " " + T.of_listed],
    };
    Object.keys(trendSet).forEach(function (k) {
      var li = document.querySelector('[data-prov-ttile="' + k + '"]');
      if (!li) return;
      li.querySelector("[data-v]").textContent = trendSet[k][0];
      li.querySelector("[data-p]").textContent = trendSet[k][1];
      if (k === "t_median") li.querySelector(".pulse-tile-label").textContent = adj ? T.median_adj : T.median;
      if (k === "t_mean") li.querySelector(".pulse-tile-label").textContent = adj ? T.mean_adj : T.mean;
      if (k === "t_top") li.querySelector(".pulse-tile-label").textContent = fill(T.prov_largest, { groups: p.groups });
    });
    var head = document.querySelector("[data-prov-year-head]");
    if (head) head.textContent = fill(T.prov_year_head, { year: y });
    var span = document.querySelector("[data-prov-span]");
    if (span) span.textContent = FR ? "De " + p.first + " à " + p.latest : p.first + " to " + p.latest;
    document.querySelectorAll("[data-prov-source]").forEach(function (el) {
      el.innerHTML = p.source;
    });
  }
  // Salary bands from the listing bar up; the last bar holds everyone from D.cap up.
  function provHist() {
    var p = P();
    var y = state.pyear;
    // Null for the years whose bar Alberta does not state: every band is then shown.
    var floor = p.y[y].bar || 0;
    // Alberta's amount is base salary, so some people fall below its bar:
    // they share one first bar, then $10,000 bands from the bar up.
    var bars = [];
    var under = 0;
    var over = 0;
    (p.bands[y] || []).forEach(function (b) {
      if (b[0] + 10000 <= floor) under += b[1];
      else if (b[0] >= D.cap) over += b[1];
      else bars.push([b[0], b[1]]);
    });
    if (under) bars.unshift([-1, under]);
    bars.push([D.cap, over]);
    var title = fill(T.prov_hist, { who: p.who, year: y });
    var h = 300, top = 14, bottom = 270, left = 60, right = W - 6;
    var tk = ticks(Math.max.apply(null, bars.map(function (b) { return b[1]; })));
    var hi = tk[tk.length - 1];
    var yv = function (v) { return bottom - (v / hi) * (bottom - top); };
    var step = (right - left) / bars.length;
    var bw = Math.max(step - 2, 2);
    var every = Math.max(1, Math.round(bars.length / 6));
    // The band holding the bar starts at the bar.
    function from(b) {
      return b[0] < floor ? floor : b[0];
    }
    function name(b, last) {
      if (b[0] < 0) return T.under_bar + " " + kd(floor);
      return last ? kd(b[0]) + " " + T.and_up : kd(from(b)) + "–" + kd(b[0] + 10000);
    }
    var svg = open(h, title) + yGrid(tk, left, right, yv, count);
    bars.forEach(function (b, i) {
      var x = left + i * step + 1;
      var last = i === bars.length - 1;
      svg += '<rect class="c-bar" x="' + n(x) + '" y="' + n(yv(b[1])) + '" width="' + n(bw) + '" height="' +
        n(bottom - yv(b[1])) + '" data-tip="' + esc(name(b, last) + ": " + count(b[1])) + '"></rect>';
      if (i % every === 0 || last) {
        svg += text(x + bw / 2, bottom + 16, b[0] < 0 ? "<" + kd(floor) : last ? kd(b[0]) + "+" : kd(from(b)), "c-axis", "middle");
      }
    });
    svg += "</svg>";
    var rows = bars.map(function (b, i) { return [name(b, i === bars.length - 1), count(b[1])]; });
    provPut("hist", title, svg + table("data-pay-prov-hist-" + state.prov + "-" + y, title, [T.hist_head_band, T.prov_n], rows));
  }
  // A bar per sector or ministry, by people listed or by median pay.
  function provBars() {
    var p = P();
    var y = state.pyear;
    var pay = state.pbars === "median";
    var all = (p.sectors[y] || []).slice();
    if (pay) all.sort(function (a, b) { return b[2] - a[2]; });
    var rows = all.slice(0, 14);
    var v = function (r) { return pay ? pDollars(r[2], y) : r[1]; };
    var fmt = pay ? money : count;
    var title = fill(pay ? T.prov_sector_pay : T.prov_sector, { who: p.who, groups: p.groups, year: y }) +
      (pay ? ", " + pNote() : "");
    var rowH = 22, top = 6, labelW = 250, left = labelW + 8, right = W - 78;
    var bottom = top + rows.length * rowH;
    var tk = ticks(Math.max.apply(null, rows.map(v).concat([1])));
    var hi = tk[tk.length - 1];
    var x = function (val) { return left + (val / hi) * (right - left); };
    var svg = open(bottom + 22, title);
    tk.forEach(function (val, i) {
      svg += '<line class="c-grid' + (i === 0 ? " c-base" : "") + '" x1="' + n(x(val)) + '" y1="' + top +
        '" x2="' + n(x(val)) + '" y2="' + bottom + '"/>' + text(x(val), bottom + 15, pay ? axisMoney(val) : count(val), "c-axis", "middle");
    });
    rows.forEach(function (r, i) {
      var yy = top + i * rowH;
      var short = r[0].length > 38 ? r[0].slice(0, 37) + "…" : r[0];
      svg += text(labelW, yy + rowH / 2 + 4, short, "c-label", "end");
      svg += '<rect class="pc-' + (pay ? 2 : 1) + '" x="' + left + '" y="' + n(yy + 3) + '" width="' +
        n(Math.max(x(v(r)) - left, 1)) + '" height="' + (rowH - 6) + '" data-tip="' +
        esc(r[0] + ": " + count(r[1]) + " · " + T.median.toLowerCase() + " " + money(pDollars(r[2], y))) + '"></rect>';
      svg += text(x(v(r)) + 6, yy + rowH / 2 + 4, fmt(v(r)), "c-value");
    });
    svg += "</svg>";
    var data = all.map(function (r) { return [r[0], count(r[1]), money(pDollars(r[2], y))]; });
    var head = [T.prov_head_group, T.prov_n, T.median + " (" + pNote() + ")"];
    provPut("sector", title, svg + table("data-pay-prov-sector-" + state.prov + "-" + y, title, head, data));
  }
  // One sector's figure for year y: [name, people, median, total].
  function groupValue(y, metric) {
    var r = (P().sectors[y] || []).find(function (row) { return row[0] === state.group; });
    // No row: the sector or ministry did not exist under this name that year.
    if (!r) return null;
    return { n: r[1], median: r[2], total: r[3], mean: r[3] / r[1] }[metric];
  }
  function provTrend() {
    var p = P();
    var m = METRIC[state.metric];
    var years = p.years;
    var lines = [years.map(function (y) {
      var v = state.group ? groupValue(y, state.metric) : p.y[y][state.metric];
      return v === null ? null : m.money ? pDollars(v, y) : v;
    })];
    // Ontario's count above its indexed bar, beside everyone listed.
    var indexed = !state.group && state.metric === "n" && "n_adj" in p.y[p.latest];
    if (indexed) lines.push(years.map(function (y) { return "n_adj" in p.y[y] ? p.y[y].n_adj : null; }));
    var note = document.querySelector("[data-prov-trend-note]");
    if (note) note.textContent = state.group ? fill(T.prov_trend_note_group, { group: state.group }) : state.prov === "ab" ? T.trend_note_moving : state.metric === "n" ? T.prov_trend_note_all : T.trend_note_fixed;
    var name = state.group ? m.name + " · " + state.group : m.name;
    var title = fill(T.prov_metric, { who: p.who, metric: name.toLowerCase(), first: p.first, year: p.latest }) +
      (m.money ? ", " + pNote() : "");
    var fmtVal = state.metric === "total" ? big : m.money ? money : count;
    var h = 290, top = 12, bottom = 262, left = 64, right = W - 14;
    var all = lines[0].concat(lines[1] || []).filter(function (v) { return v !== null; });
    var tk = ticks(Math.max.apply(null, all.concat([1])));
    var hi = tk[tk.length - 1];
    var yv = function (v) { return bottom - (v / hi) * (bottom - top); };
    var xv = function (i) { return left + 10 + (i / Math.max(years.length - 1, 1)) * (right - left - 20); };
    var svg = open(h, title) + yGrid(tk, left, right, yv, m.money ? axisMoney : count);
    years.forEach(function (y, i) {
      svg += text(xv(i), bottom + 17, String(y), "c-axis", "middle");
    });
    lines.forEach(function (vals, li) {
      var d = "";
      vals.forEach(function (v, i) {
        if (v === null) return;
        d += (i && vals[i - 1] !== null ? "L" : "M") + n(xv(i)) + " " + n(yv(v));
      });
      svg += '<path class="' + (li ? "pay-line-2" : "pay-line") + '" d="' + d + '"/>';
    });
    years.forEach(function (y, i) {
      if (lines[0][i] === null) return;
      var on = y === state.pyear;
      var tip = y + ": " + fmtVal(lines[0][i]) + (lines[1] && lines[1][i] !== null ? " · " + T.adj_bar + ": " + count(lines[1][i]) : "");
      svg += '<circle class="pay-dot' + (on ? " pay-mark-on" : "") + '" cx="' + n(xv(i)) + '" cy="' + n(yv(lines[0][i])) +
        '" r="' + (on ? 5.5 : 3.5) + '" data-tip="' + esc(tip) + '" data-year="' + y + '"></circle>';
    });
    svg += "</svg>";
    var key = lines[1] ? legend([["pay-key-line pc-1", T.prov_fixed_bar], ["pay-key-line pay-key-line-2", T.adj_bar]]) : "";
    var head = [T.prov_head_year, name].concat(lines[1] ? [T.adj_bar] : []);
    var rows = years.slice().reverse().map(function (y) {
      var i = years.indexOf(y);
      return [String(y), lines[0][i] === null ? "–" : fmtVal(lines[0][i])].concat(
        lines[1] ? [lines[1][i] === null ? "–" : count(lines[1][i])] : []
      );
    });
    provPut("trend", m.money ? name + " (" + pNote() + ")" : name,
      key + svg + table("data-pay-prov-trend-" + state.prov + "-" + state.metric, title, head, rows));
  }
  function provMix() {
    var p = P();
    var years = p.years;
    // The seven largest of the latest year keep a colour; the rest are one.
    var big7 = (p.sectors[p.latest] || []).slice(0, 7).map(function (r) { return r[0]; });
    var names = big7.concat([T.rest_groups]);
    var shares = years.map(function (y) {
      var t = [0, 0, 0, 0, 0, 0, 0, 0];
      (p.sectors[y] || []).forEach(function (r) {
        var i = big7.indexOf(r[0]);
        t[i < 0 ? 7 : i] += r[1];
      });
      var whole = t.reduce(function (a, b) { return a + b; }, 0) || 1;
      return t.map(function (v) { return (v / whole) * 100; });
    });
    var title = fill(T.prov_mix, { who: p.who, groups: p.groups, first: p.first, year: p.latest });
    var h = 300, top = 8, bottom = 272, left = 40, right = W - 6;
    var step = (right - left) / years.length;
    var bw = Math.min(step - 4, 70);
    var yv = function (v) { return bottom - (v / 100) * (bottom - top); };
    var svg = open(h, title) + yGrid([0, 25, 50, 75, 100], left, right, yv, function (v) { return pct(v).replace(/[.,]0/, ""); });
    years.forEach(function (y, i) {
      var x = left + i * step + (step - bw) / 2;
      var acc = 0;
      shares[i].forEach(function (s, g) {
        var y0 = yv(acc), y1 = yv(acc + s);
        acc += s;
        if (s <= 0) return;
        svg += '<rect class="pc-' + (g + 1) + (y === state.pyear ? " pay-mark-on" : "") + '" x="' + n(x) + '" y="' + n(y1 + 0.5) +
          '" width="' + n(bw) + '" height="' + n(Math.max(y0 - y1 - 1, 0.5)) + '" data-tip="' +
          esc(y + " · " + names[g] + ": " + pct(s)) + '" data-year="' + y + '"></rect>';
      });
      svg += text(x + bw / 2, bottom + 16, String(y), "c-axis", "middle");
    });
    svg += "</svg>";
    var key = legend(names.map(function (nm, g) { return ["pc-" + (g + 1), nm]; }));
    var rows = years.slice().reverse().map(function (y) {
      return [String(y)].concat(shares[years.indexOf(y)].map(pct));
    });
    provPut("mix", null, key + svg + table("data-pay-prov-mix-" + state.prov, title, [T.prov_head_year].concat(names), rows));
  }
  function provYears() {
    var p = P();
    var slotEl = document.querySelector("[data-prov-years]");
    if (!slotEl) return;
    var indexed = "n_adj" in p.y[p.latest];
    var head = [T.prov_head_year, T.prov_n, T.total, T.median, T.mean, T.max, indexed ? T.n_adj : T.prov_bar];
    var title = fill(T.prov_metric, { who: p.who, metric: T.prov_n.toLowerCase(), first: p.first, year: p.latest });
    var note = document.querySelector("[data-prov-years-note]");
    if (note) note.textContent = (state.real ? fill(T.prov_real_note, { latest: p.latest }) : T.nominal_note);
    slotEl.innerHTML =
      '<div class="table-wrap"><table class="chart-table"><caption>' + esc(title) + "</caption><thead><tr>" +
      head.map(function (h) { return '<th scope="col">' + esc(h) + "</th>"; }).join("") + "</tr></thead><tbody>" +
      p.years.slice().reverse().map(function (y) {
        var r = p.y[y];
        var cells = [count(r.n), big(pDollars(r.total, y)), money(pDollars(r.median, y)), money(pDollars(r.mean, y)),
          money(pDollars(r.max, y)), indexed ? ("n_adj" in r ? count(r.n_adj) : "–") : r.bar ? money(pDollars(r.bar, y)) : T.bar_unknown];
        return '<tr><th scope="row">' + y + "</th>" + cells.map(function (c) {
          return '<td class="num">' + esc(c) + "</td>";
        }).join("") + "</tr>";
      }).join("") + "</tbody></table></div>";
  }
  // The trend chart's sector picker: the latest year's sectors, largest first.
  function provGroups() {
    var p = P();
    var pick = document.querySelector("[data-prov-trend-group]");
    var names = (p.sectors[p.latest] || []).map(function (r) { return r[0]; });
    if (names.indexOf(state.group) < 0) state.group = "";
    pick.innerHTML = '<option value="">' + esc(T.prov_all_groups) + "</option>" + names.map(function (nm) {
      return '<option value="' + esc(nm) + '"' + (nm === state.group ? " selected" : "") + ">" + esc(nm) + "</option>";
    }).join("");
    setText("[data-prov-group-name]", p.groups.charAt(0).toUpperCase() + p.groups.slice(1));
  }
  function provDraw() {
    provTiles();
    var year = P().y[state.pyear];
    if ("low" in year) setText("[data-prov-low]", fill(T.ab_low, { n: count(year.low), year: state.pyear }));
    provHist();
    provBars();
    provTrend();
    provMix();
    provYears();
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

  // ---------------------------------------------------------------- address
  // Only what differs from the default view goes in the address.
  function remember() {
    var q = new URLSearchParams();
    var bc = state.prov === "bc";
    var year = bc ? state.year : state.pyear;
    if (!bc) q.set("prov", state.prov);
    if (state.tab !== "ledger") q.set("tab", state.tab);
    if (year !== (bc ? D.latest : P().latest)) q.set("year", year);
    if (state.real) q.set("dollars", "real");
    if (state.metric !== "n") q.set("metric", state.metric);
    if (bc && state.cat) q.set("cat", state.cat);
    if (!bc && state.group) q.set("group", state.group);
    if (!bc && state.pbars !== "n") q.set("bars", state.pbars);
    var f = form && new FormData(form);
    if (f) {
      if (String(f.get("year")) !== String(year)) q.set("q_year", f.get("year") || "all");
      ["category", "employer", "title", "min", "max", "sort"].forEach(function (k) {
        var v = String(f.get(k) || "").trim();
        if (v && !(k === "sort" && v === "amount_desc")) q.set("q_" + k, v);
      });
    }
    var s = q.toString();
    history.replaceState(null, "", location.pathname + (s ? "?" + s : "") + location.hash);
  }

  // ---------------------------------------------------------------- tabs
  // The markup shows both panels (each under its name, without scripts);
  // this shows one, keyboard as the site's other tabs: arrows, Home, End.
  var tabs = Array.prototype.slice.call(document.querySelectorAll('.pay-tabs [role="tab"]'));
  function selectTab(key, focus) {
    state.tab = key;
    tabs.forEach(function (t) {
      var on = t.dataset.key === key;
      t.setAttribute("aria-selected", String(on));
      t.tabIndex = on ? 0 : -1;
      document.getElementById(t.getAttribute("aria-controls")).hidden = !on;
      if (on && focus) t.focus();
    });
    document.querySelector("main").dataset.payTab = key;
  }
  tabs.forEach(function (tab, i) {
    tab.addEventListener("click", function () {
      selectTab(tab.dataset.key);
      remember();
    });
    tab.addEventListener("keydown", function (e) {
      var moves = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: tabs.length - 1 };
      if (!(e.key in moves)) return;
      e.preventDefault();
      selectTab(tabs[(moves[e.key] + tabs.length) % tabs.length].dataset.key, true);
      remember();
    });
  });

  // ---------------------------------------------------------------- controls
  var picker = document.querySelector("[data-pay-year]");
  var trendCat = document.querySelector("[data-pay-trend-cat]");
  var form = document.querySelector("[data-pay-ledger-form]");
  var bcPickerOptions = picker.innerHTML;
  var bcFormYears = form.elements.year.innerHTML;
  var captionNode = document.querySelector("[data-pay-caption]");
  var realName = document.querySelector("[data-pay-real-name]");
  var bcRealName = realName.textContent;
  var bcCaption = captionNode.textContent;
  function setText(sel, value) {
    var el = document.querySelector(sel);
    if (el) el.textContent = value;
  }
  function yearOptions(years, chosen) {
    return years.slice().reverse().map(function (y) {
      return '<option value="' + y + '"' + (y === chosen ? " selected" : "") + ">" + y + "</option>";
    }).join("");
  }

  // The province: which blocks show, the year pickers' years, and what the
  // employee table and its filters are about.
  function setProvince(key) {
    state.prov = key;
    var bc = key === "bc";
    if (!bc && !D.prov[key].y[state.pyear]) state.pyear = D.prov[key].latest;
    document.querySelectorAll("[data-prov-only]").forEach(function (el) {
      el.hidden = el.getAttribute("data-prov-only").split(" ").indexOf(key) < 0;
    });
    form.querySelectorAll("[data-pay-only]").forEach(function (el) {
      el.hidden = el.getAttribute("data-pay-only").split(" ").indexOf(key) < 0;
    });
    document.querySelectorAll('input[name="pay-prov"]').forEach(function (r) {
      r.checked = r.value === key;
    });
    if (bc) {
      picker.innerHTML = bcPickerOptions;
      picker.value = String(state.year);
      form.elements.year.innerHTML = bcFormYears;
      form.elements.year.value = String(state.year);
      captionNode.textContent = bcCaption;
    } else {
      var p = D.prov[key];
      provGroups();
      picker.innerHTML = yearOptions(p.years, state.pyear);
      form.elements.year.innerHTML = '<option value="">' + esc(T.all_years) + "</option>" + yearOptions(p.years, state.pyear);
      form.elements.year.value = String(state.pyear);
      captionNode.textContent = p.who + " · " + T.col_employer + ", " + T.col_cal_year.toLowerCase();
    }
    form.elements.category.value = "";
    form.elements.employer.value = "";
    setText("[data-pay-col-group]", bc ? T.col_category : T.col_employer);
    setText("[data-pay-col-year]", bc ? T.col_year : T.col_cal_year);
    setText("[data-pay-year-name]", bc ? T.col_year : T.col_cal_year);
    setText("[data-pay-form-year-name]", bc ? T.col_year : T.col_cal_year);
    // Each province's real dollars are dollars of its own latest year.
    realName.textContent = bc ? bcRealName : fill(T.prov_real_name, { latest: D.prov[key].latest });
    document.querySelector("main").dataset.payProv = key;
  }
  function drawAll() {
    if (state.prov === "bc") draw();
    else provDraw();
  }

  trendCat.value = state.cat;
  document.querySelectorAll('input[name="pay-dollars"]').forEach(function (r) {
    r.checked = (r.value === "real") === state.real;
    r.addEventListener("change", function () {
      state.real = r.value === "real" && r.checked;
      drawAll();
      remember();
    });
  });
  // One measure for both trend charts (B.C.'s and the other province's).
  document.querySelectorAll('input[name="pay-metric"], input[name="prov-metric"]').forEach(function (r) {
    r.checked = r.value === state.metric;
    r.addEventListener("change", function () {
      if (!r.checked) return;
      state.metric = r.value;
      document.querySelectorAll('input[name="pay-metric"], input[name="prov-metric"]').forEach(function (o) {
        o.checked = o.value === state.metric;
      });
      if (state.prov === "bc") trend();
      else provTrend();
      remember();
    });
  });
  trendCat.addEventListener("change", function () {
    state.cat = trendCat.value;
    trend();
    remember();
  });
  var groupPick = document.querySelector("[data-prov-trend-group]");
  groupPick.addEventListener("change", function () {
    state.group = groupPick.value;
    provTrend();
    remember();
  });
  document.querySelectorAll('input[name="prov-bars"]').forEach(function (r) {
    r.checked = r.value === state.pbars;
    r.addEventListener("change", function () {
      if (!r.checked) return;
      state.pbars = r.value;
      provBars();
      remember();
    });
  });
  setProvince(state.prov);
  selectTab(state.tab);
  draw();
  if (state.prov !== "bc") provDraw();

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

  var body = document.querySelector("[data-pay-ledger]");
  var status = document.querySelector("[data-pay-status]");
  var ledger = body.closest("table");
  // B.C.'s recorded top 25, put back when a live search for B.C. fails.
  var recorded = body.innerHTML;
  var prev = document.querySelector("[data-pay-prev]");
  var next = document.querySelector("[data-pay-next]");
  var pageLabel = document.querySelector("[data-pay-page]");
  var LIMIT = 25;
  var WINDOW = { on: 10000 };
  var offset = 0;
  var pager = document.querySelector("[data-pay-pager]");
  pager.hidden = true;

  function query() {
    var f = new FormData(form);
    var bc = state.prov === "bc";
    var args = { jurisdiction: state.prov, include_names: false, limit: LIMIT, offset: offset, sort: f.get("sort") || "amount_desc", lang: D.lang };
    if (f.get("year")) args.fiscal_year = Number(f.get("year"));
    if (bc && f.get("category")) args.inferred_category = f.get("category");
    var employer = String(f.get("employer") || "").trim();
    if (!bc && employer) args.employer = employer.slice(0, 100);
    var title = String(f.get("title") || "").trim();
    if (title) args.position_title = title.slice(0, 100);
    var min = Number(f.get("min"));
    if (min > 0) args.min_amount = min;
    var max = Number(f.get("max"));
    if (max > 0) args.max_amount = max;
    return args;
  }
  // A search's rows without names: the server was asked for none, and any
  // that came anyway are dropped here.
  function clean(rows) {
    return (rows || []).map(function (r) {
      return { position_title: r.position_title, inferred_category: r.inferred_category, employer: r.employer, fiscal_year: r.fiscal_year, amount: r.amount };
    });
  }
  // prov: the list the row came from, which may no longer be the one selected.
  function rowHtml(r, prov) {
    var title = r.position_title
      ? '<td lang="en">' + esc(r.position_title) + "</td>"
      : "<td>" + esc(T.untitled) + "</td>";
    var bc = prov === "bc";
    var group = bc ? "<td>" + esc(label(r.inferred_category)) + "</td>" : '<td lang="en">' + esc(r.employer || "") + "</td>";
    return "<tr>" + title + group + '<td class="num">' + (bc ? fye(r.fiscal_year) : r.fiscal_year) +
      '</td><td class="num">' + money(r.amount) + "</td></tr>";
  }
  // Answers can come back out of order: only the newest search may draw.
  var searchId = 0;
  var submitted = null;
  // The province whose rows the table holds: another one's never stay under a new heading.
  var held = "bc";
  async function search(args) {
    var mine = ++searchId;
    submitted = args;
    stale = false;
    var prov = args.jurisdiction;
    ledger.setAttribute("aria-busy", "true");
    if (prov !== held) {
      body.innerHTML = '<tr><td colspan="4">' + esc(T.ledger_wait) + "</td></tr>";
      held = prov;
    }
    // On a phone the year column shows only when the rows can differ by year.
    ledger.classList.toggle("pay-all-years", !args.fiscal_year);
    status.classList.remove("is-down");
    status.textContent = T.ledger_wait;
    // Quick clicks on Next ran past the last page.
    prev.disabled = next.disabled = true;
    try {
      var res = await callTool("salary_search", args);
      if (mine !== searchId) return;
      var rows = clean(res.rows);
      body.innerHTML = rows.length ? rows.map(function (r) { return rowHtml(r, prov); }).join("") : '<tr><td colspan="4">' + esc(T.ledger_none) + "</td></tr>";
      var total = res.total_matches || 0;
      status.textContent = fill(T.ledger_live, { n: count(total) });
      // Ontario's search service pages no deeper than 10,000 rows.
      var reach = Math.min(total, WINDOW[prov] || total);
      var pages = Math.max(1, Math.ceil(reach / LIMIT));
      pageLabel.textContent = fill(T.page, { page: count(offset / LIMIT + 1), pages: count(pages) });
      prev.disabled = offset === 0;
      next.disabled = offset + LIMIT >= reach;
      pager.hidden = false;
    } catch (err) {
      if (mine !== searchId) return;
      status.classList.add("is-down");
      var why = String(err.message || err);
      // A server without the salary_ tools yet answers "Unknown tool".
      why = /unknown.tool/i.test(why) ? T.not_deployed : why.slice(0, 120);
      if (prov === "bc") {
        body.innerHTML = recorded;
        status.textContent = fill(T.ledger_down, { why: why, year: fye(D.latest) });
      } else {
        // The province's own recorded top 25 of its latest year, never B.C.'s rows.
        var p = P();
        body.innerHTML = p.rows.length
          ? p.rows.map(function (r) {
            return rowHtml({ position_title: r[0], employer: r[1], fiscal_year: r[2], amount: r[3] }, prov);
          }).join("")
          : '<tr><td colspan="4">' + esc(fill(T.ledger_down_prov, { why: why })) + "</td></tr>";
        status.textContent = fill(p.rows.length ? T.ledger_down_prov_rec : T.ledger_down_prov, { why: why, year: p.latest });
      }
      pager.hidden = true;
    } finally {
      if (mine === searchId) ledger.removeAttribute("aria-busy");
    }
  }
  // The rows are one person each, so they load only once the reader opens the list.
  var list = document.querySelector("[data-pay-list]");
  var stale = true;
  function fresh() {
    offset = 0;
    remember();
    if (list.open) search(query());
    else stale = true;
  }
  list.addEventListener("toggle", function () {
    if (list.open && stale) search(query());
  });
  form.addEventListener("submit", function (e) {
    e.preventDefault();
    fresh();
  });
  form.querySelectorAll("select").forEach(function (s) {
    s.addEventListener("change", fresh);
  });

  // The page's year picker drives the tiles, the charts and the table's year.
  function chosenYear() {
    return state.prov === "bc" ? state.year : state.pyear;
  }
  picker.addEventListener("change", function () {
    if (state.prov === "bc") state.year = Number(picker.value);
    else state.pyear = Number(picker.value);
    form.elements.year.value = String(chosenYear());
    drawAll();
    fresh();
  });

  // A province shows its own dashboard and asks for its own top salaries.
  document.querySelectorAll('input[name="pay-prov"]').forEach(function (r) {
    r.addEventListener("change", function () {
      if (!r.checked) return;
      setProvince(r.value);
      drawAll();
      fresh();
    });
  });

  form.querySelector("[data-pay-reset]").addEventListener("click", function () {
    form.reset();
    form.elements.year.value = String(chosenYear());
    fresh();
  });

  // ---------------------------------------------------------------- CSV
  // Every matching row up to CSV_MAX, 100 a call (the tool's largest page).
  var CSV_MAX = 1000;
  function csvCell(v) {
    var s = v === null || v === undefined ? "" : String(v);
    // A title a spreadsheet would run as a formula stays text.
    if (typeof v === "string" && /^[=+\-@\t\r]/.test(s)) s = "'" + s;
    return /[",\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
  }
  var csvButton = form.querySelector("[data-pay-csv]");
  csvButton.addEventListener("click", async function () {
    csvButton.disabled = true;
    status.classList.remove("is-down");
    status.textContent = T.csv_wait;
    try {
      var args = query();
      var rows = [];
      var total = 0;
      args.limit = 100;
      for (args.offset = 0; args.offset < CSV_MAX; args.offset += 100) {
        var res = await callTool("salary_search", args);
        total = res.total_matches || 0;
        rows = rows.concat(clean(res.rows));
        if (rows.length >= total || !(res.rows || []).length) break;
      }
      var bc = args.jurisdiction === "bc";
      var lines = [bc ? T.csv_head : T.csv_head_prov].concat(rows.map(function (r) {
        return [r.fiscal_year, r.position_title, bc ? r.inferred_category : r.employer, r.amount].map(csvCell).join(",");
      }));
      // A byte-order mark so Excel reads the file as UTF-8.
      var blob = new Blob(["\ufeff" + lines.join("\r\n") + "\r\n"], { type: "text/csv;charset=utf-8" });
      var a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = args.jurisdiction + "-public-sector-pay-" + (args.fiscal_year || "all-years") + ".csv";
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(function () { URL.revokeObjectURL(a.href); }, 1000);
      status.textContent = rows.length < total
        ? fill(T.csv_capped, { n: count(rows.length), total: count(total) })
        : fill(T.csv_done, { n: count(rows.length) });
    } catch (err) {
      status.classList.add("is-down");
      var why = String(err.message || err);
      why = /unknown.tool/i.test(why) ? T.not_deployed : why.slice(0, 120);
      status.textContent = fill(T.csv_down, { why: why });
    } finally {
      csvButton.disabled = false;
    }
  });

  // A link with filters reopens them and runs that search.
  var asked = false;
  form.elements.year.value = String(chosenYear());
  if (url.get("q_year")) {
    form.elements.year.value = url.get("q_year") === "all" ? "" : url.get("q_year");
    asked = true;
  }
  ["category", "employer", "title", "min", "max", "sort"].forEach(function (k) {
    var v = url.get("q_" + k);
    if (v) {
      form.elements[k].value = v;
      asked = true;
    }
  });
  // Another province, or another year, replaces the recorded B.C. rows.
  if (asked) {
    list.open = true;
    search(query());
  }
  // Another page of the search on screen, not of filters typed since.
  function turn() {
    search(Object.assign({}, submitted, { offset: offset }));
  }
  prev.addEventListener("click", function () {
    offset = Math.max(0, offset - LIMIT);
    turn();
  });
  next.addEventListener("click", function () {
    offset += LIMIT;
    turn();
  });
})();
