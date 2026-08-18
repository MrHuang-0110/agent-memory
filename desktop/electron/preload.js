// MemoryHub 桌面端 — 预加载脚本（安全暴露主进程能力）
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('memoryhub', {
  apiPost: (p, b) => ipcRenderer.invoke('api:post', p, b),
  apiGet: (p) => ipcRenderer.invoke('api:get', p),
  loadGraph: (opts) => ipcRenderer.invoke('graph:load', opts),
  applyConfig: (opts) => ipcRenderer.invoke('config:apply', opts),
  listMemoryTree: () => ipcRenderer.invoke('memory:list-tree'),
  readMemoryFile: (p) => ipcRenderer.invoke('memory:read-file', p),
  onMemoryChanged: (cb) => ipcRenderer.on('memory-changed', () => cb()),
});
