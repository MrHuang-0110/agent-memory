// MemoryHub 桌面端 — 主进程
// 职责：创建窗口；代理 EverOS API 请求（规避浏览器 CORS）；调用
// graph.py 生成图谱数据；调用 configure_llm.py 应用 LLM 配置。
const { app, BrowserWindow, ipcMain } = require('electron');
const { execFile } = require('child_process');
const path = require('path');
const fs = require('fs');
const os = require('os');

const REPO_ROOT = path.join(__dirname, '..', '..');
const BASE_URL = process.env.MEMORYHUB_BASE_URL || 'http://127.0.0.1:8000';
const PYTHON = process.env.MEMORYHUB_PYTHON || 'python';
// 记忆根目录：EVEROS_ROOT 优先，默认 ~/.everos
const MEMORY_ROOT = process.env.EVEROS_ROOT || path.join(os.homedir(), '.everos');

// apiPath 白名单：仅允许本机记忆服务的 /health 与 /api/v2 业务端点（M4：防 SSRF 逃逸）
function assertSafeApiPath(p) {
  const ok = p === '/health' || (typeof p === 'string' && /^\/api\/v2\/[a-zA-Z0-9_/-]+$/.test(p));
  if (typeof p !== 'string' || !ok || p.includes('@') || p.includes('//')) {
    throw new Error(`非法 apiPath: ${p}`);
  }
}

function createWindow() {
  const win = new BrowserWindow({
    width: 1280,
    height: 820,
    title: 'MemoryHub — 专属记忆数据库',
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });
  win.loadFile(path.join(__dirname, '..', 'ui', 'index.html'));
  watchMemory(win);
}

// ---------- 记忆变化监听（数据驱动刷新：有数据进来即通知渲染进程） ----------
let watchDebounce = null;
function watchMemory(win) {
  try {
    const watcher = fs.watch(MEMORY_ROOT, { recursive: true }, () => {
      if (watchDebounce) clearTimeout(watchDebounce);
      watchDebounce = setTimeout(() => {
        if (!win.isDestroyed()) win.webContents.send('memory-changed');
      }, 500);
    });
    win.on('closed', () => { try { watcher.close(); } catch (_) { /* noop */ } });
  } catch (_) { /* 递归 watch 不可用时静默（用户可手动刷新） */ }
}

