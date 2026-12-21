/**
 * 自动发布（本地文件夹/文章管理勾选 → 按节奏多平台分发）
 * 节奏：一次（定时点）/ 周期（重复规则 + 发布时间窗内随机）
 */
class AutoPublish {
  constructor() {
    this.src = "folder";
    this.cover = "ai";
    this.sched = "cycle";
    this.cyc = "daily";
    this.cycDays = new Set([0, 1, 2, 3, 4, 5, 6]);  // 自定义星期（0=周一…6=周日）
    this.pick = "random";
    this.platforms = [];   // {name, logged}
    this._arts = [];       // 文章管理列表（弹窗选择用）
    this._selPaths = new Set();
    document.addEventListener("click", (e) => this.onClick(e));
    document.addEventListener("change", (e) => this.onChange(e));
    document.addEventListener("input", (e) => this.onInput(e));
    this.boot();
  }

  async boot() {
    await this.loadPlatforms();
    await this.loadTasks();
    await this.loadReport();
    this.renderSchedExtra();
  }

  async loadPlatforms() {
    const box = document.getElementById("ap-platforms");
    try {
      const res = await fetch("/api/publish/status");
      const d = await res.json();
      this.platforms = Object.keys(d.platforms || {}).map((pf) => ({ name: pf, logged: !!d.platforms[pf].logged_in }));
      box.innerHTML = this.platforms
        .map((p) => {
          const logged = p.logged;
          const cls = logged ? "ap-opt on" : "ap-opt";
          const mark = logged ? '<span class="pf-ok">✓</span> ' : '<span style="opacity:.7">✗</span> ';
          const suffix = logged ? " · 已登录" : " · 未登录（去账户管理）";
          return `<button type="button" class="${cls}" data-ap-pf="${p.name}" ${logged ? "" : "disabled"}>${mark}${p.name}${suffix}</button>`;
        })
        .join("");
    } catch (e) {
      box.innerHTML = '<span style="color:#d5304f;font-size:12.5px">平台状态加载失败</span>';
    }
  }

  async loadTasks() {
    try {
      const res = await fetch("/api/autopub/tasks");
      const d = await res.json();
      this.renderTasks(d.data || []);
    } catch (e) {
      document.getElementById("ap-tasks").innerHTML = '<div class="ap-task">任务列表加载失败</div>';
    }
  }

  _schedText(t) {
    const sp = (() => { try { return JSON.parse(t.schedule_param || "{}") || {}; } catch (e) { return {}; } })();
    const win = sp.win || ["09:00", "21:00"];
    if (t.schedule_type === "once") return "一次 · " + (sp.at || "-");
    if (t.schedule_type === "cycle") {
      const names = { daily: "每天", workday: "周一至周五", weekend: "周六和周日", custom: "自定义(" + (sp.days || []).map((d) => "周" + "一二三四五六日"[d]).join("") + ")" };
      return "周期 · " + (names[sp.repeat] || sp.repeat || "每天") + " " + win[0] + "–" + win[1] + " 随机";
    }
    const OLD = { once: "一次", daily: "每天 1 篇", weekdays: "每周一、三、五", interval: "自定义间隔" };
    return OLD[t.schedule_type] || t.schedule_type;
  }

  renderTasks(tasks) {
    const box = document.getElementById("ap-tasks");
    if (!box) return;
    const ST = { running: ["运行中", ""], paused: ["已暂停", "paused"], done: ["已完成", "done"] };
    box.innerHTML =
      tasks
        .map((t) => {
          const [stTxt, stCls] = ST[t.status] || [t.status, ""];
          const plats = (t.platforms_json ? JSON.parse(t.platforms_json) : []).join(" · ");
          const prog = t.total_count ? Math.round(((t.published_count || 0) / t.total_count) * 100) : 0;
          const ops =
            t.status === "running"
              ? `<a data-ap-pause="${t.id}">暂停</a>`
              : t.status === "paused"
                ? `<a data-ap-resume="${t.id}">恢复</a>`
                : "";
          return `<div class="ap-task">
            <div class="t1">
              <span class="ap-status ${stCls}">${stTxt}</span>
              <b>${t.name}</b>
              <span class="src">源：${t.source_type === "folder" ? t.source_dir : "文章管理勾选"}（${t.pending_count} 个待发）</span>
              <div class="ops">
                ${ops}
                ${t.status === "running" ? `<a data-ap-runnow="${t.id}">立即执行一次</a>` : ""}
                <a class="del" data-ap-del="${t.id}">删除</a>
              </div>
            </div>
            <div class="t2">平台：${plats}　|　配图：${t.cover_mode === "ai" ? "AI 配图" : "内嵌图/素材库"}　|　节奏：${this._schedText(t)}　|　取文：${t.pick_order === "random" ? "随机" : "按文件名顺序"}　|　下次：${t.next_run || "-"}</div>
            <div class="ap-prog"><i style="width:${prog}%"></i></div>
            <div class="t2">进度：已发 ${t.published_count || 0} / 共 ${t.total_count || 0}</div>
          </div>`;
        })
        .join("") || '<div class="ap-task" style="color:#8a94a6">暂无任务——用上方表单创建第一个自动发布任务</div>';
  }

