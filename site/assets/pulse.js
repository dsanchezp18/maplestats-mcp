/* The Pulse page: one geography at a time. The page ships Canada, every
 * province and every territory, one after the other; this script shows the
 * chosen level (Canada, provinces or territories) and, within it, the chosen
 * province or territory. It follows #canada, #provinces, #territories,
 * #pp-xx and #pt-xx links (the comparison tables' names, old links to the
 * provincial page), and any link to a section inside a level. Without it the
 * page still reads in full. */
(function () {
  var bar = document.querySelector(".geo-bar");
  if (!bar) return;
  var levels = Array.prototype.slice.call(document.querySelectorAll(".geo-level"));
  var tabs = Array.prototype.slice.call(bar.querySelectorAll("a[data-level]"));
  var picks = Array.prototype.slice.call(bar.querySelectorAll(".geo-pick"));
  var selects = {
    prov: document.getElementById("pp-select"),
    terr: document.getElementById("pt-select"),
  };
  var prefix = { prov: "pp-", terr: "pt-" };
  var byPrefix = { pp: "prov", pt: "terr" };
  var named = { canada: "ca", provinces: "prov", territories: "terr" };

  function level(name) {
    return levels.filter(function (l) {
      return l.getAttribute("data-level") === name;
    })[0];
  }

  function showGeo(name, key) {
    var blocks = Array.prototype.slice.call(level(name).querySelectorAll("[data-geo]"));
    var keys = blocks.map(function (b) {
      return b.getAttribute("data-geo");
    });
    if (keys.indexOf(key) < 0) key = selects[name].value || keys[0];
    blocks.forEach(function (b) {
      b.hidden = b.getAttribute("data-geo") !== key;
    });
    selects[name].value = key;
  }

  function showLevel(name) {
    levels.forEach(function (l) {
      l.hidden = l.getAttribute("data-level") !== name;
    });
    tabs.forEach(function (t) {
      if (t.getAttribute("data-level") === name) t.setAttribute("aria-current", "true");
      else t.removeAttribute("aria-current");
    });
    picks.forEach(function (p) {
      p.hidden = p.getAttribute("data-for") !== name;
    });
    if (selects[name]) showGeo(name, selects[name].value);
  }

  function route(scroll) {
    var hash = decodeURIComponent(window.location.hash.slice(1));
    var geo = /^(pp|pt)-([a-z]{2})$/.exec(hash);
    var target = hash ? document.getElementById(hash) : null;
    if (geo) {
      showLevel(byPrefix[geo[1]]);
      showGeo(byPrefix[geo[1]], geo[2]);
    } else if (named[hash]) {
      showLevel(named[hash]);
    } else if (target && target.closest(".geo-level")) {
      showLevel(target.closest(".geo-level").getAttribute("data-level"));
    } else if (!hash) {
      showLevel("ca");
    }
    // A section outside the levels (the coverage table) keeps the view as it is.
    if (scroll && target) target.scrollIntoView();
  }

  document.documentElement.classList.add("geo-js");
  showLevel("ca");
  route(true);

  Object.keys(selects).forEach(function (name) {
    selects[name].addEventListener("change", function () {
      showGeo(name, selects[name].value);
      if (window.history && window.history.replaceState) {
        window.history.replaceState(null, "", "#" + prefix[name] + selects[name].value);
      }
    });
  });
  window.addEventListener("hashchange", function () {
    route(true);
  });
})();
