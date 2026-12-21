/**
 * Agent 配置（风格 skill 包）—— 测试版页面
 */
class AgentConfig {
  constructor() {
    this._agents = [];
    this._detail = null;
    this._tab = "";
    document.addEventListener("click", (e) => this.onClick(e));
    document.addEventListener("change", (e) => this.onChange(e));
  }

  async boot() {
    await this.reload();
  }

  async reload() {
    try {
      const res = await fetch("/api/agents");
      const d = await res.json();
      this._agents = d.data || [];
    } catch (e) {
      this._agents = [];
    }
    this.render();
    this.renderGenSelect();
  }

  render() {
    const grid = document.getElementById("ag-grid");
    if (!grid) return;
    grid.innerHTML = this._agents
      .map((a) => {
        const phaseTag = a.phase === 2 ? '<span class="ag-pill p2">二期</span>' : "";
        return `<div class="ag-card">
          <div class="top">
            <div class="avatar">🤖</div>
            <div><div class="name">${a.name}</div><div class="cap">${a.id} · v${a.version}</div></div>
            <span class="ag-pill ${a.enabled ? "ok" : "no"}">${a.enabled ? "启用" : "停用"}</span>${phaseTag}
          </div>
          <div class="meta">${(a.description || "").slice(0, 90)}</div>
          <div class="meta">主发渠道：${(a.channels || []).join("、") || "-"}　|　篇幅：${(a.word_range || []).join("–")} 字　|　去AI味：${a.deai_level}</div>
          <label class="ag-toggle"><input type="checkbox" data-ag-toggle="${a.dir}" ${a.enabled ? "checked" : ""}>启用</label>
          <div class="ops">
            <button class="ag-btn-view" data-ag-view="${a.dir}">查看文件</button>
            <button class="ag-btn-gen" data-ag-gen="${a.dir}" style="border:none">测试生成</button>
            <button class="ag-btn-del" data-ag-del="${a.dir}">删除</button>
          </div>
        </div>`;
      })
      .join("") || '<div class="ag-pill no">暂无 Agent——点上方「导入 skills 包」</div>';
  }

  async renderBase() {
    const box = document.getElementById("ag-base-box");
    if (!box) return;
    try {
      const res = await fetch("/api/agents/base");
      const d = await res.json();
      const list = d.data || [];
      box.innerHTML =
        "<b>底座能力（base/ 全局共享）</b><div class='chips'>" +
        list
          .map((b) => `<span class="chip" data-ag-base="${b.name}">${b.name}</span>`)
          .join("") +
        "</div>";
      this._base = list;
    } catch (e) {
      box.innerHTML = "<b>底座能力</b><div class='chips'><span>加载失败</span></div>";
    }
  }

  renderGenSelect() {
    const sel = document.getElementById("ag-gen-agent");
    if (!sel) return;
    sel.innerHTML =
      '<option value="">选择 Agent…</option>' +
      this._agents
        .filter((a) => a.enabled)
        .map((a) => `<option value="${a.dir}">${a.name}（${a.id}）</option>`)
        .join("");
  }

  async viewDetail(dir) {
    const res = await fetch(`/api/agents/${dir}`);
    const d = await res.json();
    if (d.status !== "success") return;
    this._detail = d.data;
    const files = Object.keys(d.data.files);
    this._tab = files.includes("SKILL.md") ? "SKILL.md" : files[0];
    document.getElementById("ag-dlg-title").textContent = `${d.data.meta.name || dir}（${dir}）`;
    document.getElementById("ag-dlg-tabs").innerHTML = files
      .map((f) => `<button data-ag-tab="${f}" class="${f === this._tab ? "on" : ""}">${f}</button>`)
      .join("");
    this.showTab();
    document.getElementById("ag-modal").classList.add("show");
  }

  showTab() {
    document.getElementById("ag-dlg-body").textContent = this._detail.files[this._tab] || "";
    document.querySelectorAll("#ag-dlg-tabs button").forEach((b) => b.classList.toggle("on", b.dataset.agTab === this._tab));
  }

