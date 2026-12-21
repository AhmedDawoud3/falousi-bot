const DEFAULT_OPTIONS = {
  direction: "LR",
  colGap: 240,
  rowGap: 110,
  nodeWidth: 200,
  nodeHeight: 76,
  startX: 40,
  startY: 40,
};

function hasExplicitColumn(node) {
  return typeof node?.column === "number" && Number.isFinite(node.column);
}

function buildAdjacency(nodeIds, edges) {
  const outgoing = new Map([...nodeIds].map((id) => [id, []]));
  const inDegree = new Map([...nodeIds].map((id) => [id, 0]));
  for (const edge of edges) {
    if (!nodeIds.has(edge.source) || !nodeIds.has(edge.target) || edge.source === edge.target) {
      continue;
    }
    outgoing.get(edge.source).push(edge.target);
    inDegree.set(edge.target, inDegree.get(edge.target) + 1);
  }
  return { outgoing, inDegree };
}

function findForwardDag(nodes, edges) {
  const nodeIds = new Set(nodes.map((n) => n.id));
  const { outgoing, inDegree } = buildAdjacency(nodeIds, edges);
  const state = new Map(nodes.map((n) => [n.id, 0]));
  const forward = new Map(nodes.map((n) => [n.id, []]));

  function visit(id) {
    state.set(id, 1);
    for (const next of outgoing.get(id)) {
      if (state.get(next) === 1) continue;
      forward.get(id).push(next);
      if (state.get(next) === 0) visit(next);
    }
    state.set(id, 2);
  }

  const ordered = [
    ...nodes.filter((n) => inDegree.get(n.id) === 0),
    ...nodes.filter((n) => inDegree.get(n.id) > 0),
  ];
  for (const node of ordered) {
    if (state.get(node.id) === 0) visit(node.id);
  }
  return forward;
}

function initLayers(nodes, forward) {
  const layer = new Map();
  const pinned = new Set();
  const inDegree = new Map(nodes.map((n) => [n.id, 0]));
  let maxPinned = 0;

  for (const node of nodes) {
    if (!hasExplicitColumn(node)) {
      layer.set(node.id, 0);
      continue;
    }
    const col = Math.max(0, Math.round(node.column));
    layer.set(node.id, col);
    pinned.add(node.id);
    maxPinned = Math.max(maxPinned, col);
  }
  for (const targets of forward.values()) {
    for (const target of targets) inDegree.set(target, inDegree.get(target) + 1);
  }
  return { layer, pinned, inDegree, maxLayer: nodes.length - 1 + maxPinned };
}

function assignLayers(nodes, forward) {
  const { layer, pinned, inDegree, maxLayer } = initLayers(nodes, forward);
  const queue = nodes.filter((n) => inDegree.get(n.id) === 0).map((n) => n.id);
  for (let i = 0; i < queue.length; i += 1) {
    const id = queue[i];
    const nextLayer = Math.min(maxLayer, layer.get(id) + 1);
    for (const target of forward.get(id)) {
      if (!pinned.has(target) && nextLayer > layer.get(target)) layer.set(target, nextLayer);
      const remaining = inDegree.get(target) - 1;
      inDegree.set(target, remaining);
      if (remaining === 0) queue.push(target);
    }
  }
  return layer;
}

function orderLayerNodes(grouped, forward, indexById) {
  const parents = new Map();
  for (const [source, targets] of forward.entries()) {
    for (const target of targets) {
      if (!parents.has(target)) parents.set(target, []);
      parents.get(target).push(source);
    }
  }
  const rowOrder = new Map();
  const keys = [...grouped.keys()].sort((a, b) => a - b);
  for (const key of keys) {
    const items = grouped.get(key);
    const score = (id) => {
      const known = (parents.get(id) || []).filter((p) => rowOrder.has(p));
      if (known.length === 0) return indexById.get(id);
      return known.reduce((sum, p) => sum + rowOrder.get(p), 0) / known.length;
    };
    items.sort((a, b) => score(a.id) - score(b.id) || indexById.get(a.id) - indexById.get(b.id));
    for (let idx = 0; idx < items.length; idx += 1) rowOrder.set(items[idx].id, idx);
  }
  return keys;
}

export function layoutLayeredDag(nodes = [], edges = [], options = {}) {
  if (nodes.length === 0) return [];
  const opts = { ...DEFAULT_OPTIONS, ...options };
  const xStep = Math.max(opts.colGap, opts.nodeWidth);
  const yStep = Math.max(opts.rowGap, opts.nodeHeight);
  const forward = findForwardDag(nodes, edges);
  const layers = assignLayers(nodes, forward);
  const indexById = new Map(nodes.map((node, idx) => [node.id, idx]));

  const grouped = new Map();
  for (const node of nodes) {
    const col = layers.get(node.id) ?? 0;
    if (!grouped.has(col)) grouped.set(col, []);
    grouped.get(col).push(node);
  }

  const keys = orderLayerNodes(grouped, forward, indexById);
  const maxPerLayer = Math.max(...keys.map((key) => grouped.get(key).length));
  const positions = new Map();

  for (const [colIdx, key] of keys.entries()) {
    const items = grouped.get(key);
    const pad = maxPerLayer - items.length;
    for (let rowIdx = 0; rowIdx < items.length; rowIdx += 1) {
      const isTb = opts.direction === "TB";
      const x = isTb
        ? opts.startX + (pad * xStep) / 2 + rowIdx * xStep
        : opts.startX + colIdx * xStep;
      const y = isTb
        ? opts.startY + colIdx * yStep
        : opts.startY + (pad * yStep) / 2 + rowIdx * yStep;
      positions.set(items[rowIdx].id, { x: Math.round(x), y: Math.round(y) });
    }
  }
  return nodes.map((node) => ({ ...node, position: positions.get(node.id) }));
}

function walkSubgraph(startId, edges, direction, nodeIds, edgeIds) {
  const visited = new Set([startId]);
  const queue = [startId];
  for (let i = 0; i < queue.length; i += 1) {
    const current = queue[i];
    for (const edge of edges) {
      const isDown = direction === "down";
      if ((isDown ? edge.source : edge.target) !== current) continue;
      const next = isDown ? edge.target : edge.source;
      edgeIds.add(edge.id ?? `${edge.source}->${edge.target}`);
      if (!visited.has(next)) {
        visited.add(next);
        queue.push(next);
      }
    }
  }
  for (const id of visited) nodeIds.add(id);
}

export function connectedSubgraph(nodeId, edges = []) {
  const nodeIds = new Set();
  const edgeIds = new Set();
  if (!nodeId) return { nodeIds, edgeIds };
  walkSubgraph(nodeId, edges, "up", nodeIds, edgeIds);
  walkSubgraph(nodeId, edges, "down", nodeIds, edgeIds);
  return { nodeIds, edgeIds };
}
