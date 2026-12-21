/**
 * 无人值守任务中心（M5批）— 一条龙任务 CRUD，事件委托
 */
class UnattendedManager {
  constructor() {
    try {
      document.addEventListener('click', (e) => this.onClick(e));
      document.addEventListener('change', (e) => this.onChange(e));
      this.loadPubChips();
      this.loadStyleOptions();
      this.load();
    } catch (err) {
      if (window.console && console.error) console.error('[UnattendedManager]', err);
    }
  }

  bindFreqToggle() {
    const sel = document.getElementById('una-freq');
    if (!sel) return;
    const sync = () => {
      const v = sel.value;
      const w = document.getElementById('una-week-wrap');
      const it = document.getElementById('una-interval-wrap');
      if (w) w.style.display = v === 'weekly' ? 'inline-flex' : 'none';
      if (it) it.style.display = v === 'interval' ? 'inline-flex' : 'none';
    };
    sel.addEventListener('change', sync);
    sync();
  }

  freqLabel(t) {
    const f = t.freq || 'daily';
    if (f === 'weekly') {
      const names = { 1: '一', 2: '二', 3: '三', 4: '四', 5: '五', 6: '六', 0: '日' };
      const ds = String(t.week_days || '').split(',').filter(Boolean).map((x) => names[x] || x);
      return '每周' + (ds.join('/') || '?');
    }
    if (f === 'interval') return '每 ' + (t.interval_days || 1) + ' 天';
    return '每天';
  }

  async loadStyleOptions() {
    const box = document.getElementById('una-styles');
    if (!box) return;
    try {
      const res = await fetch('/api/agents');
      const data = await res.json();
      const styles = (data.data || []).filter((a) => a.enabled).map((a) => ({ key: a.name, name: a.name }));
      box.innerHTML = styles
        .map((x, i) => `<label style="display:inline-flex;gap:4px;align-items:center;font-size:12.5px"><input type="checkbox" data-una-style="${x.key || x.name}" ${i === 0 ? 'checked' : ''}>${x.name}</label>`)
        .join('');
    } catch (e) { /* 保留默认 */ }
  }

  async runNow(tid, btn) {
    const old = btn.textContent;
    btn.disabled = true;
    btn.textContent = '触发中…';
    try {
      const res = await fetch(`/api/unattended/${tid}/run`, { method: 'POST' });
      const data = await res.json();
      if (data.status !== 'success') throw new Error(data.detail || '触发失败');
      if (window.app) window.app.showNotification('手动执行已触发：流水线 20 秒内启动，生成约 1-3 分钟', 'info');
      setTimeout(() => this.load(), 5000);
      setTimeout(() => this.loadRuns(), 30000);
    } catch (e) {
      if (window.app) window.app.showNotification('触发失败：' + e.message, 'error');
    } finally {
      btn.disabled = false;
      btn.textContent = old;
    }
  }

  async loadRuns() {
    const box = document.getElementById('una-runs');
    if (!box) return;
    try {
      const res = await fetch('/api/unattended/runs?limit=15');
      const data = await res.json();
      const runs = data.data || [];
      box.innerHTML = runs.length
        ? runs
            .map(
              (r) => `<div class="una-item" style="padding:7px 12px">
            <span class="pill ${r.status === '生成完成' ? 'g' : r.status === '开始生成' ? 'n' : 'r'}">${this.esc(r.status)}</span>
            <span class="nm" style="font-size:12.5px">${this.esc(r.task_name || '')}</span>
            <span class="info" style="color:#667">${this.esc((r.detail || '').slice(0, 60))}</span>
            <span style="margin-left:auto;color:#8a94a6;font-size:11.5px">${this.esc((r.created_at || '').slice(5, 16))}</span>
          </div>`
            )
            .join('')
        : '<div class="una-empty">暂无执行记录 — 创建任务或点「手动执行」试试</div>';
    } catch (e) {
      box.innerHTML = '<div class="una-empty">执行记录加载失败</div>';
    }
  }

  async loadPubChips() {
    const box = document.getElementById('una-pf-chips');
    if (!box) return;
    try {
      const res = await fetch('/api/publish/status');
      const data = await res.json();
      const ps = data.platforms || {};
      box.innerHTML = Object.keys(ps)
        .map((pf) => {
          const on = !!(ps[pf] || {}).logged_in;
          const prefer = pf === '小红书' || pf === '今日头条';
          return `<label class="${on ? '' : 'dis'}" title="${on ? '已登录，可选' : '未登录，先去「账户管理」登录'}">
            <input type="checkbox" data-una-pf="${pf}" ${on && prefer ? 'checked' : ''} ${on ? '' : 'disabled'}>${pf}${on ? '' : '（未登录）'}</label>`;
        })
        .join('');
    } catch (e) {
      box.innerHTML = '<span class="una-empty">平台状态加载失败</span>';
    }
  }

  onChange(e) {
    if (e.target.id === 'una-topic-mode') {
      const v = e.target.value;
      const tv = document.getElementById('una-topic-value');
      if (tv) tv.disabled = v !== '指定话题';
    }
  }