  async loadReport() {
    try {
      const res = await fetch("/api/autopub/report?days=7");
      const d = await res.json();
      document.getElementById("ap-rep-sum").innerHTML =
        `近 7 天汇总：<b style="color:#27ae60">成功 ${d.success}</b>　<b style="color:#d5304f">失败 ${d.failed}</b>　待执行 ${d.pending}`;
      document.getElementById("ap-rep-list").innerHTML =
        (d.rows || [])
          .map(
            (r) => `<div class="row">
            <span class="ts">${(r.ts || "").slice(5, 16)}</span>
            <span class="st ${r.status === "success" ? "s" : "f"}">${r.status === "success" ? "成功" : "失败"}</span>
            <span class="fl">${(r.file || "").split(/[\\\\/]/).pop()}</span>
            <span class="pf">→ ${r.platform}</span>
            <span class="dt">${r.archived_path ? "已归档: " + (r.archived_path || "").split(/[\\\\/]/).pop() : r.detail || ""}</span>
          </div>`
          )
          .join("") || '<div class="row" style="color:#8a94a6">近 7 天暂无执行记录</div>';
    } catch (e) {
      document.getElementById("ap-rep-sum").textContent = "简报加载失败";
    }
  }

  renderSchedExtra() {
    const ex = document.getElementById("ap-sched-extra");
    if (!ex) return;
    if (this.sched === "once") {
      ex.innerHTML = '发布时间：<input type="datetime-local" id="ap-once-at" style="padding:7px 10px;border:1px solid #d8dee6;border-radius:8px">';
      return;
    }
    const DAY = ["一", "二", "三", "四", "五", "六", "日"];
    const cycOpts = [
      ["daily", "每天"],
      ["workday", "周一至周五"],
      ["weekend", "周六和周日"],
      ["custom", "自定义"],
    ]
      .map(([v, t]) => `<button type="button" class="ap-opt ${this.cyc === v ? "on" : ""}" data-cyc="${v}">${t}</button>`)
      .join("");
    const dayChips = DAY.map(
      (n, i) =>
        `<button type="button" class="ap-opt ${this.cycDays.has(i) ? "on" : ""}" data-cyd="${i}" style="padding:6px 12px">周${n}</button>`
    ).join("");
    ex.innerHTML = `
      <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">重复：${cycOpts}</div>
      <div id="ap-cyc-custom" style="display:${this.cyc === "custom" ? "flex" : "none"};gap:8px;align-items:center;flex-wrap:wrap;margin-top:8px">星期：${dayChips}</div>
      <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:8px">发布时间：
        <input type="time" id="ap-cyc-start" value="09:00" style="padding:7px 10px;border:1px solid #d8dee6;border-radius:8px">
        至
        <input type="time" id="ap-cyc-end" value="21:00" style="padding:7px 10px;border:1px solid #d8dee6;border-radius:8px">
        之间随机
      </div>`;
  }