// ---------- EverOS API 代理（渲染进程无 CORS 限制地访问 127.0.0.1:8000）----------
ipcMain.handle('api:post', async (_e, apiPath, body) => {
  assertSafeApiPath(apiPath);
  const resp = await fetch(`${BASE_URL}${apiPath}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body ?? {}),
  });
  return { status: resp.status, body: await resp.json() };
});

ipcMain.handle('api:get', async (_e, apiPath) => {
  assertSafeApiPath(apiPath);
  const resp = await fetch(`${BASE_URL}${apiPath}`);
  return { status: resp.status, body: await resp.json() };
});

// ---------- 记忆文件树（全局/项目记忆浏览，免输入 user/project）----------
const SYS_DIRS = new Set(['.index', '.tmp']);

// 识别 Markdown 记忆文件类型
function classifyFile(relPath, fileName) {
  const p = String(relPath).replace(/\\/g, '/');  // Windows 路径统一为 / 判断
  if (fileName === 'user.md') return 'profile';
  if (fileName === 'agent.md') return 'agent';
  if (fileName.includes('SKILL.md') || p.includes('/skills/')) return 'skill';
  if (p.includes('/.atomic_facts/')) return 'fact';
  if (p.includes('/.cases/')) return 'case';
  if (p.includes('/.foresights/')) return 'foresight';
  if (p.includes('/knowledge/')) return 'knowledge';
  if (p.includes('/episodes/')) return 'episode';
  return 'other';
}

function scanMemoryTree(root) {
  const tree = { root, apps: [] };
  if (!fs.existsSync(root)) return tree;
  for (const app of fs.readdirSync(root, { withFileTypes: true })) {
    if (!app.isDirectory() || SYS_DIRS.has(app.name)) continue;
    const appDir = path.join(root, app.name);
    const appNode = { name: app.name, projects: [] };
    for (const proj of fs.readdirSync(appDir, { withFileTypes: true })) {
      if (!proj.isDirectory()) continue;
      const projDir = path.join(appDir, proj.name);
      const projNode = { name: proj.name, users: [], agents: [], knowledge: [] };
      for (const side of fs.readdirSync(projDir, { withFileTypes: true })) {
        if (!side.isDirectory()) continue;
        const sideDir = path.join(projDir, side.name);
        if (side.name === 'users') {
          for (const u of fs.readdirSync(sideDir, { withFileTypes: true })) {
            if (!u.isDirectory()) continue;
            projNode.users.push({ name: u.name, files: scanUserFiles(path.join(sideDir, u.name), app.name, proj.name, u.name) });
          }
        } else if (side.name === 'agents') {
          for (const a of fs.readdirSync(sideDir, { withFileTypes: true })) {
            if (!a.isDirectory()) continue;
            projNode.agents.push({ name: a.name, files: scanUserFiles(path.join(sideDir, a.name), app.name, proj.name, a.name) });
          }
        } else if (side.name === 'knowledge') {
          projNode.knowledge = scanKnowledgeFiles(sideDir, app.name, proj.name);
        }
      }
      appNode.projects.push(projNode);
    }
    tree.apps.push(appNode);
  }
  return tree;
}

function scanUserFiles(userDir, app, proj, user) {
  const files = [];
  const walk = (dir) => {
    let entries;
    try { entries = fs.readdirSync(dir, { withFileTypes: true }); } catch { return; }
    for (const e of entries) {
      const full = path.join(dir, e.name);
      if (e.isDirectory()) {
        if (e.name === 'skills') {
          // 技能目录：每个子目录含 SKILL.md
          for (const s of fs.readdirSync(full, { withFileTypes: true })) {
            if (!s.isDirectory()) continue;
            const skillMd = path.join(full, s.name, 'SKILL.md');
            if (fs.existsSync(skillMd)) {
              files.push(makeFileNode(skillMd, app, proj, user, 'skill', s.name));
            }
          }
        } else if (e.name.startsWith('.')) {
          // 隐藏记忆类目（.atomic_facts / .cases / .foresights）
          for (const f of fs.readdirSync(full, { withFileTypes: true })) {
            if (!f.isFile() || !f.name.endsWith('.md')) continue;
            const node = makeFileNode(path.join(full, f.name), app, proj, user, classifyFile(path.join(dir, e.name), f.name), f.name);
            if (node) files.push(node);
          }
        }
        // 其余目录递归
      } else if (e.isFile() && e.name.endsWith('.md')) {
        files.push(makeFileNode(full, app, proj, user, classifyFile(dir, e.name), e.name));
      }
    }
  };
  walk(userDir);
  return files;
}

function scanKnowledgeFiles(dir, app, proj) {
  const files = [];
  const walk = (d) => {
    let entries;
    try { entries = fs.readdirSync(d, { withFileTypes: true }); } catch { return; }
    for (const e of entries) {
      const full = path.join(d, e.name);
      if (e.isDirectory()) walk(full);
      else if (e.isFile() && e.name.endsWith('.md')) {
        files.push(makeFileNode(full, app, proj, null, 'knowledge', path.relative(dir, full)));
      }
    }
  };
  walk(dir);
  return files;
}

function makeFileNode(absPath, app, proj, user, type, label) {
  let stat;
  try { stat = fs.statSync(absPath); } catch { return null; }
  return {
    path: absPath,
    type,
    label,
    app,
    project: proj,
    user,
    size: stat.size,
    mtime: stat.mtimeMs,
  };
}

ipcMain.handle('memory:list-tree', () => scanMemoryTree(MEMORY_ROOT));

ipcMain.handle('memory:read-file', (_e, absPath) => {
  if (typeof absPath !== 'string') throw new Error('非法路径');
  const resolved = path.resolve(absPath);
  // 仅允许读取记忆根目录内的 Markdown
  if (!resolved.startsWith(path.resolve(MEMORY_ROOT)) || !resolved.endsWith('.md')) {
    throw new Error('仅允许读取记忆根目录内的 .md 文件');
  }
  return fs.readFileSync(resolved, 'utf8');
});

// ---------- 图谱数据（spawn python graph.py）----------
ipcMain.handle('graph:load', (_e, opts = {}) => {
  return new Promise((resolve, reject) => {
    const tmp = path.join(os.tmpdir(), `memoryhub-graph-${Date.now()}.json`);
    const graphPy = path.join(REPO_ROOT, 'server', 'memoryhub', 'graph.py');
    const args = [graphPy, '--out', tmp, '--recent-n', '200'];
    if (opts.user) args.push('--user', String(opts.user));
    if (opts.project) args.push('--project', String(opts.project));
    execFile(PYTHON, args, { cwd: REPO_ROOT, timeout: 90000, windowsHide: true }, (err, _stdout, stderr) => {
      if (err) return reject(new Error(stderr || err.message));
      try {
        const data = JSON.parse(fs.readFileSync(tmp, 'utf8'));
        fs.unlinkSync(tmp);
        resolve(data);
      } catch (e) {
        reject(e);
      }
    });
  });
});

// ---------- LLM 配置（spawn configure_llm.py；key 经 stdin 传递，不落命令行）----------
ipcMain.handle('config:apply', (_e, opts = {}) => {
  return new Promise((resolve, reject) => {
    const script = path.join(REPO_ROOT, 'scripts', 'configure_llm.py');
    const args = [script, '--provider', opts.provider || 'custom', '--yes'];
    if (opts.apiKey) args.push('--api-key-stdin');  // key 走 stdin
    if (opts.model) args.push('--model', String(opts.model));
    if (opts.baseUrl) args.push('--base-url', String(opts.baseUrl));
    execFile(PYTHON, args, {
      cwd: REPO_ROOT,
      timeout: 60000,
      windowsHide: true,
      input: opts.apiKey ? String(opts.apiKey) : undefined,
    }, (err, stdout, stderr) => {
      if (err) return reject(new Error(stderr || err.message));
      resolve(String(stdout || '').trim());
    });
  });
});

// ---------- 生命周期 ----------
app.whenReady().then(() => {
  createWindow();
  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit();
});
