/* MemoryHub 桌面端 — 渲染逻辑（记忆 / 图谱 / 配置） */
'use strict';

import { Sigma } from 'sigma';
import Graph from 'graphology';
import forceAtlas2 from 'graphology-layout-forceatlas2';

const api = window.memoryhub;

// 当前记忆上下文（由文件树点击绑定，输入框留空时使用）
let ctx = { user: '', project: '' };

function setContext(user, project) {
  if (user) ctx.user = user;
  if (project) ctx.project = project;
  if (user && !$('mem-user').value) $('mem-user').value = user;
  if (project && !$('mem-project').value) $('mem-project').value = project;
  if (user && !$('graph-user').value) $('graph-user').value = user;
  if (project && !$('graph-project').value) $('graph-project').value = project;
}

// ---------- 记忆文件树 ----------
const FILE_TYPE_LABEL = { episode: '会话', profile: '画像', fact: '事实', case: '案例', skill: '技能', knowledge: '知识', foresight: '前瞻', other: '文件' };

function renderTree() {
  const el = $('file-tree');
  el.innerHTML = '加载中…';
  api.listMemoryTree().then((tree) => {
    if (!tree.apps.length) { el.innerHTML = '<div class="tree-row">（记忆库为空，写入对话后自动生成）</div>'; return; }
    el.innerHTML = '';
    for (const app of tree.apps) {
      const appDet = document.createElement('details');
      appDet.open = app.name === 'memoryhub';
      appDet.innerHTML = `<summary><span class="tree-badge tb-app">${esc(app.name)}</span></summary>`;
      const appBody = document.createElement('div');
      for (const proj of app.projects) {
        const projDet = document.createElement('details');
        projDet.innerHTML = `<summary><span class="tree-badge tb-proj">${esc(proj.name)}</span></summary>`;
        const projBody = document.createElement('div');
        projBody.appendChild(renderUserGroup(proj.users, app.name, proj.name));
        projBody.appendChild(renderAgentGroup(proj.agents, app.name, proj.name));
        if (proj.knowledge.length) {
          const kDet = document.createElement('details');
          kDet.innerHTML = `<summary>📚 知识</summary>`;
          const kBody = document.createElement('div');
          for (const f of proj.knowledge) kBody.appendChild(renderFileRow(f));
          kDet.appendChild(kBody);
          projBody.appendChild(kDet);
        }
        projDet.appendChild(projBody);
        appBody.appendChild(projDet);
      }
      appDet.appendChild(appBody);
      el.appendChild(appDet);
    }
  }).catch((e) => { el.innerHTML = `<div class="tree-row">加载失败：${esc(String(e))}</div>`; });
}

function renderUserGroup(users, app, proj) {
  const wrap = document.createElement('div');
  for (const u of users) {
    const uDet = document.createElement('details');
    uDet.innerHTML = `<summary><span class="tree-badge tb-user">👤 ${esc(u.name)}</span></summary>`;
    const uBody = document.createElement('div');
    const grouped = groupFiles(u.files);
    for (const [type, files] of Object.entries(grouped)) {
      const gDet = document.createElement('details');
      gDet.innerHTML = `<summary>${FILE_TYPE_LABEL[type] || type} (${files.length})</summary>`;
      const gBody = document.createElement('div');
      for (const f of files) gBody.appendChild(renderFileRow(f));
      gDet.appendChild(gBody);
      uBody.appendChild(gDet);
    }
    uDet.appendChild(uBody);
    // 点击用户 → 绑定上下文并加载记忆
    uDet.querySelector('summary').addEventListener('click', () => {
      setContext(u.name, proj);
      loadMemories();
    });
    wrap.appendChild(uDet);
  }
  return wrap;
}

function renderAgentGroup(agents, app, proj) {
  const wrap = document.createElement('div');
  for (const a of agents) {
    const aDet = document.createElement('details');
    aDet.innerHTML = `<summary><span class="tree-badge tb-user">🤖 ${esc(a.name)}</span></summary>`;
    const aBody = document.createElement('div');
    for (const f of a.files) aBody.appendChild(renderFileRow(f));
    aDet.appendChild(aBody);
    wrap.appendChild(aDet);
  }
  return wrap;
}

function groupFiles(files) {
  const g = {};
  for (const f of files) { (g[f.type] = g[f.type] || []).push(f); }
  return g;
}