  async scan() {
    const dir = (document.getElementById("ap-dir").value || "").trim();
    const box = document.getElementById("ap-scan-result");
    if (!dir) {
      if (window.app) window.app.showNotification("请先选择或填写文件夹路径", "error");
      return;
    }
    box.innerHTML = "扫描中…";
    try {
      const res = await fetch("/api/autopub/scan", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ dir }),
      });
      const d = await res.json();
      if (d.status !== "success") throw new Error(d.detail || "扫描失败");
      const fmt = Object.entries(d.fmts || {})
        .map(([k, v]) => `${k} ${v}`)
        .join(" · ");
      const pv = (d.preview || [])
        .map((p) => `「${p.title}」(${p.fmt})`)
        .join("；");
      const fl = (d.failed || []).map((f) => `<span style="color:#d5304f">${f.title || f.path.split(/[\\\\/]/).pop()} 解析失败</span>`).join("、");
      box.innerHTML =
        `命中 <b>${d.ok}</b> 个文件（${fmt}）` +
        (d.failed ? `　<span style="color:#d5304f">解析失败 ${d.failed.length}+（不静默跳过，进简报标红）</span>` : "") +
        `<br>标题自动提取：md 取一级标题、docx/txt 取首行或文件名 → <b>预览前 ${d.preview.length} 条</b>：${pv}` +
        (d.failed ? `<br>${fl}` : "");
    } catch (e) {
      box.innerHTML = '<span style="color:#d5304f">' + e.message + "</span>";
    }
  }

  async browse() {
    try {
      const res = await fetch("/api/autopub/select-dir", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
      const d = await res.json();
      if (d.status !== "success") throw new Error(d.detail || "打开选择框失败");
      if (d.path) {
        document.getElementById("ap-dir").value = d.path;
        if (window.app) window.app.showNotification("已选择：" + d.path, "success");
        this.scan();
      }
    } catch (e) {
      if (window.app) window.app.showNotification("选择文件夹失败：" + e.message, "error");
    }
  }

  async openArts() {
    const modal = document.getElementById("ap-arts-modal");
    const list = document.getElementById("ap-arts-list");
    modal.style.display = "flex";
    if (!this._arts.length) {
      list.innerHTML = '<div style="padding:20px;color:#8a94a6">加载中…</div>';
      try {
        const res = await fetch("/api/library/articles?tab=all");
        const d = await res.json();
        this._arts = d.data || [];
      } catch (e) {
        this._arts = [];
      }
    }
    this.renderArts();
  }

  renderArts() {
    const list = document.getElementById("ap-arts-list");
    const kw = ((document.getElementById("ap-arts-search") || {}).value || "").trim().toLowerCase();
    const arts = (this._arts || []).filter((a) => !kw || String(a.title || "").toLowerCase().includes(kw));
    list.innerHTML =
      arts
        .map((a) => {
          const on = this._selPaths.has(a.path);
          return `<label style="display:flex;gap:10px;align-items:center;padding:9px 6px;border-bottom:1px dashed #f1f3f6;cursor:pointer">
            <input type="checkbox" data-arts-path="${encodeURIComponent(a.path)}" ${on ? "checked" : ""}>
            <span style="flex:1;font-size:13px;color:#334155">${(a.title || "").slice(0, 40)}</span>
            <span style="font-size:11.5px;color:#8a94a6">${(a.category || "") || "未分类"} · ${(a.create_time || "").slice(5, 10)}</span>
          </label>`;
        })
        .join("") || '<div style="padding:20px;color:#8a94a6">无匹配文章</div>';
    this._updateArtsCount();
  }

  _updateArtsCount() {
    const c1 = document.getElementById("ap-arts-count");
    const c2 = document.getElementById("ap-sel-count");
    if (c1) c1.textContent = this._selPaths.size;
    if (c2) c2.textContent = this._selPaths.size;
  }

  closeArts() {
    document.getElementById("ap-arts-modal").style.display = "none";
    const hint = document.getElementById("ap-sel-hint");
    if (hint) hint.textContent = this._selPaths.size ? `已勾选 ${this._selPaths.size} 篇文章，创建任务后按清单依次取文发布。` : "点「选择文章」从文章管理已有文章中勾选；任务执行时按勾选清单取文。";
  }

  async create() {
    const name = (document.getElementById("ap-name").value || "").trim();
    const platforms = Array.from(document.querySelectorAll("#ap-platforms .ap-opt.on")).map((b) => b.dataset.apPf);
    const sched = {};
    if (this.sched === "once") {
      sched.at = document.getElementById("ap-once-at") ? document.getElementById("ap-once-at").value : "";
      if (!sched.at) {
        if (window.app) window.app.showNotification("一次任务请指定发布时间", "error");
        return;
      }
    } else if (this.sched === "cycle") {
      const s = document.getElementById("ap-cyc-start") ? document.getElementById("ap-cyc-start").value : "09:00";
      const e2 = document.getElementById("ap-cyc-end") ? document.getElementById("ap-cyc-end").value : "21:00";
      if (!s || !e2 || s >= e2) {
        if (window.app) window.app.showNotification("发布时间窗无效：开始需早于结束", "error");
        return;
      }
      sched.repeat = this.cyc;
      if (this.cyc === "custom") {
        if (!this.cycDays.size) {
          if (window.app) window.app.showNotification("自定义重复请至少勾选一个星期", "error");
          return;
        }
        sched.days = Array.from(this.cycDays).sort();
      }
      sched.win = [s, e2];
    }
    let paths = [];
    if (this.src === "selection") {
      paths = Array.from(this._selPaths);
      if (!paths.length && window.articleManager) paths = Array.from(window.articleManager.selectedArticles || []);
    }
    const dir = (document.getElementById("ap-dir") || {}).value || "";
    if (this.src === "folder" && !dir.trim()) {
      if (window.app) window.app.showNotification("请选择或填写本地文件夹路径", "error");
      return;
    }
    if (this.src === "selection" && !paths.length) {
      if (window.app) window.app.showNotification("请先勾选要发布的文章", "error");
      return;
    }
    if (!name) {
      if (window.app) window.app.showNotification("请填写任务名称", "error");
      return;
    }
    if (!platforms.length) {
      if (window.app) window.app.showNotification("请至少选择一个已登录的发布平台", "error");
      return;
    }
    const btn = document.getElementById("ap-create");
    btn.disabled = true;
    btn.textContent = "创建中…";
    try {
      const res = await fetch("/api/autopub/tasks", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name,
          source_type: this.src,
          source_dir: dir,
          paths,
          platforms,
          cover_mode: this.cover,
          schedule_type: this.sched,
          schedule_param: sched,
          pick_order: this.pick,
          time_window: [9, 21],
        }),
      });
      const d = await res.json();
      if (d.status !== "success") throw new Error(d.detail || "创建失败");
      if (window.app) window.app.showNotification(`任务「${d.name}」已创建`, "success");
      document.getElementById("ap-name").value = "";
      this.loadTasks();
      this.loadReport();
    } catch (e) {
      if (window.app) window.app.showNotification("创建失败：" + e.message, "error");
    } finally {
      btn.disabled = false;
      btn.textContent = "创建任务";
    }
  }

  onClick(e) {
    const t = e.target.closest("button, a");
    if (!t) return;
    if (t.dataset.src) {
      this.src = t.dataset.src;
      document.querySelectorAll("[data-src]").forEach((b) => b.classList.toggle("on", b === t));
      document.getElementById("ap-src-folder").style.display = this.src === "folder" ? "block" : "none";
      document.getElementById("ap-src-selection").style.display = this.src === "selection" ? "block" : "none";
      this._updateArtsCount();
      return;
    }
    if (t.dataset.cov) {
      this.cover = t.dataset.cov;
      document.querySelectorAll("[data-cov]").forEach((b) => b.classList.toggle("on", b === t));
      return;
    }
    if (t.dataset.st) {
      this.sched = t.dataset.st;
      document.querySelectorAll("[data-st]").forEach((b) => b.classList.toggle("on", b === t));
      this.renderSchedExtra();
      return;
    }
    if (t.dataset.cyc) {
      this.cyc = t.dataset.cyc;
      document.querySelectorAll("[data-cyc]").forEach((b) => b.classList.toggle("on", b === t));
      const cc = document.getElementById("ap-cyc-custom");
      if (cc) cc.style.display = this.cyc === "custom" ? "flex" : "none";
      return;
    }
    if (t.dataset.cyd) {
      const d = +t.dataset.cyd;
      if (this.cycDays.has(d)) this.cycDays.delete(d); else this.cycDays.add(d);
      t.classList.toggle("on", this.cycDays.has(d));
      return;
    }
    if (t.dataset.po) {
      this.pick = t.dataset.po;
      document.querySelectorAll("[data-po]").forEach((b) => b.classList.toggle("on", b === t));
      return;
    }
    if (t.id === "ap-scan-btn") return this.scan();
    if (t.id === "ap-create") return this.create();
    if (t.id === "ap-browse-btn") return this.browse();
    if (t.id === "ap-arts-btn") return this.openArts();
    if (t.id === "ap-arts-close") return this.closeArts();
    if (t.id === "ap-arts-confirm") return this.closeArts();
    if (t.dataset.apPause) {
      fetch("/api/autopub/status", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id: +t.dataset.apPause, status: "paused" }) }).then(() => { this.loadTasks(); this.loadReport(); });
      return;
    }
    if (t.dataset.apResume) {
      fetch("/api/autopub/status", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id: +t.dataset.apResume, status: "running" }) }).then(() => { this.loadTasks(); this.loadReport(); });
      return;
    }
    if (t.dataset.apRunnow) {
      fetch("/api/autopub/run-now", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id: +t.dataset.apRunnow }) }).then(() => {
        if (window.app) window.app.showNotification("已加入立即执行（调度器 30 秒内拾取）", "success");
        this.loadReport();
      });
      return;
    }
    if (t.dataset.apDel) {
      if (!confirm("确认删除该任务及执行记录？")) return;
      fetch(`/api/autopub/tasks/${t.dataset.apDel}`, { method: "DELETE" }).then(() => { this.loadTasks(); this.loadReport(); });
      return;
    }
    // 平台多选（已登录才可选）
    if (t.dataset.apPf && !t.disabled) {
      t.classList.toggle("on");
      return;
    }
  }

  onChange(e) {
    const cb = e.target.closest("input[data-arts-path]");
    if (cb) {
      const p = decodeURIComponent(cb.dataset.artsPath);
      if (cb.checked) this._selPaths.add(p); else this._selPaths.delete(p);
      this._updateArtsCount();
      return;
    }
  }

  onInput(e) {
    if (e.target && e.target.id === "ap-arts-search") {
      this.renderArts();
      return;
    }
  }
}

document.addEventListener("DOMContentLoaded", () => {
  const v = document.getElementById("auto-publish-view");
  if (!v) return;
  if (!window._autoPublish) {
    window._autoPublish = new AutoPublish();
  }
});
window.AutoPublish = AutoPublish;
