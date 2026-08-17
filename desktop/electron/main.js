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

// apiPath 白名单：仅允许本机记忆服务的 /api/v2 业务端点（M4：防 SSRF 逃逸）
function assertSafeApiPath(p) {
  if (typeof p !== 'string' || !/^\/api\/v2\/[a-zA-Z0-9_/-]+$/.test(p) || p.includes('@') || p.includes('//')) {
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

// ---------- 图谱数据（spawn python graph.py）----------
ipcMain.handle('graph:load', (_e, opts = {}) => {
  return new Promise((resolve, reject) => {
    const tmp = path.join(os.tmpdir(), `memoryhub-graph-${Date.now()}.json`);
    const graphPy = path.join(REPO_ROOT, 'server', 'memoryhub', 'graph.py');
    const args = [graphPy, '--out', tmp];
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