function renderFileRow(f) {
  const row = document.createElement('div');
  row.className = 'tree-row file';
  row.innerHTML = `<span class="tree-badge tb-${f.type}">${FILE_TYPE_LABEL[f.type] || '文件'}</span> ${esc(f.label)}`;
  row.title = f.path;
  row.addEventListener('click', async () => {
    document.querySelectorAll('.tree-row.file').forEach((r) => r.classList.remove('active'));
    row.classList.add('active');
    setContext(f.user, f.project);
    try {
      const md = await api.readMemoryFile(f.path);
      showFileContent(f, md);
    } catch (e) {
      showFileContent(f, `加载失败：${esc(String(e))}`);
    }
  });
  return row;
}

// 简易 Markdown 渲染：剥离 frontmatter，展示标题与正文
function renderMarkdown(md) {
  let text = String(md || '');
  const fm = text.match(/^---\r?\n([\s\S]*?)\r?\n---\r?\n?/);
  let meta = [];
  if (fm) { meta = fm[1].split('\n').filter((l) => l.includes(':')); text = text.slice(fm[0].length); }
  const lines = text.split('\n');
  const title = lines.find((l) => /^#\s+/.test(l)) || '记忆文件';
  const body = lines.filter((l) => !/^#\s+/.test(l)).slice(0, 60).join('\n');
  return { title: title.replace(/^#\s+/, ''), meta, body };
}

function showFileContent(f, md) {
  const { title, meta, body } = renderMarkdown(md);
  const list = $('memory-list');
  list.innerHTML = '';
  const card = document.createElement('div');
  card.className = 'card file-view';
  card.innerHTML = `
    <div class="head"><span class="title">📄 ${esc(title)}</span><span class="time">${esc(f.type)} · ${esc(f.project)}</span></div>
    ${meta.map((m) => `<div class="body" style="color:var(--dim)">${esc(m)}</div>`).join('')}
    <div class="body" style="margin-top:8px;white-space:pre-wrap">${esc(body)}</div>`;
  list.appendChild(card);
}

// ---------- 通用 ----------
function $(id) { return document.getElementById(id); }

async function checkStatus() {
  const el = $('service-status');
  try {
    const r = await api.apiGet('/health');
    const h = r.body;
    if (h.status === 'ok') {
      const caps = Object.entries(h.capabilities || {})
        .filter(([, v]) => v).map(([k]) => k).join(', ');
      el.textContent = `● 服务运行中（${caps}）`;
      el.className = 'status ok';
    } else {
      el.textContent = '● 服务异常';
      el.className = 'status err';
    }
  } catch (e) {
    el.textContent = '● 服务未启动';
    el.className = 'status err';
  }
}

// ---------- Tab 切换 ----------
document.querySelectorAll('.tab').forEach((btn) => {
  btn.addEventListener('click', () => {
    document.querySelectorAll('.tab').forEach((b) => b.classList.remove('active'));
    document.querySelectorAll('.panel').forEach((p) => p.classList.remove('active'));
    btn.classList.add('active');
    $('tab-' + btn.dataset.tab).classList.add('active');
    if (btn.dataset.tab === 'graph') loadGraph();
    if (btn.dataset.tab === 'memory') loadMemories();
  });
});

// ---------- 记忆页 ----------
async function loadMemories() {
  const user = $('mem-user').value.trim() || ctx.user;
  const project = $('mem-project').value.trim() || ctx.project || 'default';
  const list = $('memory-list');
  list.innerHTML = '<div class="card">加载中…</div>';
  try {
    const body = {
      user_id: user || undefined,
      app_id: 'memoryhub',
      project_id: project,
      memory_type: 'episode',
      page_size: 30,
      sort_order: 'desc',
    };
    const r = await api.apiPost('/api/v2/memory/get', body);
    const eps = (r.body.data && r.body.data.episodes) || [];
    if (!eps.length) { list.innerHTML = '<div class="card">该项目暂无记忆。写入对话后自动整理生成。</div>'; return; }
    list.innerHTML = '';
    for (const ep of eps) {
      const card = document.createElement('div');
      card.className = 'card';
      card.innerHTML = `
        <div class="head">
          <span class="title">${esc(ep.subject || '会话')}</span>
          <span class="time">${esc((ep.timestamp || '').slice(0, 10))}</span>
        </div>
        <div class="body">${esc(ep.summary || ep.episode || '')}</div>
        <div class="facts">${(ep.atomic_facts || []).map((f) => `<span class="fact-tag">${esc(f.content || '')}</span>`).join('')}</div>`;
      list.appendChild(card);
    }
  } catch (e) {
    list.innerHTML = `<div class="card">加载失败：${esc(String(e))}</div>`;
  }
}

async function searchMemories() {
  const user = $('mem-user').value.trim() || ctx.user;
  const project = $('mem-project').value.trim() || ctx.project || 'default';
  const query = $('mem-query').value.trim();
  if (!query) return loadMemories();
  const list = $('memory-list');
  list.innerHTML = '<div class="card">搜索中…</div>';
  try {
    const r = await api.apiPost('/api/v2/memory/search', {
      user_id: user || undefined,
      app_id: 'memoryhub',
      project_id: project,
      query,
      method: 'auto',
      top_k: 10,
      include_profile: true,
    });
    const eps = (r.body.data && r.body.data.episodes) || [];
    if (!eps.length) { list.innerHTML = '<div class="card">没有匹配的记忆。</div>'; return; }
    list.innerHTML = '';
    for (const ep of eps) {
      const card = document.createElement('div');
      card.className = 'card';
      card.innerHTML = `
        <div class="head"><span class="title">${esc(ep.subject || '会话')}</span>
        <span class="time">score ${(ep.score ?? 0).toFixed(2)}</span></div>
        <div class="body">${esc(ep.summary || ep.episode || '')}</div>`;
      list.appendChild(card);
    }
  } catch (e) {
    list.innerHTML = `<div class="card">搜索失败：${esc(String(e))}</div>`;
  }
}

// ---------- 图谱页（sigma.js 神经元科技风） ----------
let activeFilter = 'all';
let activeProject = 'all';

const TYPE_LABEL = { episode: '会话', topic: '主题', trait: '画像', fact: '事实' };
const EDGE_COLOR = '#4a5a75';

async function loadGraph() {
  const user = $('graph-user').value.trim() || ctx.user;
  const project = $('graph-project').value.trim() || 'all';  // 默认展示所有项目
  try {
    const g = await api.loadGraph({ user: user || undefined, project });
    graphData = g;
    renderStats(g);
    renderFilters(g);
    renderProjects(g);
    drawGraph(g);
  } catch (e) {
    $('graph-canvas').innerHTML = `<div style="padding:20px;color:#f85149">图谱加载失败：${esc(String(e))}<br/>请确认记忆服务已启动且项目有记忆。</div>`;
  }
}

function renderStats(g) {
  const counts = { episode: 0, fact: 0, trait: 0, topic: 0 };
  for (const n of g.nodes || []) { if (counts[n.type] !== undefined) counts[n.type]++; }
  const el = $('graph-stats');
  el.innerHTML = [
    `<div class="stat"><span class="num" style="color:#58a6ff">${counts.episode}</span>会话</div>`,
    `<div class="stat"><span class="num" style="color:#e3b341">${counts.fact}</span>事实</div>`,
    `<div class="stat"><span class="num" style="color:#bc8cff">${counts.trait}</span>画像特质</div>`,
    `<div class="stat"><span class="num" style="color:#3fb950">${counts.topic}</span>主题</div>`,
    `<div class="stat"><span class="num" style="color:#8b949e">${(g.edges || []).length}</span>连接</div>`,
    `<div class="stat"><span class="num" style="color:#d29922">${(g.meta && g.meta.project_count) || 0}</span>项目</div>`,
  ].join('');
}

function renderProjects(g) {
  const el = $('graph-projects');
  const projects = [...new Set((g.nodes || []).map((n) => n.project).filter(Boolean))];
  const btns = [{ t: 'all', label: '🌐 全部项目' }, ...projects.map((p) => ({ t: p, label: `📁 ${p}` }))];
  el.innerHTML = btns.map((b) => `<button class="pbtn ${b.t === activeProject ? 'active' : ''}" data-project="${esc(b.t)}">${b.label}</button>`).join('');
  el.querySelectorAll('.pbtn').forEach((b) => b.addEventListener('click', () => {
    activeProject = b.dataset.project;
    el.querySelectorAll('.pbtn').forEach((x) => x.classList.toggle('active', x === b));
    drawGraph(graphData);
  }));
}

function renderFilters(g) {
  const el = $('graph-filters');
  const types = [...new Set((g.nodes || []).map((n) => n.type))].filter((t) => TYPE_LABEL[t]);
  const btns = [{ t: 'all', label: '全部类型' }, ...types.map((t) => ({ t, label: TYPE_LABEL[t] }))];
  el.innerHTML = btns.map((b) => `<button class="fbtn ${b.t === activeFilter ? 'active' : ''}" data-type="${b.t}">${b.label}</button>`).join('');
  el.querySelectorAll('.fbtn').forEach((b) => b.addEventListener('click', () => {
    activeFilter = b.dataset.type;
    el.querySelectorAll('.fbtn').forEach((x) => x.classList.toggle('active', x === b));
    drawGraph(graphData);
  }));
}

let sigmaInstance = null;
let graphData = null;
let selectedNode = null;
let neighborEdgeSet = new Set();

// 小实心球样式（脑神经风：冷色统一，尺寸区分类型，不做大色球）
const NODE_STYLE = {
  episode: { size: 5.5, color: '#7fd4ff' },
  fact:    { size: 3.5, color: '#5ab0e8' },
  trait:   { size: 4.5, color: '#9be8ff' },
  topic:   { size: 3,   color: '#4a9dd8' },
  default: { size: 3.5, color: '#5ab0e8' },
};

function drawGraph(g) {
  const container = $('graph-canvas');
  container.innerHTML = '';
  selectedNode = null;
  const graph = new Graph();
  for (const n of g.nodes || []) {
    if (activeFilter !== 'all' && n.type !== activeFilter) continue;
    if (activeProject !== 'all' && n.project !== activeProject) continue;
    const st = NODE_STYLE[n.type] || NODE_STYLE.default;
    graph.addNode(n.id, {
      label: n.label,
      size: st.size,
      color: st.color,
      borderColor: '#e6f7ff',
      borderSize: 0.5,
      // 注意：sigma 的 `type` 属性是渲染程序选择器，不能放自定义类型
      kind: n.type,
      project: n.project,
      // sigma 要求节点有数值 x/y：先给随机初值，再用力导向布局计算
      x: Math.random() * 200 - 100,
      y: Math.random() * 200 - 100,
    });
  }
  for (const e of g.edges || []) {
    if (!graph.hasNode(e.from) || !graph.hasNode(e.to)) continue;
    graph.addEdge(e.from, e.to, { size: Math.min((e.value || 1) * 0.8, 2.5), color: EDGE_COLOR });
  }
  // 力导向布局（graphology-layout-forceatlas2）：计算节点坐标形成"脑神经"簇
  try {
    forceAtlas2.assign(graph, { iterations: 150, settings: forceAtlas2.inferSettings(graph) });
  } catch (_) { /* 空图或布局失败时使用随机初值 */ }
  if (sigmaInstance) { sigmaInstance.kill(); sigmaInstance = null; }
  if (graph.order === 0) {
    container.innerHTML = '<div style="padding:20px;color:var(--dim)">当前过滤无节点，试试「全部」。</div>';
    return;
  }
  sigmaInstance = new Sigma(graph, container, {
    renderer: 'canvas',
    labelRenderedSizeThreshold: 0,
    defaultNodeColor: '#5ab0e8',
    defaultEdgeColor: EDGE_COLOR,
    enableEdgeRendering: true,
    hideEdgesOnMove: false,
    inertiaDuration: 250,
    minCameraRatio: 0.1,
    maxCameraRatio: 6,
  });

  // 标签画在实心球正下方（覆写 sigma 默认 label 渲染）
  const renderer = sigmaInstance.getRenderers()[0];
  renderer.drawNodeLabels = (ctx, data) => {
    if (!data || !data.label) return;
    const pos = sigmaInstance.graphToViewport(data);
    if (!pos) return;
    ctx.save();
    ctx.font = '10px "Segoe UI", "Microsoft YaHei", sans-serif';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'top';
    ctx.fillStyle = '#9db2c4';
    ctx.fillText(data.label, pos.x, pos.y + (data.size || 4) + 4);
    ctx.restore();
  };

  const sg = sigmaInstance.getGraph();
  // 记录基础样式供高亮还原
  sg.forEachNode((id, attrs) => { attrs._baseSize = attrs.size; attrs._baseColor = attrs.color; });
  neighborEdgeSet = new Set();
  sg.forEachEdge((id, attrs, src, dst) => { neighborEdgeSet.add(`${src}||${dst}`); neighborEdgeSet.add(`${dst}||${src}`); attrs._baseColor = attrs.color; attrs._baseSize = attrs.size; });

  // 点击球 → 高亮它所链接的所有球（关系网），再次点击取消
  sigmaInstance.on('clickNode', ({ node }) => {
    selectedNode = selectedNode === node ? null : node;
    applySelection();
  });
  sigmaInstance.on('clickStage', () => {
    if (selectedNode) { selectedNode = null; applySelection(); }
  });
}

function applySelection() {
  const g = sigmaInstance.getGraph();
  if (!selectedNode) {
    // 恢复默认
    g.forEachNode((id, attrs) => g.mergeNodeAttributes(id, { size: attrs._baseSize, color: attrs._baseColor, borderSize: 0.5 }));
    g.forEachEdge((id, attrs) => g.mergeEdgeAttributes(id, { color: attrs._baseColor || EDGE_COLOR, size: attrs._baseSize }));
    sigmaInstance.refresh();
    return;
  }
  g.forEachNode((id, attrs) => {
    const neighbor = id === selectedNode || neighborEdgeSet.has(`${selectedNode}||${id}`);
    if (neighbor) {
      g.mergeNodeAttributes(id, {
        size: attrs._baseSize * (id === selectedNode ? 2.2 : 1.6),
        color: '#ffffff',
        borderSize: id === selectedNode ? 1.5 : 0.8,
      });
    } else {
      g.mergeNodeAttributes(id, { color: '#1a2535', borderSize: 0 });
    }
  });
  g.forEachEdge((id, attrs, s, d) => {
    const touched = s === selectedNode || d === selectedNode;
    g.mergeEdgeAttributes(id, {
      color: touched ? '#6ee7ff' : '#1c2a3a',
      size: touched ? (attrs._baseSize || 1) * 2 : attrs._baseSize,
    });
  });
  sigmaInstance.refresh();
}

// 星空粒子背景（动效顺滑）
let particleCtx = null;
function startParticles() {
  const canvas = document.createElement('canvas');
  canvas.id = 'particles';
  const wrap = $('graph-canvas');
  if (!wrap) return;
  canvas.style.cssText = 'position:absolute;inset:0;width:100%;height:100%;z-index:0;pointer-events:none;';
  wrap.style.position = 'relative';
  wrap.appendChild(canvas);
  const ctx = canvas.getContext('2d');
  const resize = () => { canvas.width = wrap.clientWidth; canvas.height = wrap.clientHeight; };
  resize();
  window.addEventListener('resize', resize);
  const N = 60;
  const ps = Array.from({ length: N }, () => ({
    x: Math.random(), y: Math.random(),
    r: 0.5 + Math.random() * 1.8,
    v: 0.0004 + Math.random() * 0.0012,
    a: 0.12 + Math.random() * 0.3,
  }));
  (function tick() {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    for (const p of ps) {
      p.y -= p.v;
      if (p.y < -0.02) { p.y = 1.02; p.x = Math.random(); }
      ctx.beginPath();
      ctx.arc(p.x * canvas.width, p.y * canvas.height, p.r, 0, Math.PI * 2);
      ctx.fillStyle = `rgba(120,180,255,${p.a})`;
      ctx.shadowColor = 'rgba(88,166,255,0.9)';
      ctx.shadowBlur = 6;
      ctx.fill();
      ctx.shadowBlur = 0;
    }
    requestAnimationFrame(tick);
  })();
}

// 数据驱动刷新：主进程监听记忆根目录变化 → 有数据进来即刷新图谱（替代 30s 轮询）
if (api.onMemoryChanged) {
  api.onMemoryChanged(() => {
    const gtab = document.querySelector('.tab.active');
    if (gtab && gtab.dataset.tab === 'graph' && sigmaInstance) {
      loadGraph();
    }
  });
}

// ---------- 配置页 ----------
$('btn-apply-config').addEventListener('click', async () => {
  const provider = $('cfg-provider').value;
  const key = $('cfg-key').value.trim();
  const model = $('cfg-model').value.trim();
  const baseUrl = $('cfg-base-url').value.trim();
  if (provider !== 'ollama' && provider !== 'reasonix' && !key) {
    $('cfg-result').textContent = '请填写 API Key（或选择 Ollama）。';
    return;
  }
  $('cfg-result').textContent = '正在应用配置…';
  try {
    const out = await api.applyConfig({ provider, apiKey: key, model: model || undefined, baseUrl: baseUrl || undefined });
    $('cfg-result').textContent = `✅ 配置已应用\n\n${out}`;
    checkStatus();
  } catch (e) {
    $('cfg-result').textContent = `❌ 配置失败：${esc(String(e))}`;
  }
});

$('btn-start-hint').addEventListener('click', () => {
  $('cfg-result').textContent =
    '启动记忆服务（任选其一）：\n' +
    '  1) 项目根目录执行： scripts\\everos.bat server start\n' +
    '  2) PowerShell：     $env:PYTHONPATH="<repo>\\server\\winshim"; everos server start\n' +
    '\n服务地址： http://127.0.0.1:8000 （/health 检查状态）';
});

// ---------- 事件绑定 ----------
$('btn-load-memories').addEventListener('click', loadMemories);
$('btn-search').addEventListener('click', searchMemories);
$('mem-query').addEventListener('keydown', (e) => { if (e.key === 'Enter') searchMemories(); });
$('btn-refresh-graph').addEventListener('click', loadGraph);
$('btn-refresh-tree').addEventListener('click', renderTree);

function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

// 启动即检查服务状态并加载文件树
checkStatus();
renderTree();
