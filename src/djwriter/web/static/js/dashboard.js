/**
 * 数据看板（M9）— 事件委托
 */
class DashboardManager {
  constructor() {
    try {
      this.load();
      this._timer = setInterval(() => {
        if (document.getElementById('dsh-cards')) this.load();
      }, 30000);
    } catch (err) {
      if (window.console && console.error) console.error('[DashboardManager]', err);
    }
  }

  esc(s) {
    return String(s == null ? '' : s).replace(/</g, '&lt;');
  }

  async load() {
    try {
      const res = await fetch('/api/dashboard');
      const data = await res.json();
      if (data.status !== 'success') throw new Error(data.detail || '加载失败');
      this.render(data.data);
    } catch (e) {
      const c = document.getElementById('dsh-cards');
      if (c) c.innerHTML = `<div class="dsh-empty">加载失败：${this.esc(e.message)}</div>`;
    }
  }

  render(d) {
    const at = document.getElementById('dsh-time');
    if (at) at.textContent = `更新于 ${d.generated_at}`;

    const cards = document.getElementById('dsh-cards');
    cards.innerHTML = `
      <div class="dsh-card"><div class="v">${d.library.articles}</div><div class="k">文章总数</div></div>
      <div class="dsh-card"><div class="v">${d.library.favorites}</div><div class="k">收藏佳作</div></div>
      <div class="dsh-card"><div class="v">${(d.library.words / 10000).toFixed(1)}<small> 万字</small></div><div class="k">累计创作字数</div></div>
      <div class="dsh-card"><div class="v">${d.batch.batches}</div><div class="k">批量任务（${d.batch.completed} 篇成功）</div></div>
      <div class="dsh-card"><div class="v">${d.scheduler.enabled}<small> / ${d.scheduler.total}</small></div><div class="k">启用中定时任务</div></div>
      <div class="dsh-card"><div class="v">${d.publish.ok}<small> / ${d.publish.total}</small></div><div class="k">自动发布成功</div></div>`;

    const maxC = Math.max(1, ...d.library.by_day.map((x) => x.count));
    document.getElementById('dsh-bars').innerHTML = d.library.by_day
      .map(
        (x) => `<div class="bar-row"><span class="d">${x.day}</span>
        <div class="bar"><i style="width:${(x.count * 100) / maxC}%"></i></div>
        <span class="n">${x.count}</span></div>`
      )
      .join('');

    const q = document.getElementById('dsh-quality');
    if (!d.batch.items) {
      q.innerHTML = '<div style="padding:24px;text-align:center;color:#8a94a6;font-size:13px">暂无批量生成数据，去「批量生成」跑第一批试试</div>';
      return;
    }
    const br = d.batch.success_rate;
    const qcol = br >= 80 ? '#27ae60' : br >= 50 ? '#e67e22' : '#c0392b';
    q.innerHTML = `
      <div style="display:flex;gap:24px;align-items:center;flex-wrap:wrap">
        <div>
          <div class="donut" style="background:conic-gradient(${qcol} ${br * 3.6}deg, #eef1f5 0)"><b>${br}%</b></div>
          <div style="text-align:center;font-size:12px;color:#8a94a6">批量生成成功率</div>
        </div>
        <div style="flex:1;min-width:180px">
          <div class="bar-row"><span class="d" style="width:auto">批量完成</span><span class="n" style="width:auto">${d.batch.completed} / ${d.batch.items}</span></div>
          <div class="bar-row"><span class="d" style="width:auto">定时任务正常</span><span class="n" style="width:auto">${d.scheduler.last_ok} / ${d.scheduler.total}</span></div>
          <div class="bar-row"><span class="d" style="width:auto">发布成功率</span><span class="n" style="width:auto">${d.publish.total ? Math.round((d.publish.ok * 100) / d.publish.total) + '%' : '暂无数据'}</span></div>
        </div>
      </div>`;

    const s = document.getElementById('dsh-sched');
    const una = d.unattended || { recent: [] };
    const unaRows = (una.recent || [])
      .map(
        (t) => `<tr><td><span class="pill n">无人值守</span> ${this.esc(t.name)}</td>
        <td>每天 ${this.esc(t.gen_time)}${t.publish ? ' / ' + this.esc(t.publish_time) : ''} 发布</td>
        <td><span class="pill ${(t.status || '').includes('失败') ? 'r' : t.status ? 'g' : 'n'}">${this.esc(t.status || '待运行')}</span></td>
        <td style="color:#8a94a6">${this.esc(t.last_run || '')}</td></tr>`
      )
      .join('');
    s.innerHTML =
      d.scheduler.recent.length || una.recent.length
        ? `<table class="dsh-table">${unaRows}${d.scheduler.recent
            .map(
              (t) => `<tr><td><span class="pill n">定时</span> ${this.esc(t.name)}</td>
        <td>${this.esc(t.schedule_type)}</td>
        <td><span class="pill ${(t.last_status || '').toLowerCase().includes('fail') || (t.last_status || '').toLowerCase().includes('error') ? 'r' : t.last_status ? 'g' : 'n'}">${this.esc(t.last_status || '未运行')}</span></td>
        <td style="color:#8a94a6">${this.esc((t.last_run || '').slice(5, 16))}</td></tr>`
            )
            .join('')}</table>`
        : '<div class="dsh-empty">还没有任务 — 去「无人值守任务中心」创建一个</div>';

    const ll = document.getElementById('dsh-llm');
    const lm = d.llm || {};
    const fmtT = (x) => (x >= 10000 ? (x / 10000).toFixed(1) + ' 万' : x);
    const fmtC = (x) => '$' + (x || 0).toFixed(4);
    if (ll) {
      ll.innerHTML = `
        <table class="dsh-table">
          <tr><th></th><th>Tokens</th><th>费用(估)</th></tr>
          <tr><td>今日</td><td>${fmtT((lm.today || {}).total_tokens || 0)}</td><td>${fmtC((lm.today || {}).cost_usd)}</td></tr>
          <tr><td>近 7 天</td><td>${fmtT(((lm.week || {}).prompt_tokens || 0) + ((lm.week || {}).completion_tokens || 0))}</td><td>${fmtC((lm.week || {}).cost_usd)}</td></tr>
          <tr><td>近 30 天</td><td>${fmtT(((lm.month || {}).prompt_tokens || 0) + ((lm.month || {}).completion_tokens || 0))}</td><td>${fmtC((lm.month || {}).cost_usd)}</td></tr>
        </table>
        <div class="dsh-empty">含文章生成 / 选题 / 粘贴包等全部 AI 调用；费用按模型单价估算</div>`;
    }

    const p = document.getElementById('dsh-pub');
    p.innerHTML = d.publish.recent.length
      ? `<table class="dsh-table">${d.publish.recent
          .reverse()
          .map(
            (r) => `<tr><td>${this.esc(r.platform)}</td>
        <td><span class="pill ${r.ok ? 'g' : 'r'}">${r.ok ? '成功' : '失败'}</span></td>
        <td>${this.esc(r.title || '')}</td>
        <td style="color:#8a94a6">${this.esc((r.at || '').slice(5, 16))}</td></tr>`
          )
          .join('')}</table>`
      : '<div class="dsh-empty">还没有发布记录 — 去「发布助手」试试自动发布</div>';
  }
}

window.DashboardManager = DashboardManager;
