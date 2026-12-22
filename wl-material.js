/* =====================================================================
   旺來新聞站 · 個股重大訊息 wl-material.js
   ---------------------------------------------------------------------
   在「今日焦點」下面獨立放一區：平常只顯示最新 5 則，其餘摺疊；
   點開可搜尋股名／代號／關鍵字、只看上市或上櫃、只看我的自選。
   資料：證交所／櫃買中心 OpenAPI 每日重大訊息（推送守護每小時抓，
   存在 data 分支 material/，累積最近 8 天）。
   v3（2026-12-22）：先只載標題清單 list.json，內文 body-日期.json 點開才抓；
   「看全部」展開才畫。list.json 還沒產生時退回舊的 latest.json。
   ===================================================================== */
(function () {
  "use strict";
  var BASE = "https://raw.githubusercontent.com/wowwow3100-ctrl/daily-report/data/material/";
  var DAY = {};   // 日期 → 內文檔的 Promise
  function stamp() { return "?t=" + Math.floor(Date.now() / 600000); }
  function getJSON(f) { return fetch(BASE + f + stamp()).then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); }); }
  function bodyOf(d, k) {
    if (!DAY[d]) { DAY[d] = getJSON("body-" + d + ".json"); DAY[d].catch(function () { delete DAY[d]; }); }
    return DAY[d].then(function (m) { return m[k]; });
  }
  var SHOW = 5;
  var HOT = /(法說|財報|營收|盈餘|增資|減資|合併|併購|收購|處分|取得|股利|配息|庫藏股|澄清|停工|火災|訴訟|董事會決議|解散|下市|私募|轉換公司債)/;
  function esc(s) { return String(s || "").replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }
  function watch() { try { return JSON.parse(localStorage.getItem("wl_watch") || "[]").map(String); } catch (e) { return []; } }
  function md(d) { return d ? (+d.slice(5, 7)) + "/" + (+d.slice(8, 10)) : ""; }

  function itemHTML(x, w) {
    var hot = HOT.exec(x.title), star = w.indexOf(x.c) >= 0;
    return '<details class="mt-it' + (star ? " mt-star" : "") + '" data-d="' + esc(x.d) + '" data-k="' + esc(x.k) + '"><summary>' +
      '<span class="mt-tm">' + md(x.d) + (x.t ? " " + x.t : "") + "</span>" +
      '<a class="mt-co" href="stocks.html?code=' + esc(x.c) + '">' + (star ? "★ " : "") + esc(x.n) + '<i>' + esc(x.c) + "</i></a>" +
      (hot ? '<span class="mt-tag">' + esc(hot[1]) + "</span>" : "") +
      '<span class="mt-tt">' + esc(x.title) + "</span></summary>" +
      '<div class="mt-bd">' + '<span class="mt-tx"' + (x.body == null ? "" : ' data-ok="1"') + ">" + (x.body == null ? "內文載入中…" : esc(x.body) || "（公告沒有附說明）") + "</span>" +
      '<div class="mt-src">' + (x.m === "L" ? "上市" : "上櫃") + (x.rule ? "．" + esc(x.rule) : "") + "．資料來源：公開資訊觀測站重大訊息</div></div></details>";
  }

  function build(data) {
    var h2b = document.getElementById("broker");
    if (!h2b || document.getElementById("material")) return;
    var anchor = h2b.closest(".sec") || h2b;
    var items = data.items || [];
    var days = {}; items.forEach(function (x) { days[x.d] = 1; });
    var sec = document.createElement(anchor.tagName === "SECTION" ? "section" : "div");
    if (anchor.classList && anchor.classList.contains("sec")) { sec.className = "sec"; sec.setAttribute("data-k", "material"); }
    sec.innerHTML =
      '<h2 id="material">個股重大訊息<span class="muted" style="font-size:.75rem;letter-spacing:0;">（上市櫃公告．最近 ' + Object.keys(days).length + " 個公告日．共 " + items.length + " 則）</span></h2>" +
      '<div class="card mtbox">' +
      '<div class="mt-bar"><input type="search" class="mt-q" placeholder="搜尋股名、代號或關鍵字（例：法說、增資）">' +
      '<div class="mt-chips"><button type="button" class="on" data-m="">全部</button><button type="button" data-m="L">上市</button><button type="button" data-m="O">上櫃</button><button type="button" data-m="W">★ 我的自選</button></div></div>' +
      '<div class="mt-list"></div></div>';
    anchor.parentNode.insertBefore(sec, anchor);
    // 跟其他區塊一樣有編號，後面的順延
    if (sec.tagName === "SECTION") {
      sec.querySelector("h2").insertAdjacentHTML("afterbegin", '<span class="sec-no" aria-hidden="true"></span>');
      document.querySelectorAll(".sec .sec-no").forEach(function (e, i) { e.textContent = (i < 9 ? "0" : "") + (i + 1); });
    }
    var q = sec.querySelector(".mt-q"), list = sec.querySelector(".mt-list"), mode = "";
    function render() {
      var w = watch(), kw = q.value.trim().toLowerCase();
      var arr = items.filter(function (x) {
        if (mode === "L" || mode === "O") { if (x.m !== mode) return false; }
        if (mode === "W" && w.indexOf(x.c) < 0) return false;
        if (kw && (x.n + x.c + x.title + (x.rule || "")).toLowerCase().indexOf(kw) < 0) return false;
        return true;
      });
      // 自選股排前面（同一天內）
      arr.sort(function (a, b) { return a.d !== b.d ? (a.d < b.d ? 1 : -1) : ((w.indexOf(b.c) >= 0) - (w.indexOf(a.c) >= 0)) || (a.t < b.t ? 1 : -1); });
      if (!arr.length) { list.innerHTML = '<div class="stkempty">' + (mode === "W" ? "你的自選股最近 7 天沒有重大訊息（自選在「個股報告」點 ☆ 加入）" : "沒有符合的重大訊息") + "</div>"; return; }
      var head = arr.slice(0, SHOW), rest = arr.slice(SHOW);
      list.innerHTML = head.map(function (x) { return itemHTML(x, w); }).join("") +
        (rest.length ? '<details class="more mt-more"' + (kw || mode ? " open" : "") + '><summary>▾ 看全部 ' + arr.length + " 則（再看 " + rest.length + " 則）</summary>" +
          '<div class="mt-rest"></div></details>' : "");
      var more = list.querySelector(".mt-more");
      if (more) {
        var fill = function () {
          var box = more.querySelector(".mt-rest");
          if (more.open && !box.firstChild) box.innerHTML = rest.slice(0, 400).map(function (x) { return itemHTML(x, w); }).join("");
        };
        more.addEventListener("toggle", fill); fill();
      }
    }
    // 點開哪一則才抓那一天的內文（toggle 不會冒泡，用 capture 收）
    list.addEventListener("toggle", function (e) {
      var it = e.target; if (!it.open || !it.classList.contains("mt-it")) return;
      var tx = it.querySelector(".mt-tx"); if (!tx || tx.getAttribute("data-ok")) return;
      bodyOf(it.getAttribute("data-d"), it.getAttribute("data-k")).then(function (b) {
        tx.textContent = b || "（公告沒有附說明）"; tx.setAttribute("data-ok", "1");
      }).catch(function () { tx.textContent = "內文暫時讀不到，請收起來再點一次，或到公開資訊觀測站查看。"; });
    }, true);
    q.addEventListener("input", render);
    sec.querySelectorAll(".mt-chips button").forEach(function (b) {
      b.addEventListener("click", function () {
        mode = b.getAttribute("data-m");
        sec.querySelectorAll(".mt-chips button").forEach(function (x) { x.classList.toggle("on", x === b); });
        render();
      });
    });
    render();
  }

  function run() {
    getJSON("list.json").catch(function () { return getJSON("latest.json"); }).then(function (d) {
      if (d && d.items && d.items.length) setTimeout(function () { build(d); }, 300);
    }).catch(function () {});
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", run); else run();
})();
