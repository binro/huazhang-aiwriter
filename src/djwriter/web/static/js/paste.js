/**
 * 手动发布（M6 粘贴包 / M7 一键无头发布 / M8 去AI味）— 事件委托
 */
class PasteManager {
  constructor() {
    this._packChannels = [];  // {name, access, phase}，来自渠道注册表
    this._packPlatforms = [];
    this._checked = new Set(['小红书', '微博']);
    this._packs = {}; // platform -> pack
    this._articlePath = '';
    this._articles = [];   // 文章全量列表（搜索过滤用）
    try {
      document.addEventListener('click', (e) => this.onClick(e));
      document.addEventListener('change', (e) => this.onChange(e));
      this.init();
    } catch (err) {
      if (window.console && console.error) console.error('[PasteManager]', err);
    }
  }

  async init() {
    await this.loadArticles();
    await this.initChannels();
    this.loadPubStatus();
    this.loadRecent();
    const sBox = document.getElementById('pub-article-search');
    if (sBox) sBox.addEventListener('input', () => this.renderArticleOptions());
  }

  renderArticleOptions() {
    const sel = document.getElementById('pub-article');
    if (!sel) return;
    const kw = ((document.getElementById('pub-article-search') || {}).value || '').trim().toLowerCase();
    const arts = (this._articles || []).filter((a) => !kw || String(a.title || '').toLowerCase().includes(kw));
    sel.innerHTML =
      '<option value="">' + (arts.length ? '— 选择文章 —' : '无匹配文章') + '</option>' +
      arts
        .map(
          (a) =>
            `<option value="${encodeURIComponent(a.path)}">${(a.title || '').slice(0, 30)}</option>`
        )
        .join('');
  }

  onChange(e) {
    if (e.target.closest('#pst-platforms input')) {
      const pf = e.target.dataset.pf;
      if (e.target.checked) this._checked.add(pf); else this._checked.delete(pf);
    }
  }

  onClick(e) {
    const t = e.target.closest('button');
    if (!t) return;
    if (t.id === 'pst-gen') this.genPacks();

    else if (t.id === 'pub-run') this.publish();
    else if (t.dataset.copyPack) {
      const pack = this._packs[t.dataset.copyPack];
      if (pack) this.copy(this.composeText(pack));
    } else if (t.dataset.dlPack) {
      const pack = this._packs[t.dataset.dlPack];
      if (pack) this.download(pack);
    }
  }

  composeText(pack) {
    let text = (pack.title || '') + '\n\n' + (pack.body || '');
    if (pack.tags && pack.tags.length) text += '\n\n' + pack.tags.map((x) => '#' + x).join(' ');
    return text;
  }

  async copy(text) {
    try {
      await navigator.clipboard.writeText(text);
      if (window.app) window.app.showNotification('已复制到剪贴板', 'success');
    } catch (err) {
      const ta = document.createElement('textarea');
      ta.value = text;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand('copy');
      ta.remove();
      if (window.app) window.app.showNotification('已复制到剪贴板', 'success');
    }
  }

