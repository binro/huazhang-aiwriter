/**
 * 黑名单面板（M5批+）— 规则/词库/导入，事件委托
 */
class BlacklistPanel {
  constructor() {
    this._words = [];
    this._settings = { rules: {}, auto_replace: false };
    this._categories = {};
    this._filter = "";
    try {
      document.addEventListener('click', (e) => this.onClick(e));
      document.addEventListener('change', (e) => this.onChange(e));
      this.load();
    } catch (err) {
      if (window.console && console.error) console.error('[BlacklistPanel]', err);
    }
  }

  esc(s) {
    return String(s == null ? '' : s).replace(/</g, '&lt;');
  }

  catName(key) {
    return (this._categories && this._categories[key]) || key;
  }

  async load() {
    try {
      const res = await fetch('/api/blacklist');
      const data = await res.json();
      if (data.status !== 'success') throw new Error(data.detail || '加载失败');
      this._words = data.words || [];
      this._settings = data.settings || { rules: {}, auto_replace: false };
      this._categories = data.categories || {};
      this.renderRules();
      this.renderTabs();
      this.renderTable();
      this.renderCats();
    } catch (e) {
      const t = document.getElementById('bl-tbody');
      if (t) t.innerHTML = `<tr><td colspan="4">加载失败：${this.esc(e.message)}</td></tr>`;
    }
  }

  renderRules() {
    const box = document.getElementById('bl-rules');
    if (!box) return;
    const rules = this._settings.rules || {};
    box.innerHTML = Object.keys(this._categories)
      .map(
        (k) =>
          `<label><input type="checkbox" data-bl-rule="${k}" ${rules[k] !== false ? 'checked' : ''}>文章图片${this.esc(this._categories[k])}</label>`
      )
      .join('');
    const ar = document.getElementById('bl-autoreplace');
    if (ar) ar.checked = !!this._settings.auto_replace;
  }

  renderCats() {
    const opts = Object.entries(this._categories)
      .map(([k, v]) => `<option value="${k}">${v}</option>`)
      .join('');
    const custom = '<option value="自定义">自定义</option>';
    ['bl-add-cat', 'bl-import-cat'].forEach((id) => {
      const el = document.getElementById(id);
      if (el) el.innerHTML = opts + custom;
    });
  }

  renderTabs() {
    const box = document.getElementById('bl-tabs');
    if (!box) return;
    const counts = {};
    this._words.forEach((w) => (counts[w.category] = (counts[w.category] || 0) + 1));
    box.innerHTML =
      `<button class="bl-tab ${this._filter === '' ? 'on' : ''}" data-bl-filter="">全部 (${this._words.length})</button>` +
      Object.keys(this._categories)
        .filter((k) => counts[k])
        .map(
          (k) =>
            `<button class="bl-tab ${this._filter === k ? 'on' : ''}" data-bl-filter="${k}">${this.esc(this._categories[k])} (${counts[k]})</button>`
        )
        .join('') +
      (counts['自定义']
        ? `<button class="bl-tab ${this._filter === '自定义' ? 'on' : ''}" data-bl-filter="自定义">自定义 (${counts['自定义']})</button>`
        : '');
  }

  renderTable() {
    const tb = document.getElementById('bl-tbody');
    if (!tb) return;
    const list = this._filter ? this._words.filter((w) => w.category === this._filter) : this._words;
    const cnt = document.getElementById('bl-count');
    if (cnt) cnt.textContent = this._words.length;
    const slice = list.slice(0, 400);
    tb.innerHTML = slice.length
      ? slice
          .map(
            (w) => `<tr>
          <td>${this.esc(w.word)}</td>
          <td><span class="pill n">${this.esc(this.catName(w.category))}</span></td>
          <td style="color:#8a94a6">${this.esc(w.source || '')}</td>
          <td><button class="bl-del" data-bl-del="${w.id}">删除</button></td>
        </tr>`
          )
          .join('')
      : '<tr><td colspan="4" style="color:#a5aebc;padding:20px;text-align:center">该类别暂无词条</td></tr>';
  }

