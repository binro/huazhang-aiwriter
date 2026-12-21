/**
 * 平台风格过滤器（M6批）— 文章管理/素材库/模板管理 三视图通用
 * - fetch 拦截：给列表请求附加 style 参数
 * - chip 条注入：各视图顶部
 */
(function () {
  if (window.__djhzStyleFilters) return;
  window.__djhzStyleFilters = true;

  let styles = [];
  let articleStyle = "";
  let libraryStyle = "";
  let templateStyle = "";

  const origFetch = window.fetch;
  window.fetch = function (input, init) {
    let url = typeof input === "string" ? input : (input && input.url) || "";
    if (articleStyle && url.includes("/api/articles")) {
      url += (url.includes("?") ? "&" : "?") + "style=" + encodeURIComponent(articleStyle);
      input = typeof input === "string" ? url : new Request(url, input);
    }
    if (libraryStyle && url.includes("/api/library/articles")) {
      url += (url.includes("?") ? "&" : "?") + "style=" + encodeURIComponent(libraryStyle);
      input = typeof input === "string" ? url : new Request(url, input);
    }
    return origFetch(input, init);
  };

  function loadStyles() {
    return fetch("/api/agents")
      .then((r) => r.json())
      .then((d) => {
        // [{key, name}]：chip 显示 name（自定义 skill id 是 custom_xxx，不可读），过滤值用 key（=Agent name）
        styles = (d.data || [])
          .filter((a) => a.enabled)
          .map((a) => ({ key: a.name, name: a.name }));
        return styles;
      })
      .catch(() => []);
  }

  function chipBar(current, onPick, withAll) {
    const bar = document.createElement("div");
    bar.style.cssText = "display:flex;gap:6px;flex-wrap:wrap;margin:0 0 10px";
    const all = document.createElement("button");
    all.className = "rad-tab" + (current === "" ? " on" : "");
    all.textContent = "全部风格";
    all.onclick = () => {
      onPick("");
    };
    bar.appendChild(all);
    styles.forEach((s) => {
      const b = document.createElement("button");
      b.className = "rad-tab" + (current === s.key ? " on" : "");
      b.textContent = s.name;
      b.onclick = () => {
        onPick(s.key === current ? "" : s.key);
      };
      bar.appendChild(b);
    });
    return bar;
  }

  function inject() {
    // 文章管理
    const am = document.querySelector("#article-manager-view");
    if (am && styles.length && !am.querySelector(".am-style-chips")) {
      const bar = chipBar(articleStyle, (v) => {
        articleStyle = v;
        if (window.articleManager && window.articleManager.loadArticles) window.articleManager.loadArticles();
        inject();
      }, true);
      bar.className += " am-style-chips";
      am.insertBefore(bar, am.firstChild);
    }
    // 素材库
    const lib = document.querySelector("#library-view");
    if (lib && styles.length && !lib.querySelector(".lib-style-chips")) {
      const bar = chipBar(libraryStyle, (v) => {
        libraryStyle = v;
        if (window.libraryManager && window.libraryManager.loadArticles) window.libraryManager.loadArticles();
        inject();
      }, true);
      bar.className += " lib-style-chips";
      lib.insertBefore(bar, lib.firstChild);
    }
    // 模板管理（DOM 过滤：按分类名包含风格词）
    const tm = document.querySelector("#template-manager-view");
    if (tm && styles.length && !tm.querySelector(".tm-style-chips")) {
      const bar = chipBar(templateStyle, (v) => {
        templateStyle = v;
        applyTemplateFilter();
        inject();
      }, true);
      bar.className += " tm-style-chips";
      tm.insertBefore(bar, tm.firstChild);
    }
  }

  function applyTemplateFilter() {
    const tm = document.querySelector("#template-manager-view");
    if (!tm || !templateStyle) return;
    // 隐藏分类树中不含风格词的分类入口
    tm.querySelectorAll("li, .category-item, [data-category]").forEach((el) => {
      const text = (el.textContent || "").trim();
      if (!text || text.length > 30) return;
      const match = styles.some((s) => text.includes(s.name) || text.includes(s.key));
      if (templateStyle) {
        el.style.display = text.includes(templateStyle) ? "" : "none";
      } else {
        el.style.display = "";
      }
    });
  }

  function boot() {
    loadStyles().then(() => {
      setInterval(inject, 1500);
      inject();
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
