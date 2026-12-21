/**
 * 账户管理（M5批+）— 平台登录态 + 各账号 API 配置，事件委托
 * 密钥安全：从配置读取"是否已设置"，不回显明文；输入框留空 = 不修改
 */
class AccountManager {
  constructor() {
    this._meta = {
      // 排序规则：文章直发 → 发布草稿 → 粘贴发布
      '小红书': { emoji: '📕', color: '#ff2442', cap: '文章直发' },
      '今日头条': { emoji: '📰', color: '#e33f33', cap: '文章直发' },
      '百家号': { emoji: '🔵', color: '#2932e1', cap: '文章直发（有图即可直发）' },
      '知乎': { emoji: '📖', color: '#0084ff', cap: '文章直发' },
      '博客园': { emoji: '📝', color: '#3272d6', cap: '文章直发（Markdown）' },
      'CSDN': { emoji: '🔧', color: '#fc5531', cap: '文章直发（Markdown）' },
      '微博': { emoji: '🟠', color: '#e6162d', cap: '文章直发（头条文章）' },
      '微信公众号': { emoji: '💚', color: '#07c160', cap: '发布草稿箱 · 需填 appid/secret' },
      '抖音': { emoji: '🎵', color: '#111', cap: '发布草稿 · 粘贴包' },
      '什么值得买': { emoji: '🛍️', color: '#d5304f', cap: '发布草稿（投稿审核）' },
      '快手': { emoji: '🎬', color: '#ff5000', cap: '粘贴发布' },
    };
    this._cfg = null;
    try {
      document.addEventListener('click', (e) => this.onClick(e));
      this.boot();
    } catch (err) {
      if (window.console && console.error) console.error('[AccountManager]', err);
    }
  }

  async boot() {
    this._todayCountMap = {};
    this._loadTodayStats();
    this.loadChannelOverview();
    await this.loadConfig();
    this.load();
  }

  async loadChannelOverview() {
    const box = document.getElementById('channel-overview');
    if (!box) return;
    try {
      const res = await fetch('/api/channels');
      const data = await res.json();
      const list = data.data || [];
      box.innerHTML = list
        .map((c) => {
          const live = c.phase === 1 && c.enabled;
          const accessCls = { API直发: 'api', 自动发布: 'auto', 粘贴包: 'paste' }[c.access] || 'auto';
          return `<div style="border:1px solid ${live ? '#e5e6eb' : '#f0f1f3'};border-radius:8px;padding:8px 10px;${live ? '' : 'opacity:.55'}">
            <b>${c.name}</b> ${live ? '<span style="color:#0a7d34">●</span>' : '<span style="color:#c9cdd4">二期</span>'}<br>
            <span class="pf-badge ${accessCls}" style="font-size:10px;padding:1px 6px;border-radius:7px;background:#eef2ff;color:#4f6ef7">${c.access}</span>
            <span style="color:#8a94a6">登录：${c.login_type}</span>
          </div>`;
        })
        .join('');
    } catch (e) {
      box.innerHTML = '<span style="color:#c0392b">渠道清单加载失败</span>';
    }
  }

  // ---------- 配置读取 ----------
  async loadConfig() {
    try {
      const res = await fetch('/api/config/');
      const data = await res.json();
      this._cfg = data.data || data.config || {};
    } catch (e) {
      this._cfg = {};
    }
  }

  _llmInfo() {
    const api = (this._cfg && this._cfg.api) || {};
    const type = api.api_type || 'Deepseek';
    const block = api[type] || {};
    const keys = Array.isArray(block.api_key) ? block.api_key : [];
    const ki = block.key_index || 0;
    const models = Array.isArray(block.model) ? block.model : [];
    const mi = block.model_index || 0;
    return {
      type,
      has_key: !!(keys[ki] && String(keys[ki]).trim()),
      model: models[mi] || '',
      key_tail: keys[ki] ? String(keys[ki]).slice(-4) : '',
    };
  }

  _imgInfo() {
    const img = (this._cfg && this._cfg.img_api) || {};
    const ali = img.ali || {};
    return {
      type: img.api_type || 'picsum',
      ali_key_set: !!(ali.api_key && String(ali.api_key).trim()),
      model: ali.model || 'wanx2.0-t2i-turbo',
    };
  }

  _gzhInfo() {
    const w = (this._cfg && this._cfg.wechat) || {};
    const c = (w.credentials || [])[0] || {};
    return {
      appid: c.appid || '',
      has_secret: !!(c.appsecret && String(c.appsecret).trim()),
      raw: c,
    };
  }

