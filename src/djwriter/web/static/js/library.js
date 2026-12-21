/**
 * 素材文库视图（M1）— 事件委托版
 * 文章全文检索 / 收藏夹 / 分类 / 素材 CRUD
 * 交互全部走 document 级委托，避免绑定时机问题；初始化失败会在界面直接显示错误。
 */
class LibraryManager {
  initTabs() {
    document.querySelectorAll('[data-libtab]').forEach((btn) => {
      btn.addEventListener('click', () => {
        document.querySelectorAll('[data-libtab]').forEach((b) => b.classList.remove('active'));
        btn.classList.add('active');
        const showArticles = btn.dataset.libtab === 'articles';
        const a = document.getElementById('lib-tab-articles');
        const m = document.getElementById('lib-tab-materials');
        if (a) a.style.display = showArticles ? 'block' : 'none';
        if (m) m.style.display = showArticles ? 'none' : 'block';
      });
    });
  }

  copyMaterial(id, btn) {
    const list = this._materials || [];
    const mat = list.find((x) => String(x.id) === String(id));
    if (!mat) return;
    navigator.clipboard
      .writeText((mat.title ? mat.title + '\n' : '') + (mat.content || ''))
      .then(() => {
        if (window.app && window.app.showNotification) window.app.showNotification('素材已复制到剪贴板', 'success');
        if (btn) {
          const old = btn.textContent;
          btn.textContent = '已复制';
          setTimeout(() => (btn.textContent = old), 1200);
        }
      });
  }

  constructor() {
    this.tab = 'favorites';
    this.q = '';
    this.category = '';
    try {
      this.initTabs();
      this.init();
    } catch (err) {
      const box = document.getElementById('lib-articles');
      if (box) box.innerHTML = '<div class="lib-empty">素材文库初始化失败：' + err.message + '</div>';
      if (window.console && console.error) console.error('[LibraryManager]', err);
    }
  }

  init() {
    document.addEventListener('click', (e) => this.onClick(e));
    document.addEventListener('change', (e) => this.onChange(e));
    document.addEventListener('keydown', (e) => {
      if (e.target && e.target.id === 'lib-q' && e.key === 'Enter') {
        this.q = e.target.value.trim();
        this.loadArticles();
      }
    });
    this.selectedFolder = '';
    this.folders = [];
    this.loadArticles();
    this.loadCategories();
    this.loadFolders();
    this.loadMaterials();
  }