  download(pack) {
    const blob = new Blob([this.composeText(pack)], { type: 'text/plain;charset=utf-8' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = (pack.title || 'paste').replace(/[\\/:*?"<>|]/g, '_').slice(0, 40) + '-' + pack.platform + '.txt';
    a.click();
    URL.revokeObjectURL(a.href);
  }

  async loadArticles() {
    const sel = document.getElementById('pub-article');
    if (!sel) return;
    try {
      const res = await fetch('/api/library/articles?tab=all');
      const data = await res.json();
      this._articles = data.data || [];
      this.renderArticleOptions();
    } catch (e) {
      sel.innerHTML = '<option value="">文章列表加载失败</option>';
    }
  }

  async loadChannelRegistry() {
    try {
      const res = await fetch('/api/channels');
      const data = await res.json();
      const list = (data.data || []).filter((c) => c.enabled);
      this._packChannels = list.map((c) => ({ name: c.name, access: c.access, phase: c.phase }));
    } catch (e) {
      this._packChannels = [{ name: '小红书', access: '自动发布', phase: 1 }, { name: '今日头条', access: '自动发布', phase: 1 }];
    }
    this._packPlatforms = this._packChannels.map((c) => c.name);
    this._checked = new Set([...this._checked].filter((n) => this._packPlatforms.includes(n)));
  }

  async initChannels() {
    await this.loadChannelRegistry();
    this.renderPlatformChecks();
  }

  renderPlatformChecks() {
    const box = document.getElementById('pst-platforms');
    if (!box) return;
    const accessCls = { API直发: 'api', 自动发布: 'auto', 粘贴包: 'paste' };
    box.innerHTML = this._packChannels
      .map((c) => {
        const checked = this._checked.has(c.name) ? 'checked' : '';
        const cls = accessCls[c.access] || 'auto';
        const phaseTag = c.phase === 2 ? '<span class="pf-phase">二期</span>' : '';
        return `<label><input type="checkbox" data-pf="${c.name}" ${checked}>${c.name}<span class="pf-badge ${cls}">${c.access}</span>${phaseTag}</label>`;
      })
      .join('');
  }

  _currentArticle() {
    const sel = document.getElementById('pub-article');
    this._articlePath = decodeURIComponent((sel && sel.value) || '');
    if (!this._articlePath) {
      if (window.app) window.app.showNotification('请先选择要发布的文章', 'error');
      return '';
    }
    return this._articlePath;
  }

  async genPacks() {
    const path = this._currentArticle();
    if (!path) return;
    const pls = Array.from(this._checked);
    if (!pls.length) {
      if (window.app) window.app.showNotification('至少勾选一个平台', 'error');
      return;
    }
    const box = document.getElementById('pst-packs');
    box.innerHTML = '<div class="hint">生成中…（每平台一次 AI 改写，约 10-30 秒）</div>';
    try {
      const res = await fetch('/api/paste/packs', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ path, platforms: pls }),
      });
      const data = await res.json();
      if (data.status !== 'success') throw new Error(data.detail || '生成失败');
      this._packs = {};
      box.innerHTML = data.packs
        .map((p) => {
          this._packs[p.platform] = p;
          return `<div class="pack">
          <div class="ph"><span class="pf-name">${p.platform}</span>${p.note ? `<span class="note">${p.note}</span>` : ''}
            <button class="btn gray" data-copy-pack="${p.platform}">复制全文</button>
            <button class="btn gray" data-dl-pack="${p.platform}">下载 .txt</button>
          </div>
          <div class="ttl">${p.title || ''}</div>
          <div class="bdy">${(p.body || '').replace(/</g, '&lt;')}</div>
          ${p.tags && p.tags.length ? `<div class="tags">${p.tags.map((x) => `<span>#${x}</span>`).join('')}</div>` : ''}
        </div>`;
        })
        .join('');
      if (window.app) window.app.showNotification('粘贴包已生成，可直接复制到各平台', 'success');
    } catch (e) {
      box.innerHTML = '<div class="hint" style="color:#c0392b">生成失败：' + e.message + '</div>';
    }
  }

  async deai() {
    const path = this._currentArticle();
    if (!path) return;
    const box = document.getElementById('pst-packs');
    box.innerHTML = '<div class="hint">去 AI 味处理中…</div>';
    try {
      const res = await fetch('/api/deai', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ path, strength: 'standard', apply: true, use_llm: true }),
      });
      const data = await res.json();
      if (data.status !== 'success') throw new Error(data.detail || '处理失败');
      const ch = (data.changes || [])
        .map((c) => `<span class="tags"><span>${c.label} ×${c.count}</span></span>`)
        .join('');
      box.innerHTML = `<div class="pack">
        <div class="ph"><span class="pf-name">去 AI 味完成</span><span class="note">共 ${data.total} 处调整</span></div>
        <div style="margin:6px 0">${ch || '<span class="hint">这篇没有检出明显 AI 痕迹</span>'}</div>
        ${data.out_path ? `<div class="hint">已另存为：<b>${data.out_path.split(/[\\\\/]/).pop()}</b>（原文件保留）—— 可在文章管理里预览「_人味」文件</div>` : ''}
      </div>`;
      this.loadArticles();
    } catch (e) {
      box.innerHTML = '<div class="hint" style="color:#c0392b">处理失败：' + e.message + '</div>';
    }
  }

  async loadPubStatus() {
    try {
      const res = await fetch('/api/publish/status');
      const data = await res.json();
      const ps = data.platforms || {};
      this._loggedPlatforms = Object.keys(ps).filter((pf) => ps[pf] && ps[pf].logged_in);
      // 发布平台复选框（标注登录态；已登录默认勾选）
      const pfBox = document.getElementById('pub-platforms');
      if (pfBox) {
        const supported = ['小红书', '今日头条', '微信公众号', '知乎', '博客园', 'CSDN', '微博', '什么值得买'];
        pfBox.innerHTML = supported
          .map((pf) => {
            const logged = this._loggedPlatforms.includes(pf);
            return `<label style="display:inline-flex;gap:5px;align-items:center;font-size:13px;border:1px solid #e3e8ef;border-radius:8px;padding:7px 12px;cursor:pointer"><input type="checkbox" data-pub-pf="${pf}" ${logged ? 'checked' : ''}>${pf}<span class="pf-badge ${logged ? 'auto' : 'paste'}" style="font-size:10px">${logged ? '已登录' : '未登录'}</span></label>`;
          })
          .join('');
      }
    } catch (e) {
      const pfBox = document.getElementById('pub-platforms');
      if (pfBox) pfBox.innerHTML = '<span style="color:#d5304f;font-size:12.5px">状态加载失败</span>';
    }
  }

  async loadRecent() {
    const box = document.getElementById('pub-recent');
    if (!box) return;
    try {
      const res = await fetch('/api/publish/recent-runs?limit=20');
      const data = await res.json();
      const rows = data.data || [];
      box.innerHTML =
        rows
          .map(
            (r) => `<div class="row">
            <span class="ts">${(r.ts || '').slice(0, 16).replace('T', ' ')}</span>
            <span class="st ${r.success ? 's' : 'f'}">${r.success ? '成功' : '失败'}</span>
            <span class="tt">${r.title || ''}</span>
            <span class="pf">→ ${r.platform}</span>
            <span class="er">${r.error || ''}</span>
          </div>`
          )
          .join('') || '<div class="row" style="color:#8a94a6">暂无发布记录——完成一次发布后这里会显示结果</div>';
    } catch (e) {
      box.innerHTML = '<div class="row" style="color:#d5304f">近期状态加载失败</div>';
    }
  }

  async login(pf) {
    if (window.app) window.app.showNotification('浏览器窗口已打开，请完成登录（最多等 5 分钟）', 'info');
    try {
      const res = await fetch('/api/publish/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ platform: pf }),
      });
      const data = await res.json();
      if (data.status !== 'success') throw new Error(data.detail || '登录流程失败');
      if (window.app) window.app.showNotification(data.logged_in ? `${pf} 登录态已保存` : '超时未检测到登录，请重试', data.logged_in ? 'success' : 'error');
    } catch (e) {
      if (window.app) window.app.showNotification('登录失败：' + e.message, 'error');
    } finally {
      this.loadPubStatus();
    }
  }

  async publish() {
    const path = this._currentArticle();
    if (!path) return;
    const logged = this._loggedPlatforms || [];
    const pls = Array.from(document.querySelectorAll('#pub-platforms input:checked')).map((c) => c.dataset.pubPf);
    if (!pls.length) {
      if (window.app) window.app.showNotification('请至少勾选一个发布平台', 'error');
      return;
    }
    const notLogged = pls.filter((p) => !logged.includes(p));
    if (notLogged.length) {
      if (window.app) window.app.showNotification('请先登录：' + notLogged.join('、'), 'error');
      return;
    }
    const box = document.getElementById('pub-results');
    box.innerHTML = '<div class="hint">发布中…（无头浏览器自动操作，每平台约 20-40 秒）</div>';
    try {
      const res = await fetch('/api/publish/run', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ path, platforms: pls, packs: this._packs, use_pack: true }),
      });
      const data = await res.json();
      if (data.status !== 'success') throw new Error(data.detail || '发布失败');
      box.innerHTML = data.results
        .map((r) => {
          // 登录态失效类失败：只提示重新登录，不附过程截图（2026-11-11 用户要求）
          const loginFail = /登录态已失效|重新登录/.test(r.detail || '');
          return `<div class="res-card ${r.ok ? 'good' : 'bad'}">
        <b>${r.platform}</b> · ${r.ok ? '✅' : '❌'} ${r.detail || ''}
        ${r.shot && !loginFail ? `<a href="/api/articles/preview?path=${encodeURIComponent(r.shot)}" target="_blank">查看过程截图</a>` : ''}
      </div>`;
        })
        .join('');
      this.loadRecent();
    } catch (e) {
      box.innerHTML = '<div class="res-card bad">发布失败：' + e.message + '</div>';
      this.loadRecent();
    }
  }
}

window.PasteManager = PasteManager;
