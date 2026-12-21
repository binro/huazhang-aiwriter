/* 静默升级 UI：检测新版本 → 下载进度 → 重启升级/下次启动 */
(function () {
  'use strict';

  function toast(msg, sticky) {
    const t = document.createElement('div');
    t.style.cssText = 'position:fixed;top:16px;right:16px;z-index:96000;background:#1d2129;color:#fff;padding:12px 18px;border-radius:10px;font-size:13px;box-shadow:0 8px 30px rgba(0,0,0,.3);max-width:340px;line-height:1.6';
    t.innerHTML = msg;
    document.body.appendChild(t);
    if (!sticky) setTimeout(() => t.remove(), 6000);
    return t;
  }

  async function checkOnce(silent) {
    try {
      const r = await (await fetch('/api/update/status')).json();
      if (r.available) {
        showUpgradePrompt(r);
        return r;
      }
      if (!silent) {
        const local = r.current || (document.querySelector('.version-text') || {}).textContent || '';
        toast('当前已是最新版本 ' + (local || r.latest || ''));
      }
      return r;
    } catch (e) { if (!silent) toast('检查更新失败: ' + e); }
  }

  function showUpgradePrompt(info) {
    if (document.getElementById('upOverlay')) return;
    const ov = document.createElement('div');
    ov.id = 'upOverlay';
    ov.style.cssText = 'position:fixed;inset:0;background:rgba(15,23,42,.55);z-index:95500;display:flex;align-items:center;justify-content:center;backdrop-filter:blur(3px)';
    ov.innerHTML = `
      <div style="background:#fff;border-radius:14px;padding:30px 34px;width:440px;max-width:92vw;box-shadow:0 20px 60px rgba(0,0,0,.3)">
        <h3 style="margin:0 0 8px;font-size:18px;color:#1d2129">🎉 发现新版本 v${info.latest || ''}</h3>
        <div style="font-size:13px;color:#4e5969;margin-bottom:16px;white-space:pre-wrap;max-height:120px;overflow-y:auto">${info.changelog || '性能优化与问题修复'}</div>
        <div id="upProg" style="display:none;margin-bottom:14px">
          <div style="height:8px;background:#f2f3f5;border-radius:4px;overflow:hidden"><div id="upBar" style="height:100%;width:0;background:#1a73e8;transition:width .3s"></div></div>
          <div id="upPct" style="font-size:12px;color:#86909c;margin-top:4px">下载中… 0%</div>
        </div>
        <div id="upBtns" style="display:flex;gap:10px">
          <button id="upLater" style="flex:1;padding:10px;background:#f2f3f5;color:#4e5969;border:none;border-radius:8px;cursor:pointer;font-size:13px">下次启动时升级</button>
          <button id="upNow" style="flex:1;padding:10px;background:#1a73e8;color:#fff;border:none;border-radius:8px;cursor:pointer;font-size:13px">立即下载并升级</button>
        </div>
      </div>`;
    document.body.appendChild(ov);

    const prog = document.getElementById('upProg');
    const bar = document.getElementById('upBar');
    const pct = document.getElementById('upPct');
    const btns = document.getElementById('upBtns');

    async function download() {
      btns.style.display = 'none';
      prog.style.display = 'block';
      await fetch('/api/update/download', { method: 'POST' });
      // 轮询进度
      for (;;) {
        const p = await (await fetch('/api/update/progress')).json();
        bar.style.width = (p.progress || 0) + '%';
        pct.textContent = '下载中… ' + (p.progress || 0) + '%';
        if (p.error) { pct.textContent = '下载失败: ' + p.error; return false; }
        if (!p.downloading && p.progress >= 100) { pct.textContent = '下载完成 ✓'; return true; }
        if (!p.downloading && p.progress < 100) { pct.textContent = '下载中断'; return false; }
        await new Promise((r2) => setTimeout(r2, 600));
      }
    }

    async function apply() {
      const r = await (await fetch('/api/update/apply', { method: 'POST' })).json();
      if (r.status === 'upgrading') {
        const pct = document.getElementById('upPct');
        if (pct) pct.textContent = '🚀 正在升级，软件将自动关闭，完成后自动打开新版本，请稍候…';
        return;
      }
      const el = document.getElementById('upMsg') || document.getElementById('upPct');
      if (el) { el.textContent = r.msg || r.error || '升级失败'; el.style.color = '#d5304f'; }
    }

    document.getElementById('upNow').addEventListener('click', async () => {
      const ok = await download();
      if (ok) apply();
    });
    document.getElementById('upLater').addEventListener('click', async () => {
      const ok = await download();
      if (ok) {
        await fetch('/api/update/next-startup', { method: 'POST' });
        ov.remove();
        toast('✓ 已设置：下次启动软件时自动升级');
      }
    });
  }

  // 启动 30 秒后静默检查一次（不弹窗打扰，有新版才提示）
  setTimeout(() => checkOnce(true), 30000);
  // 每 2 小时静默检查
  setInterval(() => checkOnce(true), 2 * 3600 * 1000);
  // 页脚版本号点击入口（批次B遗留项）
  window.DJCheckUpdate = function () { return checkOnce(false); };
})();
