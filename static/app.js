(function () {
  // theme toggle
  var root = document.documentElement;
  var toggle = document.getElementById("theme-toggle");
  if (toggle) toggle.addEventListener("click", function () {
    root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";  // Starlight Slate unless Midnight was chosen
    try { localStorage.setItem("theme", root.dataset.theme); } catch (e) {}
  });

  // event page: one player, talks act as a playlist
  var player = document.getElementById("player");
  if (player) {
    var now = document.querySelector("#now strong");
    var load = function (id, autoplay) {
      player.innerHTML = '<iframe src="https://www.youtube-nocookie.com/embed/' + id + "?rel=0" + (autoplay ? "&autoplay=1" : "") +
        '" title="Video player" allow="autoplay; encrypted-media; picture-in-picture; fullscreen" allowfullscreen></iframe>';
    };
    var select = function (link, autoplay) {
      var talk = link.closest(".talk");
      document.querySelectorAll(".talk.is-playing").forEach(function (t) { t.classList.remove("is-playing"); });
      talk.classList.add("is-playing");
      now.textContent = talk.querySelector(".talk-title").textContent;
      load(link.dataset.video, autoplay);
      history.replaceState(null, "", "#" + talk.id);
    };
    document.querySelectorAll("[data-video]").forEach(function (link) {
      if (link === player) return;
      link.addEventListener("click", function (ev) {
        if (ev.metaKey || ev.ctrlKey || ev.shiftKey) return;
        ev.preventDefault();
        select(link, true);
        if (matchMedia("(min-width: 861px)").matches) player.scrollIntoView({ block: "nearest", behavior: "smooth" });
      });
    });
    var poster = player.querySelector(".poster");
    var first = document.querySelector(".talk-link");
    if (poster) poster.addEventListener("click", function () {
      select(document.querySelector(".talk:not([hidden]) .talk-link") || first, true);
    });
    var linked = location.hash && document.querySelector(location.hash + " .talk-link");
    if (linked) select(linked, false);
    else if (first) first.closest(".talk").classList.add("is-playing");
  }

  // shelves: arrow buttons scroll a row by most of its width
  document.querySelectorAll(".shelf-btn").forEach(function (button) {
    button.addEventListener("click", function () {
      var track = button.parentElement.querySelector(".row");
      track.scrollBy({ left: (button.classList.contains("next") ? 1 : -1) * track.clientWidth * 0.85, behavior: "smooth" });
    });
  });

  // event pages: a speaker's name narrows the playlist to their presentations
  var talkFilters = document.querySelectorAll("[data-talk-filter]");
  var moreBy = document.getElementById("more-by");
  talkFilters.forEach(function (button) {
    button.addEventListener("click", function () {
      var name = button.dataset.talkFilter;
      talkFilters.forEach(function (b) { b.classList.toggle("is-on", b === button); });
      document.querySelectorAll(".talk").forEach(function (talk) {
        talk.hidden = !!name && talk.dataset.speakers.split("|").indexOf(name) < 0;
      });
      // until something is playing, the player previews the first presentation still listed
      var poster = document.querySelector("#player .poster"), next = document.querySelector(".talk:not([hidden]) .talk-link");
      if (poster && next) {
        poster.querySelector("img").src = "https://i.ytimg.com/vi/" + next.dataset.video + "/hqdefault.jpg";
        document.querySelector("#now strong").textContent = next.querySelector(".talk-title").textContent;
        document.querySelectorAll(".talk.is-playing").forEach(function (t) { t.classList.remove("is-playing"); });
        next.closest(".talk").classList.add("is-playing");
      }
      moreBy.hidden = !name;
      if (name) { moreBy.href = button.dataset.page; moreBy.textContent = "Everything by " + name + " \u2192"; }
    });
  });

  // speaker pages: switch between the full list of presentations and the events, and search the list
  var views = document.querySelectorAll("[data-view]");
  function show(name) {
    views.forEach(function (b) {
      var on = b.dataset.view === name;
      b.classList.toggle("is-on", on);
      b.setAttribute("aria-selected", on);
      document.getElementById("view-" + b.dataset.view).hidden = !on;
    });
  }
  views.forEach(function (button) {
    button.addEventListener("click", function () {
      show(button.dataset.view);
      history.replaceState(null, "", button.dataset.view === "events" ? "#events" : location.pathname);
    });
  });
  if (views.length && location.hash === "#events") show("events");
  var pFind = document.getElementById("p-find");
  if (pFind) pFind.addEventListener("input", function () {
    var words = pFind.value.toLowerCase().split(/\s+/).filter(Boolean), any = false;
    document.querySelectorAll("#view-presentations .month").forEach(function (year) {
      var shown = 0;
      year.querySelectorAll("li").forEach(function (row) {
        row.hidden = !words.every(function (w) { return row.dataset.text.indexOf(w) >= 0; });
        if (!row.hidden) shown++;
      });
      year.hidden = !shown;
      any = any || !!shown;
    });
    document.getElementById("p-none").hidden = any;
  });

  // year pages: filter cards by speaker
  var filters = document.querySelectorAll("[data-filter]");
  filters.forEach(function (button) {
    button.addEventListener("click", function () {
      var name = button.dataset.filter;
      filters.forEach(function (b) { b.classList.toggle("is-on", b === button); });
      document.querySelectorAll(".card").forEach(function (card) {
        card.hidden = !!name && card.dataset.speakers.split("|").indexOf(name) < 0;
      });
      document.querySelectorAll(".month").forEach(function (month) {
        month.hidden = !month.querySelector(".card:not([hidden])");
      });
    });
  });

  // search page
  var results = document.getElementById("results");
  if (results) {
    var input = document.getElementById("q");
    var status = document.getElementById("search-status");
    var fold = function (s) { return s.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, ""); };
    var index = null;
    var run = function () {
      var q = input.value.trim();
      history.replaceState(null, "", q ? "?q=" + encodeURIComponent(q) : location.pathname);
      results.textContent = "";
      if (!index) { status.textContent = "Loading…"; return; }
      if (q.length < 2) { status.textContent = "Type at least two letters."; return; }
      var words = fold(q).split(/\s+/);
      var hits = index.filter(function (row) { return words.every(function (w) { return row.hay.indexOf(w) >= 0; }); });
      status.textContent = hits.length ? hits.length + (hits.length === 1 ? " presentation" : " presentations") + (hits.length > 150 ? ", showing the first 150" : "") : "Nothing found for “" + q + "”.";
      hits.slice(0, 150).forEach(function (row) {
        var r = row.r, li = document.createElement("li"), a = document.createElement("a");
        a.href = results.dataset.events + r[4] + "/#talk-" + r[5];
        var img = new Image(); img.src = "https://i.ytimg.com/vi/" + r[6] + "/mqdefault.jpg"; img.alt = ""; img.loading = "lazy";
        var text = document.createElement("div"), title = document.createElement("strong"), meta = document.createElement("span");
        title.textContent = r[0];
        meta.textContent = [r[1], r[2], r[3]].filter(Boolean).join(" · ");
        text.append(title, meta); a.append(img, text); li.append(a); results.append(li);
      });
    };
    input.value = new URLSearchParams(location.search).get("q") || "";
    input.addEventListener("input", run);
    document.getElementById("search-form").addEventListener("submit", function (ev) { ev.preventDefault(); });
    fetch(results.dataset.index).then(function (r) { return r.json(); }).then(function (rows) {
      index = rows.map(function (r) { return { r: r, hay: fold(r.slice(0, 4).join(" ")) }; });
      run();
    }).catch(function () { status.textContent = "Search could not be loaded."; });
    run();
  }
})();