  onClick(e) {
    const t = e.target.closest('button');
    if (!t) return;
    if (t.id === 'una-create') this.create();
    else if (t.id === 'una-refresh') this.load();
    else if (t.id === 'una-runs-refresh') this.loadRuns();
    else if (t.dataset.unaRun) this.runNow(t.dataset.unaRun, t);
    else if (t.dataset.unaToggle) this.toggle(t.dataset.unaToggle, t.dataset.on === '1');
    else if (t.dataset.unaDel) this.remove(t.dataset.unaDel);
    else if (t.dataset.unaPrev) location.href = '/api/articles/preview?path=' + encodeURIComponent(t.dataset.unaPrev);
  }

  async create() {
    const val = (id) => (document.getElementById(id) || {}).value || '';
    const name = val('una-name').trim();
    if (!name) {
      if (window.app) window.app.showNotification('请填写任务名称', 'error');
      return;
    }
    const mode = val('una-topic-mode');
    const topicValue = val('una-topic-value').trim();
    if (mode === '指定话题' && !topicValue) {
      if (window.app) window.app.showNotification('指定话题模式需要填写话题（或改用热点抽样/智能选题）', 'error');
      return;
    }
    const publish = !!((document.getElementById('una-publish') || {}).checked);
    const platforms = Array.from(document.querySelectorAll('[data-una-pf]'))
      .filter((c) => c.checked)
      .map((c) => c.dataset.unaPf);
    if (publish && !platforms.length) {
      if (window.app) window.app.showNotification('启用发布需至少勾选一个平台', 'error');
      return;
    }
    try {
      const res = await fetch('/api/unattended', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name,
          gen_time: val('una-gen-time') || '08:00',
          topic_mode: mode,
          topic_value: topicValue,
          platform: val('una-platform').trim(),
          publish,
          publish_time: val('una-pub-time') || '12:00',
          publish_platforms: platforms,
          auto_deai: !!((document.getElementById('una-deai') || {}).checked),
          auto_image: !!((document.getElementById('una-ai-image') || {}).checked),
          styles: Array.from(document.querySelectorAll('[data-una-style]:checked')).map((c) => c.dataset.unaStyle),
          style: (Array.from(document.querySelectorAll('[data-una-style]:checked')).map((c) => c.dataset.unaStyle)[0]) || '微信公众号',
          image_count: parseInt((document.getElementById('una-image-count') || {}).value || '3', 10),
          freq: (document.getElementById('una-freq') || {}).value || 'daily',
          week_days: Array.from(document.querySelectorAll('[data-week]:checked')).map((c) => c.dataset.week).join(','),
          interval_days: parseInt((document.getElementById('una-interval-days') || {}).value || '2', 10),
          enabled: true,
        }),
      });
      const data = await res.json();
      if (data.status !== 'success') throw new Error(data.detail || '创建失败');
      document.getElementById('una-name').value = '';
      if (window.app) window.app.showNotification('无人值守任务已创建，到点自动执行', 'success');
      this.load();
    } catch (e) {
      if (window.app) window.app.showNotification('创建失败：' + e.message, 'error');
    }
  }

  async toggle(tid, on) {
    try {
      await fetch(`/api/unattended/${tid}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled: !on }),
      });
      this.load();
    } catch (e) {
      if (window.app) window.app.showNotification('操作失败：' + e.message, 'error');
    }
  }

  async remove(tid) {
    try {
      await fetch(`/api/unattended/${tid}`, { method: 'DELETE' });
      this.load();
    } catch (e) {
      if (window.app) window.app.showNotification('删除失败：' + e.message, 'error');
    }
  }

  esc(s) {
    return String(s == null ? '' : s).replace(/</g, '&lt;');
  }

  async load() {
    this.bindFreqToggle();
    const box = document.getElementById('una-list');
    if (!box) return;
    try {
      const res = await fetch('/api/unattended');
      const data = await res.json();
      const list = data.data || [];
      box.innerHTML = list.length
        ? list
            .map((t) => {
              const st = t.last_status || '未运行';
              const bad = st.includes('失败') || st.includes('超时');
              return `<div class="una-item">
            <span class="nm">${this.esc(t.name)}</span>
            <span class="info">${this.freqLabel(t)} ${this.esc(t.gen_time)} 生成 · 风格 ${this.esc(t.style || '微信公众号')} · ${this.esc(t.topic_mode)}${t.publish ? ` · ${this.esc(t.publish_time)} 发布（${(t.publish_platforms || []).join('/') || '未选'}）` : ' · 仅生成'}${t.auto_deai ? ' · 去AI味' : ''}${t.next_run ? ` · 下次 ${this.esc(t.next_run)}` : ''}</span>
            <span class="st ${bad ? 'bad' : ''}">${this.esc(st)}</span>
            ${t.last_article ? `<button class="sch-btn" data-una-prev="${t.last_article}">看文章</button>` : ''}
            <span class="ops">
              <button class="sch-btn" data-una-run="${t.id}" style="color:#4f6ef7;border-color:#4f6ef7">手动执行</button>
              <button class="sch-btn ${t.enabled ? 'on' : ''}" data-una-toggle="${t.id}" data-on="${t.enabled ? 1 : 0}">${t.enabled ? '已启用' : '已停用'}</button>
              <button class="sch-btn" data-una-del="${t.id}">删除</button>
            </span>
          </div>`;
            })
            .join('')
        : '<div class="una-empty">暂无无人值守任务 — 上面建一个，每天自动写稿发布</div>';
    } catch (e) {
      box.innerHTML = '<div class="una-empty">加载失败：' + e.message + '</div>';
    }
  }
}

window.UnattendedManager = UnattendedManager;