  async _patchConfig(config_data) {
    const r1 = await fetch('/api/config/', {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ config_data }),
    });
    const d1 = await r1.json();
    if (d1.status !== 'success') throw new Error(d1.detail || '配置更新失败');
    const r2 = await fetch('/api/config/', { method: 'POST' });
    const d2 = await r2.json();
    if (d2.status !== 'success') throw new Error(d2.detail || '配置落盘失败');
  }

  // ---------- 渲染 ----------
  _freshDays(savedAt) {
    try {
      const d = Math.floor((Date.now() - new Date(savedAt.replace(' ', 'T')).getTime()) / 86400000);
      if (d <= 0) return '（今日保存）';
      if (d < 30) return '（' + d + ' 天前保存）';
      return '（超过 30 天，建议重新登录）';
    } catch (e) {
      return '';
    }
  }

  async _loadTodayStats() {
    this._todayCountMap = {};
    try {
      const res = await fetch('/api/articles');
      const data = await res.json();
      const list = data.articles || [];
      const today = new Date().toISOString().slice(0, 10);
      list.forEach((a) => {
        (a.channels || []).forEach((c) => {
          if (c.success && String(c.timestamp || '').slice(0, 10) === today) {
            const pf = c.platform || '';
            this._todayCountMap[pf] = (this._todayCountMap[pf] || 0) + 1;
          }
        });
      });
    } catch (e) { /* 忽略 */ }
    this.load();
  }

  _todayCount(pf) {
    return (this._todayCountMap || {})[pf] || 0;
  }

  async load() {
    const grid = document.getElementById('acc-grid');
    if (!grid) return;
    let ps = {};
    try {
      const res = await fetch('/api/publish/status');
      ps = (await res.json()).platforms || {};
    } catch (e) { /* 保留空 */ }

    const llc = this._llmInfo();
    const img = this._imgInfo();
    const gzh = this._gzhInfo();

    const platformCards = Object.keys(this._meta)
      .map((pf) => {
        const m = this._meta[pf];
        const s = ps[pf] || { logged_in: false, saved_at: '' };
        const gzhForm =
          pf === '微信公众号'
            ? `<div class="acc-cfg">
                <label>AppID<input id="gzh-appid" type="text" placeholder="${gzh.appid ? gzh.appid : '请输入公众号 AppID'}" value=""></label>
                <label>AppSecret<input id="gzh-secret" type="password" placeholder="${gzh.has_secret ? '已配置（····' + '留空不修改）' : '请输入 AppSecret'}"></label>
                <button class="btn-save" data-acc-save="gzh">保存公众号配置</button>
              </div>`
            : '';
        return `<div class="acc-card${pf === '微信公众号' ? ' acc-span2' : ''}">
          <div class="top">
            <div class="avatar" style="background:${m.color}">${m.emoji}</div>
            <div><div class="name">${pf}</div><div class="cap">${m.cap}</div></div>
            <span class="acc-pill ${s.logged_in ? 'ok' : 'no'}">${s.logged_in ? '已登录' : '未登录'}</span>
          </div>
          ${s.saved_at ? `<div class="meta">登录态健康度：${s.logged_in ? '有效' : '失效'} · 保存于 ${s.saved_at.slice(0, 16)}${this._freshDays(s.saved_at)}</div>` : '<div class="meta">尚未保存登录态</div>'}
          <div class="meta">今日已发布：${this._todayCount(pf)} 篇</div>
          ${gzhForm}
          <div class="ops">
            ${s.logged_in ? '' : '<button class="btn-login" data-acc-login="' + pf + '">点击登录</button>'}
            ${s.logged_in ? `<button class="btn-open" data-acc-open="${pf}">打开创作中心 →</button>` : ''}
            ${s.logged_in && ['小红书','今日头条','百家号','知乎','博客园','CSDN','微博'].includes(pf) ? '<span style="font-size:11.5px;color:#27ae60;align-self:center">✔ 支持直发</span>' : ''}
          </div>
        </div>`;
      })
      .join('');

    grid.innerHTML = platformCards;
  }

  // ---------- 交互 ----------
  onClick(e) {
    const t = e.target.closest('button');
    if (!t) return;
    if (t.dataset.accLogin) this.login(t.dataset.accLogin, t);
    else if (t.dataset.accOpen) this.openConsole(t.dataset.accOpen, t);
    else if (t.dataset.accSave === 'img') this.saveImg(t);
    else if (t.dataset.accSave === 'gzh') this.saveGZH(t);
  }

  _setBtn(btn, txt, disabled) {
    if (btn) {
      if (disabled !== undefined) btn.disabled = disabled;
      if (txt !== undefined) {
        btn.dataset.orig = btn.textContent;
        btn.textContent = txt;
      }
    }
  }

  _restoreBtn(btn) {
    if (btn && btn.dataset.orig) {
      btn.textContent = btn.dataset.orig;
      btn.disabled = false;
    }
  }

  async saveLLC(btn) {
    this._setBtn(btn, '保存中…', true);
    try {
      const key = (document.getElementById('llc-key') || {}).value || '';
      const model = ((document.getElementById('llc-model') || {}).value || '').trim();
      const info = this._llmInfo();
      const block = {};
      if (key.trim()) {
        block.api_key = [key.trim()];
        block.key_index = 0;
      }
      if (model && model !== info.model) {
        block.model = [model];
        block.model_index = 0;
      }
      if (!Object.keys(block).length) {
        if (window.app) window.app.showNotification('没有需要保存的修改', 'info');
        return;
      }
      await this._patchConfig({ api: { [info.type]: block } });
      if (window.app) window.app.showNotification('AI 引擎配置已保存', 'success');
      await this.loadConfig();
      this.load();
    } catch (e) {
      if (window.app) window.app.showNotification('保存失败：' + e.message, 'error');
      this._restoreBtn(btn);
    }
  }

  async saveImg(btn) {
    this._setBtn(btn, '保存中…', true);
    try {
      const type = (document.getElementById('img-type') || {}).value || 'picsum';
      const key = ((document.getElementById('img-key') || {}).value || '').trim();
      const model = ((document.getElementById('img-model') || {}).value || '').trim() || 'wanx2.0-t2i-turbo';
      const payload = { img_api: { api_type: type, ali: { model } } };
      if (type === 'ali') {
        if (!key && !this._imgInfo().ali_key_set) {
          if (window.app) window.app.showNotification('阿里配图需要填写 API Key', 'error');
          this._restoreBtn(btn);
          return;
        }
        if (key) payload.img_api.ali.api_key = key;
      }
      await this._patchConfig(payload);
      if (window.app) window.app.showNotification('配图配置已保存', 'success');
      await this.loadConfig();
      this.load();
    } catch (e) {
      if (window.app) window.app.showNotification('保存失败：' + e.message, 'error');
      this._restoreBtn(btn);
    }
  }

  async saveGZH(btn) {
    this._setBtn(btn, '保存中…', true);
    try {
      const appid = ((document.getElementById('gzh-appid') || {}).value || '').trim();
      const secret = ((document.getElementById('gzh-secret') || {}).value || '').trim();
      const cur = this._gzhInfo();
      const cred = { ...cur.raw };
      if (appid) cred.appid = appid;
      if (secret) cred.appsecret = secret;
      if (!cred.appid || !cred.appsecret) {
        if (window.app) window.app.showNotification('AppID 和 AppSecret 都需要填写', 'error');
        this._restoreBtn(btn);
        return;
      }
      await this._patchConfig({ wechat: { credentials: [cred] } });
      if (window.app) window.app.showNotification('公众号配置已保存', 'success');
      await this.loadConfig();
      this.load();
    } catch (e) {
      if (window.app) window.app.showNotification('保存失败：' + e.message, 'error');
      this._restoreBtn(btn);
    }
  }

  async openConsole(pf, btn) {
    const old = btn.textContent;
    btn.disabled = true;
    btn.textContent = '打开中…';
    try {
      const res = await fetch('/api/publish/open', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ platform: pf }),
      });
      const data = await res.json();
      if (data.status !== 'success') throw new Error(data.detail || '打开失败');
      if (window.app) window.app.showNotification(`${pf} 创作中心已打开（免登录）——用完直接关窗口即可`, 'success');
    } catch (e) {
      if (window.app) window.app.showNotification('打开失败：' + e.message, 'error');
    } finally {
      btn.disabled = false;
      btn.textContent = old;
    }
  }

  async login(pf, btn) {
    const old = btn.textContent;
    btn.disabled = true;
    btn.textContent = '等待登录…';
    if (window.app) window.app.showNotification(`浏览器窗口已打开，请在窗口中登录 ${pf}（最多等 5 分钟）`, 'info');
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
      btn.disabled = false;
      btn.textContent = old;
      this.load();
    }
  }
}

window.AccountManager = AccountManager;