  onChange(e) {
    if (e.target.dataset && e.target.dataset.blFilter !== undefined && e.target.dataset.blFilter !== null && e.target.classList.contains('bl-tab')) {
      this._filter = e.target.dataset.blFilter;
      this.renderTabs();
      this.renderTable();
    }
  }

  onClick(e) {
    const t = e.target.closest('button');
    if (!t) return;
    if (t.id === 'bl-save-rules') this.saveRules();
    else if (t.id === 'bl-add-btn') this.addWords();
    else if (t.id === 'bl-import-btn') this.importFile();
    else if (t.id === 'bl-import-text-btn') this.importText();
    else if (t.dataset.blDel) this.del(t.dataset.blDel);
  }

  async saveRules() {
    const rules = {};
    document.querySelectorAll('[data-bl-rule]').forEach((c) => (rules[c.dataset.blRule] = c.checked));
    const auto_replace = !!(document.getElementById('bl-autoreplace') || {}).checked;
    try {
      const res = await fetch('/api/blacklist/settings', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ rules, auto_replace }),
      });
      const data = await res.json();
      if (data.status !== 'success') throw new Error(data.detail || '保存失败');
      if (window.app) window.app.showNotification('黑名单规则已保存（对之后生成的文章与配图生效）', 'success');
    } catch (e) {
      if (window.app) window.app.showNotification('保存失败：' + e.message, 'error');
    }
  }

  async addWords() {
    const raw = ((document.getElementById('bl-add-word') || {}).value || '').trim();
    const cat = (document.getElementById('bl-add-cat') || {}).value || '自定义';
    if (!raw) {
      if (window.app) window.app.showNotification('请输入违禁词', 'error');
      return;
    }
    const words = raw.split(/[,，、;；\s/|]+/).filter((x) => x.trim());
    try {
      const res = await fetch('/api/blacklist/words', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ words, category: cat }),
      });
      const data = await res.json();
      if (data.status !== 'success') throw new Error(data.detail || '添加失败');
      if (window.app) window.app.showNotification(`已添加 ${data.added} 条（重复自动忽略）`, 'success');
      document.getElementById('bl-add-word').value = '';
      this.load();
    } catch (e) {
      if (window.app) window.app.showNotification('添加失败：' + e.message, 'error');
    }
  }

  async importText(text, cat) {
    if (!text || !text.trim()) {
      if (window.app) window.app.showNotification('导入内容为空', 'error');
      return;
    }
    try {
      const res = await fetch('/api/blacklist/import', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text, category: cat || '' }),
      });
      const data = await res.json();
      if (data.status !== 'success') throw new Error(data.detail || '导入失败');
      if (window.app) window.app.showNotification(`导入完成：新增 ${data.added} 条，重复跳过 ${data.skipped} 条`, 'success');
      this.load();
    } catch (e) {
      if (window.app) window.app.showNotification('导入失败：' + e.message, 'error');
    }
  }

  importFile() {
    const fi = document.getElementById('bl-import-file');
    const f = fi && fi.files && fi.files[0];
    if (!f) {
      if (window.app) window.app.showNotification('请先选择 .md 或 .txt 文件', 'error');
      return;
    }
    const cat = (document.getElementById('bl-import-cat') || {}).value || '';
    const reader = new FileReader();
    reader.onload = () => this.importText(String(reader.result || ''), cat);
    reader.readAsText(f, 'utf-8');
  }

  importTextBtn() {
    const t = (document.getElementById('bl-import-text') || {}).value || '';
    const cat = (document.getElementById('bl-import-cat') || {}).value || '';
    this.importText(t, cat);
  }

  async del(id) {
    try {
      await fetch(`/api/blacklist/words/${id}`, { method: 'DELETE' });
      this.load();
    } catch (e) {
      if (window.app) window.app.showNotification('删除失败：' + e.message, 'error');
    }
  }
}

// 挂到既有实例命名空间：config-manager 视图切换时初始化一次
window.BlacklistPanel = BlacklistPanel;
