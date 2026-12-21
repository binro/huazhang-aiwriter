/* 用户反馈窗口：侧栏入口 + 对话框（类型/联系方式/内容） */
(function () {
  'use strict';

  function ensureUI() {
    if (document.getElementById('fbBtn')) return;
    // 侧栏底部加反馈入口
    const sidebar = document.querySelector('.sidebar, #sidebar, nav');
    const btn = document.createElement('div');
    btn.id = 'fbBtn';
    btn.innerHTML = '💬 意见反馈';
    btn.style.cssText = 'padding:10px 20px;font-size:13px;color:#86909c;cursor:pointer;user-select:none';
    btn.addEventListener('mouseenter', () => (btn.style.color = '#1a73e8'));
    btn.addEventListener('mouseleave', () => (btn.style.color = '#86909c'));
    (sidebar || document.body).appendChild(btn);

    const css = `
    #fbOverlay{position:fixed;inset:0;background:rgba(15,23,42,.5);z-index:95000;display:flex;align-items:center;justify-content:center}
    #fbOverlay .box{background:#fff;border-radius:12px;padding:24px;width:460px;max-width:92vw;box-shadow:0 16px 50px rgba(0,0,0,.25)}
    #fbOverlay h3{margin:0 0 14px;font-size:16px;color:#1d2129}
    #fbOverlay select,#fbOverlay input,#fbOverlay textarea{width:100%;padding:9px 12px;border:1px solid #e5e6eb;border-radius:8px;font-size:13px;box-sizing:border-box;margin-bottom:10px;font-family:inherit}
    #fbOverlay textarea{height:110px;resize:vertical}
    #fbOverlay .row{display:flex;gap:10px}
    #fbOverlay .row>*{flex:1}
    #fbOverlay .btns{display:flex;gap:10px;justify-content:flex-end}
    #fbOverlay button.b{padding:8px 20px;border:none;border-radius:8px;cursor:pointer;font-size:13px}
    #fbOverlay .send{background:#1a73e8;color:#fff}
    #fbOverlay .cancel{background:#f2f3f5;color:#4e5969}
    #fbOverlay .msg{font-size:13px;min-height:16px;margin-bottom:8px}
    #fbOverlay .msg.ok{color:#0a7d34}.msg.err{color:#d5304f}
    `;
    const st = document.createElement('style');
    st.textContent = css;
    document.head.appendChild(st);

    const ov = document.createElement('div');
    ov.id = 'fbOverlay';
    ov.style.display = 'none';
    ov.innerHTML = `
      <div class="box">
        <h3>💬 意见反馈</h3>
        <div class="msg" id="fbMsg"></div>
        <div class="row">
          <select id="fbType"><option>BUG 反馈</option><option>功能建议</option><option>使用咨询</option><option>其他</option></select>
          <input id="fbContact" placeholder="联系方式（选填：微信/邮箱/手机）">
        </div>
        <textarea id="fbContent" placeholder="请描述您遇到的问题或建议（使用自动诊断时，最近日志与系统信息会一并提交，便于我们定位问题）"></textarea>
        <div class="btns">
          <button class="b cancel" id="fbCancel">取消</button>
          <button class="b send" id="fbSend">提交反馈</button>
        </div>
      </div>`;
    document.body.appendChild(ov);

    btn.addEventListener('click', () => (ov.style.display = 'flex'));
    document.getElementById('fbCancel').addEventListener('click', () => (ov.style.display = 'none'));
    ov.addEventListener('click', (e) => { if (e.target === ov) ov.style.display = 'none'; });
    document.getElementById('fbSend').addEventListener('click', async () => {
      const msgEl = document.getElementById('fbMsg');
      const send = document.getElementById('fbSend');
      const content = document.getElementById('fbContent').value.trim();
      if (!content) { msgEl.className = 'msg err'; msgEl.textContent = '请填写反馈内容'; return; }
      send.disabled = true; send.textContent = '提交中…';
      msgEl.className = 'msg'; msgEl.textContent = '';
      try {
        const r = await fetch('/api/feedback/proxy', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            type: document.getElementById('fbType').value,
            contact: document.getElementById('fbContact').value.trim(),
            content,
          }),
        });
        const d = await r.json();
        if (d.status === 'success') {
          msgEl.className = 'msg ok';
          msgEl.textContent = '✓ ' + (d.msg || '反馈已提交');
          setTimeout(() => { ov.style.display = 'none'; document.getElementById('fbContent').value = ''; }, 1800);
        } else {
          msgEl.className = 'msg err'; msgEl.textContent = d.detail || '提交失败';
        }
      } catch (e) {
        msgEl.className = 'msg err'; msgEl.textContent = '网络异常: ' + e;
      }
      send.disabled = false; send.textContent = '提交反馈';
    });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', ensureUI);
  else ensureUI();
})();
