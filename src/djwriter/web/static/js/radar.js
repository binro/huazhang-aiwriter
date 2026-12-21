/**
 * 热点雷达 + 智能选题（M4/M5）— 事件委托
 */
class RadarManager {
  constructor() {
    this._platforms = ['微博', '抖音', '哔哩哔哩', '今日头条', '百度热点', '知乎热榜', '小红书'];
    this._on = new Set(this._platforms.slice(0, 5));
    try {
      document.addEventListener('click', (e) => this.onClick(e));
      this.renderTabs();
      this.load();
    } catch (err) {
      const g = document.getElementById('rad-grid');
      if (g) g.innerHTML = '<div class="rad-err">初始化失败：' + err.message + '</div>';
      if (window.console && console.error) console.error('[RadarManager]', err);
    }
  }

  onClick(e) {
    const t = e.target.closest('button, .rad-item');
    if (!t) return;
    if (t.classList.contains('rad-tab')) {
      const pf = t.dataset.pf;
      if (this._on.has(pf)) this._on.delete(pf); else this._on.add(pf);
      this.renderTabs();
      this.load();
    } else if (t.id === 'rad-refresh') {
      this.load(true);
    } else if (t.id === 'sug-go') {
      this.suggest();
    } else if (t.classList.contains('rad-use')) {
      e.stopPropagation();
      this.toCreate(t.dataset.topic);
    } else if (t.classList.contains('rad-item')) {
      this.toCreate(t.dataset.name);
    } else if (t.dataset.sugUse) {
      this.toCreate(decodeURIComponent(t.dataset.sugUse));
    }
  }

  toCreate(topic) {
    if (!topic) return;
    try { localStorage.setItem('djhz-handoff-topic', topic); } catch (e) {}
    if (window.app && window.app.switchView) window.app.switchView('creative-workshop');
    setTimeout(() => {
      const input = document.getElementById('topic-input');
      if (input) {
        input.value = topic;
        input.dispatchEvent(new Event('input', { bubbles: true }));
      }
    }, 300);
    if (window.app) window.app.showNotification('已代入大鲸华章：' + topic.slice(0, 20), 'info');
  }

  renderTabs() {
    const bar = document.getElementById('rad-tabs');
    bar.innerHTML = this._platforms
      .map((p) => `<button class="rad-tab ${this._on.has(p) ? 'on' : ''}" data-pf="${p}">${p}</button>`)
      .join('');
  }

  async load(refresh) {
    const grid = document.getElementById('rad-grid');
    if (!grid) return;
    grid.innerHTML = '<div class="rad-err">加载中…</div>';
    try {
      const pls = Array.from(this._on).join(',');
      const res = await fetch(`/api/radar?platforms=${encodeURIComponent(pls)}&cnt=10${refresh ? '&refresh=1' : ''}`);
      const data = await res.json();
      if (data.status !== 'success') throw new Error(data.detail || '加载失败');
      const at = document.getElementById('rad-time');
      if (at) at.textContent = `更新于 ${data.fetched_at} · 成功 ${data.ok_count}/${data.total} 平台 · 10分钟缓存`;
      grid.innerHTML = data.platforms
        .map((pf) => {
          if (!pf.ok) {
            return `<div class="rad-card"><h3>${pf.platform}<span class="src">不可用</span></h3><div class="rad-err">${pf.error || '数据源暂不可用'}</div></div>`;
          }
          const items = pf.items
            .map((it, i) => {
              const cls = it.rank === 1 ? 't1' : it.rank === 2 ? 't2' : it.rank === 3 ? 't3' : '';
              return `<div class="rad-item" data-name="${(it.name || '').replace(/"/g, '&quot;')}">
                <span class="rk ${cls}">${it.rank}</span>
                <span style="flex:1">${it.name}</span>
                ${it.heat ? `<span class="ht">${it.heat}</span>` : ''}
                <button class="rad-use" data-topic="${(it.name || '').replace(/"/g, '&quot;')}" title="以此话题去批量创作">以此创作</button>
              </div>`;
            })
            .join('');
          const srcMap = { zhiwei: "知微", weibo: "微博", baidu: "百度", toutiao: "头条" };
          const srcName = srcMap[(pf.source || "").toLowerCase()] || pf.source;
          return `<div class="rad-card"><h3>${pf.platform}<span class="src">${srcName}</span></h3>${items}</div>`;
        })
        .join('');
    } catch (e) {
      grid.innerHTML = '<div class="rad-err">加载失败：' + e.message + '</div>';
    }
  }

  async suggest() {
    const btn = document.getElementById('sug-go');
    const grid = document.getElementById('sug-grid');
    btn.disabled = true;
    btn.textContent = 'AI 思考中…';
    grid.innerHTML = '<div class="rad-err">正在结合热点与素材库生成选题…（约 10-30 秒）</div>';
    try {
      const res = await fetch('/api/topics/suggest', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ count: 5 }),
      });
      const data = await res.json();
      if (data.status !== 'success') throw new Error(data.detail || '生成失败');
      const list = data.suggestions || [];
      grid.innerHTML = list.length
        ? list
            .map(
              (s) => `<div class="sug-card">
            <div class="t">${s.topic}<span class="score">★ ${s.score}</span></div>
            <div class="a">${s.angle}</div>
            <div class="w">${s.why}</div>
            ${s.platform ? `<div class="pf">首发建议：${s.platform}</div>` : ''}
            <div class="ops"><button data-sug-use="${encodeURIComponent(s.topic)}">用这个话题创作 →</button></div>
          </div>`
            )
            .join('')
        : '<div class="rad-err">没有可用建议，请重试</div>';
    } catch (e) {
      grid.innerHTML = '<div class="rad-err">生成失败：' + e.message + '</div>';
    } finally {
      btn.disabled = false;
      btn.textContent = '生成选题建议';
    }
  }
}

window.RadarManager = RadarManager;