  onClick(e) {
    const t = e.target.closest('button, a');
    if (!t) return;
    if (t.id === 'lib-search-btn') {
      this.q = (document.getElementById('lib-q') || {}).value || '';
      this.q = this.q.trim();
      this.loadArticles();
    } else if (t.id === 'lib-tab-all') {
      this.setTab('all');
    } else if (t.id === 'lib-tab-fav') {
      this.setTab('favorites');
    } else if (t.id === 'lib-reindex') {
      fetch('/api/library/reindex', { method: 'POST' })
        .then(() => this.loadCategories())
        .then(() => this.loadArticles());
    } else if (t.id === 'mat-add') {
      this.addMaterial();
    } else if (t.classList.contains('lib-star') && t.dataset.path) {
      const fav = t.classList.contains('off');
      fetch('/api/library/favorite', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ path: t.dataset.path, favorite: fav }),
      }).then(() => {
        this.loadCategories();
        this.loadArticles();
      });
    } else if (t.dataset.preview) {
      location.href = '/api/articles/preview?path=' + encodeURIComponent(t.dataset.preview);
    } else if (t.dataset.edit) {
      location.href = '/editor?path=' + encodeURIComponent(t.dataset.edit);
    } else if (t.dataset.delart) {
      if (confirm('确定删除这篇文章？（文件与记录一并删除，不可恢复）')) {
        fetch('/api/library/article', {
          method: 'DELETE',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ path: t.dataset.delart }),
        }).then(() => {
          this.loadCategories();
          this.loadArticles();
        });
      }
    } else if (t.id === 'folder-add') {
      const inp = document.getElementById('folder-new-name');
      const name = (inp.value || '').trim();
      if (!name) { alert('请输入文件夹名'); return; }
      fetch('/api/library/folders', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name }),
      }).then(() => { inp.value = ''; this.loadFolders(); });
    } else if (t.classList && t.classList.contains('folder-chip') && t.dataset.name !== undefined) {
      this.selectedFolder = t.dataset.name || '';
      document.getElementById('lib-cat').value = this.selectedFolder;
      this.loadArticles();
      this.renderFolderChips();
    } else if (t.dataset.del) {
      if (t.dataset.copy) {
        this.copyMaterial(t.dataset.copy, t);
        return;
      }
      fetch('/api/library/materials/' + t.dataset.del, { method: 'DELETE' }).then(() =>
        this.loadMaterials()
      );
    }
  }

  onChange(e) {
    const t = e.target;
    if (t.id === 'lib-cat') {
      this.category = t.value;
      this.loadArticles();
    } else if (t.id === 'folder-upload') {
      const files = t.files || [];
      if (!files.length) return;
      const cat = this.selectedFolder || '未分类';
      const fdAll = [];
      for (const f of files) {
        const fd = new FormData();
        fd.append('file', f);
        fd.append('category', cat);
        fdAll.push(fetch('/api/library/upload', { method: 'POST', body: fd }));
      }
      Promise.all(fdAll).then(() => {
        alert('已上传 ' + files.length + ' 个素材到「' + cat + '」');
        this.loadCategories();
        this.loadArticles();
      });
    } else if (t.classList && t.classList.contains('lib-cat-sel') && t.dataset.path) {
      fetch('/api/library/category', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ path: t.dataset.path, category: t.value }),
      }).then(() => this.loadCategories());
    }
  }

  setTab(tab) {
    this.tab = tab;
    const all = document.getElementById('lib-tab-all');
    const fav = document.getElementById('lib-tab-fav');
    if (all) all.classList.toggle('active', tab === 'all');
    if (fav) fav.classList.toggle('active', tab === 'favorites');
    this.loadArticles();
  }

  async loadArticles() {
    const box = document.getElementById('lib-articles');
    if (!box) return;
    const params = new URLSearchParams({ tab: this.tab, q: this.q, category: this.category });
    box.innerHTML = '<div class="lib-empty">加载中…</div>';
    try {
      const res = await fetch(`/api/library/articles?${params}`);
      const data = await res.json();
      const list = data.data || [];
      if (!list.length) {
        box.innerHTML = '<div class="lib-empty">' + (this.tab === 'favorites' ? '暂无收藏文章：切到「全部文章」，点文章旁的 ☆ 即可收藏到此处' : '暂无匹配文章') + '</div>';
        return;
      }
      box.innerHTML = list
        .map(
          (a) => `
        <div class="lib-item">
          <button class="lib-star ${a.favorite ? '' : 'off'}" data-path="${a.path}" title="收藏">${a.favorite ? '★' : '☆'}</button>
          <div style="flex:1">
            <div class="lib-title">${a.title}<span class="lib-badge">${a.format}</span></div>
            <div class="lib-meta">${a.create_time} · ${a.size} · ${a.word_count} 字 · 分类：
              <select class="lib-select lib-cat-sel" data-path="${a.path}" style="padding:2px 6px"></select>
            </div>
          </div>
          <button class="lib-del" data-preview="${a.path}">预览</button>
          <button class="lib-del" data-edit="${a.path}">编辑</button>
          <button class="lib-del" data-delart="${a.path}">删除</button>
        </div>`
        )
        .join('');
      const cats = await (await fetch('/api/library/categories')).json();
      const catList = cats.data || [];
      box.querySelectorAll('.lib-cat-sel').forEach((sel) => {
        const path = sel.dataset.path;
        const cur = list.find((a) => a.path === path);
        const options = catList
          .map((c) => `<option value="${c}" ${cur && cur.category === c ? 'selected' : ''}>${c}</option>`)
          .join('');
        const extra = cur && !catList.includes(cur.category) ? `<option selected>${cur.category}</option>` : '';
        sel.innerHTML = options + extra;
      });
    } catch (e) {
      box.innerHTML = '<div class="lib-empty">加载失败：' + e.message + '</div>';
    }
  }

  async loadFolders() {
    try {
      const res = await fetch('/api/library/folders');
      const data = await res.json();
      this.folders = data.data || [];
      this.renderFolderChips();
    } catch (e) { /* 忽略 */ }
  }

  renderFolderChips() {
    const box = document.getElementById('folder-chips');
    if (!box) return;
    const cur = this.selectedFolder || '';
    const chips = ['<span class="lib-chip folder-chip ' + (cur === '' ? 'active' : '') + '" data-name="">全部</span>']
      .concat(
        (this.folders || []).map(
          (f) =>
            '<span class="lib-chip folder-chip ' + (cur === f ? 'active' : '') + '" data-name="' + f + '" title="双击删除文件夹" ondblclick="window.__libDelFolder(\'' + f + '\')">' + f + '</span>'
        )
      );
    box.innerHTML = chips.join('');
  }

  async loadCategories() {
    try {
      const res = await fetch('/api/library/categories');
      const data = await res.json();
      const sel = document.getElementById('lib-cat');
      if (!sel) return;
      const cur = sel.value;
      sel.innerHTML =
        '<option value="">全部分类</option>' +
        (data.data || []).map((c) => `<option value="${c}">${c}</option>`).join('');
      if (cur) sel.value = cur;
    } catch (e) {
      /* 忽略 */
    }
  }

  async loadMaterials() {
    const box = document.getElementById('mat-list');
    if (!box) return;
    try {
      const res = await fetch('/api/library/materials');
      const data = await res.json();
      const list = data.data || [];
      this._materials = list;
      if (!list.length) {
        box.innerHTML = '<div class="lib-empty">暂无素材，粘贴一段灵感保存试试</div>';
        return;
      }
      box.innerHTML = list
        .map(
          (m) => `
        <div class="lib-item">
          <div style="flex:1">
            <div class="lib-title">${m.title || '未命名素材'}${m.tags ? `<span class="lib-badge">${m.tags}</span>` : ''}</div>
            <div class="lib-snip">${(m.content || '').slice(0, 120)}</div>
            <div class="lib-meta">${m.created_at || ''}</div>
          </div>
          <button class="lib-copy" data-copy="${m.id}" style="border:1px solid #4f6ef7;color:#4f6ef7;background:#fff;border-radius:7px;padding:4px 10px;cursor:pointer;font-size:12px">复制</button>
          <button class="lib-del" data-del="${m.id}">删除</button>
        </div>`
        )
        .join('');
    } catch (e) {
      box.innerHTML = '<div class="lib-empty">加载失败</div>';
    }
  }

  async addMaterial() {
    const title = (document.getElementById('mat-title') || {}).value || '';
    const content = (document.getElementById('mat-content') || {}).value || '';
    const tags = (document.getElementById('mat-tags') || {}).value || '';
    if (!content.trim()) {
      if (window.app) window.app.showNotification('素材内容不能为空', 'error');
      return;
    }
    await fetch('/api/library/materials', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ title: title.trim(), content, tags: tags.trim() }),
    });
    if (document.getElementById('mat-title')) document.getElementById('mat-title').value = '';
    if (document.getElementById('mat-content')) document.getElementById('mat-content').value = '';
    if (document.getElementById('mat-tags')) document.getElementById('mat-tags').value = '';
    this.loadMaterials();
  }
}

window.LibraryManager = LibraryManager;

window.__libDelFolder = function (name) {
  if (!confirm('删除文件夹「' + name + '」？（文章保留，移到未分类）')) return;
  fetch('/api/library/folders', {
    method: 'DELETE',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name }),
  }).then(() => window.libraryManager && window.libraryManager.loadFolders());
};
