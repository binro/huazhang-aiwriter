/**
 * 定时任务视图（M2）— 事件委托
 */
class SchedulerManager {
  constructor() {
    try {
      document.addEventListener('click', (e) => this.onClick(e));
      document.addEventListener('change', (e) => this.onChange(e));
      this.loadTasks();
    } catch (err) {
      const tb = document.getElementById('sch-tbody');
      if (tb) tb.innerHTML = '<tr><td colspan="7" class="sch-empty">初始化失败：' + err.message + '</td></tr>';
      if (window.console && console.error) console.error('[SchedulerManager]', err);
    }
  }

  onChange(e) {
    const t = e.target;
    if (t.id === 'sch-type') {
      document.getElementById('sch-val-once').style.display = t.value === 'once' ? '' : 'none';
      document.getElementById('sch-val-daily').style.display = t.value === 'daily' ? '' : 'none';
      document.getElementById('sch-val-interval').style.display = t.value === 'interval' ? '' : 'none';
    }
  }

  buildScheduleValue() {
    const type = document.getElementById('sch-type').value;
    if (type === 'once') {
      const v = document.getElementById('sch-val-once').value; // YYYY-MM-DDTHH:MM
      if (!v) throw new Error('请选择一次性任务的执行时间');
      return { type, value: v };
    }
    if (type === 'daily') {
      const v = document.getElementById('sch-val-daily').value; // HH:MM
      if (!v) throw new Error('请选择每天执行的时刻');
      return { type, value: v };
    }
    const v = document.getElementById('sch-val-interval').value;
    if (!v || parseInt(v, 10) < 5) throw new Error('间隔分钟需为不小于 5 的整数');
    return { type, value: String(parseInt(v, 10)) };
  }

  onClick(e) {
    const t = e.target.closest('button');
    if (!t) return;
    if (t.id === 'sch-create') {
      this.createTask();
    } else if (t.dataset.schToggle) {
      fetch('/api/scheduler/tasks/' + t.dataset.schToggle + '/toggle', { method: 'POST' })
        .then(() => this.loadTasks());
    } else if (t.dataset.schRun) {
      fetch('/api/scheduler/tasks/' + t.dataset.schRun + '/run', { method: 'POST' })
        .then(() => {
          if (window.app) window.app.showNotification('已手动触发，生成进行中', 'info');
          this.loadTasks();
        });
    } else if (t.dataset.schDel) {
      fetch('/api/scheduler/tasks/' + t.dataset.schDel, { method: 'DELETE' })
        .then(() => this.loadTasks());
    }
  }

  scheduleText(t) {
    if (t.schedule_type === 'once') return '一次性：' + t.schedule_value.replace('T', ' ');
    if (t.schedule_type === 'daily') return '每天 ' + t.schedule_value;
    return '每 ' + t.schedule_value + ' 分钟';
  }

  async loadTasks() {
    const tb = document.getElementById('sch-tbody');
    const empty = document.getElementById('sch-empty');
    if (!tb) return;
    try {
      const res = await fetch('/api/scheduler/tasks');
      const data = await res.json();
      const list = data.data || [];
      empty.style.display = list.length ? 'none' : '';
      tb.innerHTML = list
        .map(
          (t) => `
        <tr>
          <td><strong>${t.name}</strong><div style="font-size:11px;color:#8a94a6">${t.task_type === 'generate' ? '生成文章' : t.task_type}</div></td>
          <td>${this.scheduleText(t)}</td>
          <td>${t.topic}</td>
          <td>${t.enabled ? t.next_run || '—' : '—'}</td>
          <td class="sch-last">${t.last_status || '从未执行'}${t.last_run ? '<br>' + t.last_run : ''}</td>
          <td><button class="sch-switch ${t.enabled ? 'on' : ''}" data-sch-toggle="${t.id}">${t.enabled ? '启用中' : '已停用'}</button></td>
          <td>
            <button class="sch-btn" data-sch-run="${t.id}">立即执行</button>
            <button class="sch-btn" data-sch-del="${t.id}">删除</button>
          </td>
        </tr>`
        )
        .join('');
    } catch (e) {
      tb.innerHTML = '<tr><td colspan="7" class="sch-empty">加载失败：' + e.message + '</td></tr>';
    }
  }

  async createTask() {
    try {
      const name = document.getElementById('sch-name').value.trim();
      const topic = document.getElementById('sch-topic').value.trim();
      const platform = document.getElementById('sch-platform').value.trim();
      const sch = this.buildScheduleValue();
      const res = await fetch('/api/scheduler/tasks', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name, topic, platform,
          schedule_type: sch.type,
          schedule_value: sch.value,
        }),
      });
      const data = await res.json();
      if (data.status !== 'success') throw new Error(data.detail || '创建失败');
      document.getElementById('sch-name').value = '';
      document.getElementById('sch-topic').value = '';
      if (window.app) window.app.showNotification('定时任务已创建', 'info');
      this.loadTasks();
    } catch (e) {
      if (window.app) window.app.showNotification(e.message, 'error');
      else alert(e.message);
    }
  }
}

window.SchedulerManager = SchedulerManager;