  async genTest(dir) {
    const topic = (document.getElementById("ag-gen-topic").value || "").trim();
    if (!topic) {
      if (window.app) window.app.showNotification("请输入测试话题", "error");
      return;
    }
    const btn = document.getElementById("ag-gen-run");
    const box = document.getElementById("ag-gen-result");
    btn.disabled = true;
    btn.textContent = "生成中…（30-90 秒）";
    box.style.display = "block";
    box.textContent = "生成中…";
    try {
      const res = await fetch(`/api/agents/${dir}/generate`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ topic }),
      });
      const d = await res.json();
      if (d.status !== "success") throw new Error(d.detail || "生成失败");
      box.innerHTML = `【已保存】${d.title}<br>文件：${d.path}<br><button class="ag-btn-view" id="ag-open-editor" data-editor-path="${d.path}" style="margin-top:6px;cursor:pointer">查看文章（编辑器）</button>`;
      if (window.app) window.app.showNotification("Skill 生成完成，文章已入库", "success");
    } catch (e) {
      box.textContent = "生成失败：" + e.message;
      if (window.app) window.app.showNotification("生成失败：" + e.message, "error");
    } finally {
      btn.disabled = false;
      btn.textContent = "生成";
    }
  }

  onClick(e) {
    const t = e.target.closest("button, .chip");
    if (!t) return;
    if (t.id === "ag-new") return this.openNew();
    if (t.id === "ag-new-close") return document.getElementById("ag-new-modal").classList.remove("show");
    if (t.id === "ag-n-save") return this.create();
    if (t.id === "ag-import") return document.getElementById("ag-import-file").click();
    if (t.id === "ag-gen-run") {
      const dir = document.getElementById("ag-gen-agent").value;
      if (!dir) {
        if (window.app) window.app.showNotification("请先选择 Agent", "error");
        return;
      }
      return this.genTest(dir);
    }
    if (t.id === "ag-dlg-close") return document.getElementById("ag-modal").classList.remove("show");
    if (t.id === "ag-open-editor") return (location.href = "/editor?path=" + encodeURIComponent(t.dataset.editorPath));
    if (t.dataset.agView) return this.viewDetail(t.dataset.agView);
    if (t.dataset.agGen) return this.genTest(t.dataset.agGen);
    if (t.dataset.agDel) return this.del(t.dataset.agDel);
    if (t.dataset.agTab) {
      this._tab = t.dataset.agTab;
      return this.showTab();
    }
    if (t.dataset.agBase) {
      const b = (this._base || []).find((x) => x.name === t.dataset.agBase);
      if (b) {
        this._detail = { meta: { name: "底座 · " + b.name }, files: { [b.file]: b.content } };
        this._tab = b.file;
        document.getElementById("ag-dlg-title").textContent = "底座 · " + b.name;
        document.getElementById("ag-dlg-tabs").innerHTML = `<button class="on">${b.file}</button>`;
        this.showTab();
        document.getElementById("ag-modal").classList.add("show");
      }
    }
  }

  openNew() {
    const chans = document.getElementById("ag-n-chans");
    if (chans && !chans.dataset.filled) {
      const list = ["微信公众号", "头条", "百家号", "知乎", "CSDN", "博客园", "微博", "小红书", "什么值得买"];
      chans.innerHTML = list
        .map((c) => `<label style="display:inline-flex;gap:4px;align-items:center;font-size:12px;border:1px solid #e3e8ef;border-radius:7px;padding:5px 10px;cursor:pointer"><input type="checkbox" value="${c}">${c}</label>`)
        .join("");
      chans.dataset.filled = "1";
    }
    document.getElementById("ag-n-msg").textContent = "";
    document.getElementById("ag-new-modal").classList.add("show");
  }

  async create() {
    const name = (document.getElementById("ag-n-name").value || "").trim();
    const sp = (document.getElementById("ag-n-sp").value || "").trim();
    const msg = document.getElementById("ag-n-msg");
    if (!name || !sp) {
      msg.textContent = "名称与人设（system prompt）为必填";
      msg.style.color = "#d5304f";
      return;
    }
    const channels = Array.from(document.querySelectorAll("#ag-n-chans input:checked")).map((c) => c.value);
    const btn = document.getElementById("ag-n-save");
    btn.disabled = true;
    btn.textContent = "创建中…";
    try {
      const res = await fetch("/api/agents/create", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name,
          agent_id: (document.getElementById("ag-n-id").value || "").trim(),
          channels,
          word_range: [parseInt(document.getElementById("ag-n-wmin").value || "1000", 10), parseInt(document.getElementById("ag-n-wmax").value || "2000", 10)],
          deai_level: document.getElementById("ag-n-deai").value,
          title_formula: (document.getElementById("ag-n-formula").value || "").trim(),
          system_prompt: sp,
          task_template: (document.getElementById("ag-n-tt").value || "").trim(),
        }),
      });
      const d = await res.json();
      if (d.status !== "success") throw new Error(d.detail || "创建失败");
      if (window.app) window.app.showNotification(`Skill「${d.name}」已创建`, "success");
      document.getElementById("ag-new-modal").classList.remove("show");
      document.getElementById("ag-n-name").value = "";
      document.getElementById("ag-n-sp").value = "";
      document.getElementById("ag-n-tt").value = "";
      this.reload();
    } catch (e) {
      msg.textContent = e.message;
      msg.style.color = "#d5304f";
    } finally {
      btn.disabled = false;
      btn.textContent = "创建";
    }
  }

  async del(dir) {
    if (!confirm(`确认删除 Agent「${dir}」？目录及 6 个文件将一并删除。`)) return;
    await fetch(`/api/agents/${dir}`, { method: "DELETE" });
    if (window.app) window.app.showNotification("已删除", "success");
    this.reload();
  }

  onChange(e) {
    if (e.target.id === "ag-import-file" && e.target.files.length) return this.importZip(e.target.files[0]);
    if (e.target.dataset.agToggle !== undefined) return this.toggle(e.target.dataset.agToggle, e.target.checked);
  }

  async toggle(dir, enabled) {
    await fetch(`/api/agents/${dir}/toggle`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ enabled }),
    });
    if (window.app) window.app.showNotification(enabled ? "已启用" : "已停用", "success");
    this.reload();
  }

  async importZip(file) {
    const fd = new FormData();
    fd.append("file", file);
    if (window.app) window.app.showNotification("导入中…", "info");
    const res = await fetch("/api/agents/import", { method: "POST", body: fd });
    const d = await res.json();
    if (d.status !== "success") {
      if (window.app) window.app.showNotification("导入失败：" + (d.detail || ""), "error");
      return;
    }
    if (window.app)
      window.app.showNotification(`导入完成：新增 ${d.added.length} 个 Agent${d.base_files ? `，底座 ${d.base_files} 个` : ""}`, "success");
    this.reload();
  }
}

document.addEventListener("DOMContentLoaded", () => {
  const v = document.getElementById("config-agent-config");
  if (!v) return;
  const boot = () => {
    if (!window._agentConfig) {
      window._agentConfig = new AgentConfig();
      window._agentConfig.boot();
    }
  };
  boot();
});
window.AgentConfig = AgentConfig;
