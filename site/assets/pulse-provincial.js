/* The Pulse provincial page: one province's tiles at a time. The page ships
 * every province, listed one after the other; this script hides all but the
 * chosen one, shows the drop-down, and follows #pp-xx links (the table's
 * province names, the jump links). Without it the page still reads in full. */
(function () {
  var list = document.querySelector(".pp-list");
  var select = document.getElementById("pp-select");
  if (!list || !select) return;
  var sections = Array.prototype.slice.call(list.querySelectorAll(".pp-prov"));
  var keys = sections.map(function (s) {
    return s.getAttribute("data-province");
  });

  function show(key) {
    if (keys.indexOf(key) < 0) return false;
    sections.forEach(function (s) {
      s.hidden = s.getAttribute("data-province") !== key;
    });
    select.value = key;
    return true;
  }

  function fromHash() {
    var match = /^#pp-([a-z]{2})$/.exec(window.location.hash);
    return match ? show(match[1]) : false;
  }

  document.documentElement.classList.add("pp-js");
  select.closest("label").hidden = false;
  if (!fromHash()) show(list.getAttribute("data-default") || keys[0]);

  select.addEventListener("change", function () {
    show(select.value);
    if (window.history && window.history.replaceState) {
      window.history.replaceState(null, "", "#pp-" + select.value);
    }
  });
  window.addEventListener("hashchange", fromHash);
})();
