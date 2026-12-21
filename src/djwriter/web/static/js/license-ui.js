/* 授权 UI：未激活时全屏激活遮罩；已激活顶部状态标识；反馈入口 */
(function () {
  'use strict';

  function ensureStyles() {
    const css = `
    #licOverlay{position:fixed;inset:0;background:rgba(15,23,42,.92);z-index:99999;display:flex;align-items:center;justify-content:center;backdrop-filter:blur(4px)}
    #licOverlay .box{background:#fff;border-radius:14px;padding:36px 40px;width:420px;max-width:92vw;box-shadow:0 20px 60px rgba(0,0,0,.3)}
    #licOverlay h2{margin:0 0 6px;font-size:20px;color:#1d2129}
    #licOverlay .sub{font-size:13px;color:#86909c;margin-bottom:18px}
    #licOverlay input{width:100%;padding:12px;font-size:16px;letter-spacing:2px;border:2px solid #e5e6eb;border-radius:8px;box-sizing:border-box;text-align:center;font-family:Consolas,monospace}
    #licOverlay input:focus{outline:none;border-color:#1a73e8}
    #licOverlay button{width:100%;margin-top:14px;padding:12px;background:#1a73e8;color:#fff;border:none;border-radius:8px;font-size:15px;cursor:pointer}
    #licOverlay button:disabled{opacity:.6;cursor:wait}
    #licOverlay .msg{margin-top:10px;font-size:13px;min-height:18px}
    #licOverlay .msg.err{color:#d5304f}
    #licOverlay .msg.ok{color:#0a7d34}
    #licOverlay .contact{margin-top:16px;font-size:12px;color:#86909c;line-height:1.7;border-top:1px dashed #e5e6eb;padding-top:12px}
    #licBadge{position:fixed;bottom:12px;right:14px;z-index:9000;font-size:11px;color:#86909c;background:rgba(255,255,255,.85);padding:3px 10px;border-radius:10px;border:1px solid #e5e6eb;cursor:default}
    `;
    const st = document.createElement('style');
    st.textContent = css;
    document.head.appendChild(st);
  }

  function showActivate(msg) {
    ensureStyles();
    if (document.getElementById('licOverlay')) return;
    const div = document.createElement('div');
    div.id = 'licOverlay';
    div.innerHTML = `
      <div class="box">
        <h2>🔑 激活 大鲸华章</h2>
        <div class="sub">请输入 19 位数字密钥（下单后由客服提供，即订单号）</div>
        <input id="licKey" maxlength="19" placeholder="19位数字密钥" inputmode="numeric">
        <button id="licGo">激活</button>
        <div class="msg" id="licMsg">${msg || ''}</div>
        <div class="contact">
          客服支持：淘宝店铺「大鲸华章官方淘宝店」联系客服<br>
          激活绑定当前电脑，换机请联系客服处理
        </div>
      </div>`;
    document.body.appendChild(div);
    const input = document.getElementById('licKey');
    const go = document.getElementById('licGo');
    const msgEl = document.getElementById('licMsg');
    input.focus();
    input.addEventListener('keydown', (e) => { if (e.key === 'Enter') go.click(); });
    go.addEventListener('click', async () => {
      const key = input.value.trim();
      if (!/^\d{19}$/.test(key)) { msgEl.className = 'msg err'; msgEl.textContent = '请输入 19 位数字密钥'; return; }
      go.disabled = true; go.textContent = '验证中…';
      msgEl.className = 'msg'; msgEl.textContent = '';
      try {
        const r = await fetch('/api/license/activate', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ key }),
        });
        const d = await r.json();
        if (d.valid) {
          msgEl.className = 'msg ok';
          msgEl.textContent = '激活成功！正在进入…（有效期至 ' + (d.expire_at || '').slice(0, 10) + '）';
          setTimeout(() => location.reload(), 1500);
        } else {
          msgEl.className = 'msg err';
          msgEl.textContent = d.msg || '激活失败';
          go.disabled = false; go.textContent = '激活';
        }
      } catch (e) {
        msgEl.className = 'msg err';
        msgEl.textContent = '网络异常: ' + e;
        go.disabled = false; go.textContent = '激活';
      }
    });
  }

  function showBadge() {
    /* 授权信息已移至数据看板卡片，全局角标不再显示 */
  }

  function showChecking() {
    ensureStyles();
    if (document.getElementById('licChecking')) return;
    const div = document.createElement('div');
    div.id = 'licChecking';
    div.style.cssText = 'position:fixed;inset:0;background:rgba(15,23,42,.55);z-index:99998;display:flex;align-items:center;justify-content:center;backdrop-filter:blur(2px)';
    div.innerHTML = `
      <div style="background:#fff;border-radius:12px;padding:26px 40px;text-align:center;box-shadow:0 12px 40px rgba(0,0,0,.25)">
        <div style="font-size:15px;font-weight:700;color:#1d2129;margin-bottom:8px">🔐 正在验证授权…</div>
        <div style="font-size:12.5px;color:#86909c">正在确认您的密钥状态，无需重新输入</div>
      </div>`;
    document.body.appendChild(div);
  }

  function hideChecking() {
    const el = document.getElementById('licChecking');
    if (el) el.remove();
  }

  function sleep(ms) { return new Promise((r) => setTimeout(r, ms)); }

  function setHeaderStatus(text, color) {
    const box = document.getElementById('status-indicator');
    if (!box) return;
    const t = box.querySelector('.status-text');
    const d = box.querySelector('.status-dot');
    if (t) t.textContent = text;
    if (d) d.style.background = color;
  }

  async function refreshHeaderStatus() {
    try {
      const info = await (await fetch('/api/license/info')).json();
      if (info.licensed === true) {
        if (info.grace || /宽限|网络异常/.test(info.msg || '')) setHeaderStatus('离线宽限', '#e6a23c');
        else setHeaderStatus('就绪', '#27ae60');
      } else if (info.licensed === 'checking') {
        setHeaderStatus('检查中…', '#86909c');
      } else {
        const msg = info.msg || '';
        setHeaderStatus(/踢|下线|拉黑/.test(msg) ? '已下线' : '未激活', '#d5304f');
      }
    } catch (e) {
      setHeaderStatus('状态未知', '#e6a23c');
    }
  }

  async function boot() {
    // 三态：true=正常 / "checking"=后台验证中（轻遮罩轮询）/ false=弹激活输入框
    for (let i = 0; i < 40; i++) {
      let info;
      try {
        info = await (await fetch('/api/license/info')).json();
      } catch (e) {
        await sleep(2000);
        continue;
      }
      if (info.licensed === true) {
        hideChecking();
        showBadge(info.expire_at);
        await refreshHeaderStatus();
        setInterval(refreshHeaderStatus, 60000);
        return;
      }
      if (info.licensed === 'checking') {
        showChecking();
        setHeaderStatus('检查中…', '#86909c');
        await sleep(1500);
        continue;
      }
      hideChecking();
      await refreshHeaderStatus();
      showActivate(info.msg || '');
      return;
    }
    hideChecking();
    setHeaderStatus('状态未知', '#e6a23c');
    showActivate('授权验证超时，请检查网络后重试');
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
