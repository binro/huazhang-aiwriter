/**
 * 批量生成视图（M3）— 事件委托
 * 同话题 N 版并行生成 + 进度 + 择优收藏
 */
class BatchManager {
  constructor() {
    try {
      document.addEventListener('click', (e) => this.onClick(e));
      this.loadBatches();
      this._timer = setInterval(() => this.refreshRunning(), 4000);
    } catch (err) {
      const box = document.getElementById('bat-list');
      if (box) box.innerHTML = '<div class="bat-empty">初始化失败：' + err.message + '</div>';
      if (window.console && console.error) console.error('[BatchManager]', err);
    }
  }

  onClick(e) {
    const t = e.target.closest('button');
    if (!t) return;
    if (t.id === 'bat-create') {
      this.createBatch();
    } else if (t.dataset.batSelect && t.dataset.batBid) {
      this.selectBest(t.dataset.batBid, t.dataset.batSelect, t);
    } else if (t.dataset.batPreview) {
      location.href = '/api/articles/preview?path=' + encodeURIComponent(t.dataset.batPreview);
    } else if (t.dataset.batDel) {
      fetch('/api/batch/' + t.dataset.batDel, { method: 'DELETE' }).then(() => this.loadBatches());
    }
  }

  async createBatch() {
    const topic = (document.getElementById('bat-topic') || {}).value || '';
    const count = (document.getElementById('bat-count') || {}).value || 3;
    const styleSel = Array.from(document.querySelectorAll('#bat-styles input:checked')).map((c) => c.dataset.styleKey);
    if (!styleSel.length) {
      if (window.app) window.app.showNotification('请至少勾选一个文章风格（每风格生成一版）', 'error');
      return;
    }
    if (!topic.trim()) {
      if (window.app) window.app.showNotification('话题不能为空', 'error');
      return;
    }
    try {
      const res = await fetch('/api/batch', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          topic: topic.trim(),
          count: parseInt(count, 10),
          platform: '',
          styles: Array.from(document.querySelectorAll('#bat-styles input:checked')).map((c) => c.dataset.styleKey),
          ai_image: !!(document.getElementById('bat-ai-image') || {}).checked,
          image_count: parseInt((document.getElementById('bat-image-count') || {}).value || '3', 10),
          auto_deai: !!(document.getElementById('bat-auto-deai') || {}).checked,
        }),
      });
      const data = await res.json();
      if (data.status !== 'success') throw new Error(data.detail || '创建失败');
      document.getElementById('bat-topic').value = '';
      if (window.app) window.app.showNotification(`批量任务已启动（${data.count} 版并行）`, 'info');
      this.loadBatches();
    } catch (e) {
      if (window.app) window.app.showNotification('创建失败：' + e.message, 'error');
    }
  }

  async selectBest(bid, itemId, btn) {
    try {
      const res = await fetch(`/api/batch/${bid}/select`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ item_id: parseInt(itemId, 10) }),
      });
      const data = await res.json();
      if (data.status !== 'success') throw new Error(data.detail || '操作失败');
      btn.classList.add('picked');
      btn.textContent = '已入库 ★';
      if (window.app) window.app.showNotification('已收藏到素材文库', 'success');
    } catch (e) {
      if (window.app) window.app.showNotification(e.message, 'error');
    }
  }

  async refreshRunning() {
    if (!document.getElementById('bat-list')) return;
    const hasRunning = this._lastData
      ? this._lastData.some((b) => b.status === 'running')
      : false;
    if (hasRunning || this._needRefresh) {
      await this.loadBatches();
    }
  }


  async renderBatStyles() {
    const box = document.getElementById('bat-styles');
    if (!box) return;
    try {
      const res = await fetch('/api/style-library');
      const data = await res.json();
      const list = [...(data.builtin || []), ...(data.custom || [])];
      box.innerHTML = list
        .map((x, i) => `<label><input type="checkbox" data-style-key="${x.id || x.name}" ${i === 0 ? 'checked' : ''}>${x.name}</label>`)
        .join('');
    } catch (e) {
      box.innerHTML = '<b style="font-size:12.5px;color:#c0392b">风格加载失败</b>';
    }
  }

  async loadBatches() {
    await this.renderBatStyles();
    const box = document.getElementById('bat-list');
    const empty = document.getElementById('bat-empty');
    if (!box) return;
    try {
      const res = await fetch('/api/batch');
      const data = await res.json();
      const list = data.data || [];
      this._lastData = list;
      empty.style.display = list.length ? 'none' : '';
      if (!list.length) {
        box.innerHTML = '';
        return;
      }
      box.innerHTML = list
        .map((b) => {
          const done = b.items.filter((i) => i.status === 'completed').length;
          const failed = b.items.filter((i) => i.status === 'failed').length;
          const running = b.status === 'running';
          const pct = b.items.length ? Math.round(((done + failed) / b.items.length) * 100) : 0;
          const items = b.items
            .map(
              (i) => `
          <div class="bat-item">
            <span class="idx">V${i.idx}</span>
            <span class="bat-status ${i.status}">${{ running: '生成中', completed: '完成', failed: '失败', interrupted: '已中断' }[i.status] || i.status}</span>
            <div style="flex:1">
              <div class="ttl">${i.title || '<span style="color:#a5aebc">—</span>'}</div>
              ${i.error ? `<div class="err">${i.error}</div>` : ''}
            </div>
            <div class="act">
              ${i.article_path ? `<button data-bat-preview="${i.article_path}">预览</button>` : ''}
              ${i.article_path && !i.picked ? `<button data-bat-select="${i.id}" data-bat-bid="${b.id}">择优入库 ★</button>` : ''}
              ${i.picked ? '<button class="picked">已入库 ★</button>' : ''}
            </div>
          </div>`
            )
            .join('');
          return `
        <div class="bat-batch">
          <div class="bat-batch-head">
            <span class="topic">${b.topic}</span>
            <span class="meta">${b.created_at} · ${b.items.length} 版 · 完成 ${done} / 失败 ${failed}</span>
            <div class="bat-progress">
              <div class="bat-bar"><i style="width:${pct}%"></i></div>
              <span>${pct}%</span>
              <span class="bat-status ${b.status}">${{ running: '运行中', finished: '已完成', all_failed: '全部失败', interrupted: '已中断' }[b.status] || b.status}</span>
              ${!running ? `<button class="sch-btn" data-bat-del="${b.id}">删除</button>` : ''}
            </div>
          </div>
          <div class="bat-items">${items}</div>
        </div>`;
        })
        .join('');
    } catch (e) {
      box.innerHTML = '<div class="bat-empty">加载失败：' + e.message + '</div>';
    }
  }
}

window.BatchManager = BatchManager;
