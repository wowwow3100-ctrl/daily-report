/* 旺來台股情報站：生命線日榜（v2，2026-12-29）
   首頁「生命線失守比例」那格點下去，展開今天站回／跌破生命線的名單。
   資料：data 分支 market/cross.json，由這台電腦的旺來資料庫每天盤後算好
   （wanglai-db/daily_breadth.py v1.1），母體跟失守比例同一個：近 20 日均量 1,000 張以上、還原收盤價。
   純資料呈現，不做任何買賣判斷。 */
(function () {
  "use strict";
  var URL = "https://raw.githubusercontent.com/wowwow3100-ctrl/daily-report/data/market/cross.json";
  var SHOW = 10;
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  function num(n, d) { return Number(n).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d }); }

  function css() {
    if (document.getElementById("wl-cx-css")) return;
    var st = document.createElement("style");
    st.id = "wl-cx-css";
    st.textContent = [
      ".p-grid.has-cx .pt-br{cursor:pointer;}",
      ".p-grid.has-cx .pt-br .br-meta::after{content:'看今天站回／跌破名單 ›';color:var(--gold);font-weight:800;white-space:nowrap;}",
      ".cx{margin:-12px 0 26px;scroll-margin-top:84px;}",
      ".cx details{border:1px solid var(--line);border-radius:14px;background:var(--card);overflow:hidden;}",
      ".cx summary{list-style:none;cursor:pointer;display:flex;flex-wrap:wrap;align-items:center;gap:6px 12px;padding:12px 14px;}",
      ".cx summary::-webkit-details-marker{display:none;}",
      ".cx-t{font-weight:900;letter-spacing:1px;color:var(--gold);}",
      ".cx-d{font-size:.72rem;color:var(--muted);order:9;flex-basis:100%;}",
      "@media (min-width:760px){html:not(.mob) .cx-d{order:0;flex-basis:auto;}}",
      ".cx-n{font-size:.86rem;font-weight:700;white-space:nowrap;}",
      ".cx-n b{font-family:var(--num,inherit);font-size:1.08rem;margin:0 2px;}",
      ".cx-n.up{color:var(--up);} .cx-n.down{color:var(--down);}",
      ".cx-more{margin-left:auto;font-size:.76rem;font-weight:800;color:var(--gold);border:1px solid var(--gold-dim);border-radius:99px;padding:2px 12px;white-space:nowrap;}",
      ".cx details[open] .cx-more::before{content:'收起';} .cx details:not([open]) .cx-more::before{content:'看名單';}",
      ".cx-body{padding:2px 14px 14px;border-top:1px solid var(--line);}",
      ".cx-hist{margin:12px 0 4px;}",
      ".cx-hist .cap{display:flex;justify-content:space-between;font-size:.66rem;color:var(--muted);letter-spacing:.5px;}",
      ".cx-bars{display:flex;align-items:stretch;gap:3px;height:74px;margin:4px 0 2px;}",
      ".cx-bars i{flex:1;display:flex;flex-direction:column;min-width:0;}",
      ".cx-bars i u,.cx-bars i s{flex:1;display:flex;text-decoration:none;}",
      ".cx-bars i u{align-items:flex-end;border-bottom:1px solid var(--line);} .cx-bars i s{align-items:flex-start;}",
      ".cx-bars i u::after,.cx-bars i s::after{content:'';display:block;width:100%;height:var(--h);min-height:1px;border-radius:2px;}",
      ".cx-bars i u::after{background:var(--up);} .cx-bars i s::after{background:var(--down);}",
      ".cx-bars i.now u::after,.cx-bars i.now s::after{box-shadow:0 0 0 1.5px var(--gold);}",
      ".cx-cols{display:grid;grid-template-columns:1fr;gap:14px;margin-top:12px;}",
      "@media (min-width:760px){html:not(.mob) .cx-cols{grid-template-columns:1fr 1fr;gap:18px;}}",
      ".cx-col h3{display:flex;align-items:baseline;gap:8px;font-size:.9rem;font-weight:900;margin:0 0 6px;}",
      ".cx-col h3 small{font-size:.68rem;font-weight:400;color:var(--muted);}",
      ".cx-col.up h3{color:var(--up);} .cx-col.down h3{color:var(--down);}",
      ".cx-col ol{list-style:none;margin:0;padding:0;}",
      ".cx-col li{display:grid;grid-template-columns:3.4em minmax(0,1fr) auto auto;align-items:baseline;gap:8px;padding:6px 0;border-bottom:1px dashed var(--line);font-size:.84rem;}",
      ".cx-col li.more{display:none;} .cx-col.all li.more{display:grid;}",
      ".cx-col .c{font-family:var(--num,inherit);color:var(--muted);}",
      ".cx-col .dy{color:var(--muted);}",
      ".cx-yr{display:block;margin-top:10px;padding:10px 14px;border:1px dashed var(--gold-dim);border-radius:12px;color:var(--gold);text-decoration:none;font-weight:800;font-size:.84rem;}",
      ".cx-yr span{color:var(--muted);font-weight:400;font-size:.74rem;margin-left:8px;}",
      ".cx-col .nm{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-weight:700;color:var(--text);}",
      ".cx-col .nm em{font-style:normal;font-weight:400;font-size:.68rem;color:var(--muted);margin-left:6px;}",
      ".cx-col .ds{font-family:var(--num,inherit);font-weight:700;white-space:nowrap;}",
      ".cx-col.up .ds{color:var(--up);} .cx-col.down .ds{color:var(--down);}",
      ".cx-col .dy{font-size:.7rem;color:var(--muted);white-space:nowrap;min-width:5.6em;text-align:right;}",
      ".cx-col .none{color:var(--muted);font-size:.82rem;padding:8px 0;}",
      ".cx-all{margin-top:8px;cursor:pointer;background:none;border:1px solid var(--gold-dim);color:var(--gold);border-radius:99px;padding:3px 14px;font-size:.76rem;font-weight:800;font-family:inherit;}",
      ".cx-rule{margin-top:14px;font-size:.68rem;line-height:1.7;color:var(--muted);}"
    ].join("\n");
    document.head.appendChild(st);
  }

  function col(kind, title, hint, list, dayWord) {
    var h = '<div class="cx-col ' + kind + '"><h3>' + title + " " + list.length + " 檔<small>" + hint + "</small></h3>";
    if (!list.length) return h + '<div class="none">今天沒有</div></div>';
    h += "<ol>";
    for (var i = 0; i < list.length; i++) {
      var x = list[i];
      h += '<li' + (i >= SHOW ? ' class="more"' : "") + '><span class="c">' + esc(x.code) + '</span><span class="nm">' + esc(x.name) +
        "<em>" + esc(x.ind) + '</em></span><span class="ds">' + (x.dist > 0 ? "+" : "") + num(x.dist, 1) + '%</span><span class="dy">' +
        dayWord + " " + num(x.days, 0) + " 天</span></li>";
    }
    h += "</ol>";
    if (list.length > SHOW) h += '<button class="cx-all" type="button">再看 ' + (list.length - SHOW) + " 檔</button>";
    return h + "</div>";
  }

  function bars(hist) {
    var mx = 1, i;
    for (i = 0; i < hist.length; i++) mx = Math.max(mx, hist[i].up, hist[i].down);
    var h = "";
    for (i = 0; i < hist.length; i++) {
      var d = hist[i];
      h += '<i' + (i === hist.length - 1 ? ' class="now"' : "") + ' title="' + esc(d.date.slice(5).replace("-", "/")) + " 站回 " + d.up + "、跌破 " + d.down +
        '"><u style="--h:' + Math.round(d.up / mx * 100) + '%"></u><s style="--h:' + Math.round(d.down / mx * 100) + '%"></s></i>';
    }
    return h;
  }

  function render(d, anchor) {
    css();
    var sec = document.getElementById("cross");
    if (!sec) {
      sec = document.createElement("section");
      sec.id = "cross";
      sec.className = "cx";
      anchor.insertAdjacentElement("afterend", sec);
    }
    var hist = d.hist || [];
    var f = hist.length ? hist[0].date.slice(5).replace("-", "/") : "", l = hist.length ? hist[hist.length - 1].date.slice(5).replace("-", "/") : "";
    sec.innerHTML =
      "<details><summary>" +
        '<span class="cx-t">生命線日榜</span><span class="cx-d">' + esc(d.label || "") + " 收盤・成交量千張以上</span>" +
        '<span class="cx-n up">站回<b>' + num(d.n_up, 0) + '</b>檔</span><span class="cx-n down">跌破<b>' + num(d.n_down, 0) + "</b>檔</span>" +
        '<span class="cx-more"></span>' +
      '</summary><div class="cx-body">' +
        (hist.length > 1 ? '<div class="cx-hist"><div class="cap"><span>近 ' + hist.length + ' 個交易日　上：站回檔數　下：跌破檔數</span></div><div class="cx-bars">' + bars(hist) +
          '</div><div class="cap"><span>' + f + "</span><span>" + l + "</span></div></div>" : "") +
        '<div class="cx-cols">' +
          col("up", "站回生命線", "昨天收在線下、今天收在線上", d.up || [], "線下待了") +
          col("down", "跌到生命線下", "昨天收在線上、今天收在線下", d.down || [], "線上待了") +
        "</div>" +
        '<p class="cx-rule">' + esc(d.rule || "") + "。％是收盤價離生命線的距離。名單由旺來資料庫每天盤後自動算出，照「在另一邊待得久」排序；只是把當天的狀態列出來，非投資建議，也不代表之後的走勢。</p>" +
      '</div></details><a class="cx-yr" href="review2026.html">2026 台股生命線回顧 ›<span>全年每天有多少股票收在線下、每月統計</span></a>';
    var btns = sec.querySelectorAll(".cx-all");
    for (var i = 0; i < btns.length; i++) btns[i].addEventListener("click", function () { this.parentNode.classList.add("all"); this.style.display = "none"; });
    var grid = document.querySelector(".pulse .p-grid");
    if (grid && !grid.classList.contains("has-cx")) {
      grid.classList.add("has-cx");
      grid.addEventListener("click", function (e) {
        var t = e.target;
        if (!t.closest || !t.closest(".pt-br") || t.closest("a")) return;
        var dt = sec.querySelector("details");
        dt.open = true;
        sec.scrollIntoView({ behavior: "smooth", block: "start" });
      });
    }
    if (location.hash === "#cross") { sec.querySelector("details").open = true; sec.scrollIntoView(); }
  }

  function start(d) {
    var tries = 0;
    (function wait() {
      var anchor = document.querySelector(".pulse") || (tries > 12 ? document.querySelector(".mkt") : null);
      if (anchor) { render(d, anchor); return; }
      if (tries++ < 40) setTimeout(wait, 300);
    })();
  }

  function run() {
    fetch(URL + "?t=" + Math.floor(Date.now() / 120000)).then(function (r) { return r.ok ? r.json() : null; }).then(function (d) {
      if (!d || !d.date || !d.hist) return;
      start(d);
    }).catch(function () {});
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", run); else run();
})();
