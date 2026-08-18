// MemoryHub 图谱布局验证：确认 graphology-layout-forceatlas2 能为
// sigma.js 节点计算数值 x/y（修复「Coordinates of node are invalid」）。
// 用法: node desktop/scripts/verify-graph-layout.js
const Graph = require('graphology');
const forceAtlas2 = require('graphology-layout-forceatlas2');

const g = new Graph();
const types = ['episode', 'fact', 'trait'];
for (let i = 0; i < 20; i++) {
  g.addNode(`n${i}`, { label: `node-${i}`, type: types[i % 3], x: Math.random() * 200 - 100, y: Math.random() * 200 - 100 });
}
for (let i = 1; i < 20; i++) g.addEdge(`n${i - 1}`, `n${i}`);
forceAtlas2.assign(g, { iterations: 150, settings: forceAtlas2.inferSettings(g) });

let ok = true;
g.forEachNode((id, attrs) => {
  if (typeof attrs.x !== 'number' || typeof attrs.y !== 'number' || Number.isNaN(attrs.x)) {
    ok = false;
    console.log('BAD NODE', id, attrs.x, attrs.y);
  }
});
console.log('节点数:', g.order, '| 边数:', g.size);
console.log('坐标检查:', ok ? 'ALL-NUMERIC-OK' : 'FAILED');
console.log('样例坐标:', JSON.stringify(g.getNodeAttributes('n0')));
process.exit(ok ? 0 : 1);
