// Generates docs/diagrams/hld-architecture.excalidraw
// Labels are standalone text elements: Excalidraw's exported scene ignores a
// shorthand "label" field, which is why the first export rendered as bare boxes.
const fs = require("fs");
const path = require("path");

let seq = 0;
const next = () => (seq += 7) * 2654435761 % 2147483647;

const T = (id, x, y, text, fontSize = 12, color = "#1e1e1e") => {
  const lines = text.split("\n");
  const width = Math.max(...lines.map((l) => l.length)) * fontSize * 0.56;
  return {
    type: "text", id, x, y, width, height: lines.length * fontSize * 1.25,
    text, originalText: text, fontSize, fontFamily: 2, textAlign: "left",
    verticalAlign: "top", lineHeight: 1.25, baseline: Math.round(fontSize * 0.9),
    strokeColor: color, backgroundColor: "transparent", fillStyle: "solid",
    strokeWidth: 1, strokeStyle: "solid", roughness: 0, opacity: 100, angle: 0,
    groupIds: [], frameId: null, roundness: null, boundElements: null,
    seed: next(), version: 1, versionNonce: next(), isDeleted: false,
    updated: 1, link: null, locked: false, containerId: null
  };
};

const R = (id, x, y, w, h, bg, stroke, opts = {}) => ({
  type: "rectangle", id, x, y, width: w, height: h, angle: 0,
  strokeColor: stroke, backgroundColor: bg, fillStyle: "solid",
  strokeWidth: opts.strokeWidth ?? 2, strokeStyle: opts.dashed ? "dashed" : "solid",
  roughness: 0, opacity: 100, angle: 0, groupIds: [], frameId: null,
  roundness: { type: 3 }, boundElements: null, seed: next(), version: 1,
  versionNonce: next(), isDeleted: false, updated: 1, link: null, locked: false
});

const A = (id, x1, y1, x2, y2, both = false) => ({
  type: "arrow", id, x: x1, y: y1, width: Math.abs(x2 - x1), height: Math.abs(y2 - y1),
  angle: 0, strokeColor: "#495057", backgroundColor: "transparent", fillStyle: "solid",
  strokeWidth: 2, strokeStyle: "solid", roughness: 0, opacity: 100, groupIds: [],
  frameId: null, roundness: { type: 2 }, boundElements: null, seed: next(), version: 1,
  versionNonce: next(), isDeleted: false, updated: 1, link: null, locked: false,
  points: [[0, 0], [x2 - x1, y2 - y1]], lastCommittedPoint: null,
  startBinding: null, endBinding: null,
  startArrowhead: both ? "arrow" : null, endArrowhead: "arrow"
});

const zones = [
  R("zone-stores", 570, 440, 530, 300, "#eafbf0", "#22c55e", { dashed: true, strokeWidth: 1 }),
  R("zone-models", 40, 420, 210, 310, "#fff7e6", "#f59e0b", { dashed: true, strokeWidth: 1 })
];

const boxes = [
  R("client", 40, 120, 190, 90, "#a5d8ff", "#1d7fd8"),
  R("api", 280, 110, 250, 250, "#a5d8ff", "#1d7fd8"),
  R("broker", 590, 120, 200, 100, "#ffd8a8", "#e08b1e"),
  R("worker", 860, 105, 220, 130, "#d0bfff", "#7c3aed"),
  R("reconciler", 590, 280, 200, 95, "#fff3bf", "#e0a800"),
  R("pg", 600, 480, 250, 220, "#c3fae8", "#0d9488"),
  R("s3", 890, 480, 190, 120, "#d0bfff", "#7c3aed"),
  R("embed", 55, 462, 180, 60, "#ffd8a8", "#e08b1e", { strokeWidth: 1 }),
  R("rerank", 55, 535, 180, 60, "#ffd8a8", "#e08b1e", { strokeWidth: 1 }),
  R("llm", 55, 608, 180, 60, "#ffd8a8", "#e08b1e", { strokeWidth: 1 }),
  R("strip", 40, 765, 1080, 160, "#fff3bf", "#f59e0b", { strokeWidth: 1 })
];

const arrows = [
  A("a-upload", 230, 165, 276, 165),
  A("a-commit", 500, 360, 650, 478, true),
  A("a-publish", 690, 278, 690, 222),
  A("a-scan", 690, 375, 690, 478),
  A("a-consume", 790, 170, 856, 170),
  A("a-claim", 895, 235, 775, 478),
  A("a-s3", 1070, 235, 1070, 478),
  A("a-embed", 310, 360, 152, 458)
];

const texts = [
  T("t-title", 40, 22, "HLD — Asynchronous Document Processing & Retrieval", 26, "#1e1e1e"),
  T("t-sub", 40, 58, "Postgres is the source of truth · RabbitMQ carries messages only · every terminal write is fenced by lease_epoch", 13, "#6b7280"),

  T("t-client", 56, 136, "Client", 15, "#12324d"),
  T("t-client2", 56, 160, "upload · poll · query", 12, "#1f3b57"),

  T("t-api", 296, 126, "API — FastAPI", 15, "#12324d"),
  T("t-api2", 296, 146, "stateless, N replicas", 12, "#1f3b57"),
  T("t-api3", 296, 180, "POST /v1/documents", 12, "#1f3b57"),
  T("t-api4", 296, 199, "GET  /v1/jobs/{job_id}", 12, "#1f3b57"),
  T("t-api5", 296, 218, "POST /v1/query", 12, "#1f3b57"),
  T("t-api6", 296, 237, "POST /v1/admin/jobs/{id}/replay", 12, "#1f3b57"),
  T("t-api7", 296, 256, "GET  /healthz · /metrics", 12, "#1f3b57"),

  T("t-broker", 606, 136, "RabbitMQ", 15, "#5c3a08"),
  T("t-broker2", 606, 159, "quorum queues, durable", 12, "#6b4a12"),
  T("t-broker3", 606, 178, "ingestion · reconcile", 12, "#6b4a12"),

  T("t-worker", 876, 121, "Celery worker", 15, "#3b1d70"),
  T("t-worker2", 876, 144, "claim → parse → chunk", 12, "#4a2a86"),
  T("t-worker3", 876, 163, "→ embed → persist", 12, "#4a2a86"),
  T("t-worker4", 876, 182, "lease 900 s · hard 600 s", 12, "#6b4a9e"),

  T("t-rec", 606, 296, "Reconciler (beat)", 15, "#5c4508"),
  T("t-rec2", 606, 318, "outbox dispatch", 12, "#6b5312"),
  T("t-rec3", 606, 337, "lease GC · due retries", 12, "#6b5312"),

  T("t-stores", 585, 452, "Data stores", 13, "#15803d"),
  T("t-pg", 616, 496, "PostgreSQL — authority", 15, "#083f39"),
  T("t-pg2", 616, 521, "documents · jobs", 12, "#0f5a52"),
  T("t-pg3", 616, 540, "chunks + pgvector", 12, "#0f5a52"),
  T("t-pg4", 616, 559, "HNSW + BM25", 12, "#0f5a52"),
  T("t-pg5", 616, 578, "audit_log", 12, "#0f5a52"),
  T("t-pg6", 616, 597, "pg advisory lock (single-flight)", 11, "#0f5a52"),
  T("t-pg7", 616, 616, "jobs = outbox", 11, "#3f7d76"),

  T("t-s3", 906, 496, "S3 / MinIO", 15, "#3b1d70"),
  T("t-s3b", 906, 521, "originals", 12, "#4a2a86"),
  T("t-s3c", 906, 540, "results", 12, "#4a2a86"),
  T("t-s3key", 896, 610, "uploads/{document_id}/original", 11, "#6b7280"),
  T("t-s3key2", 896, 626, "results/{document_id}/", 11, "#6b7280"),

  T("t-models", 52, 430, "Model providers", 13, "#b45309"),
  T("t-embed", 68, 472, "Embedding", 13, "#5c3a08"),
  T("t-embed2", 68, 489, "model", 11, "#6b4a12"),
  T("t-rerank", 68, 545, "Reranker", 13, "#5c3a08"),
  T("t-rerank2", 68, 562, "5 s budget", 11, "#6b4a12"),
  T("t-llm", 68, 618, "LLM", 13, "#5c3a08"),
  T("t-llm2", 68, 635, "answer synthesis", 11, "#6b4a12"),
  T("t-modelsnote", 52, 680, "used by API (query) and worker (ingest)", 11, "#6b7280"),

  T("l-upload", 232, 138, "1 upload", 11, "#374151"),
  T("l-commit", 575, 391, "2 commit doc + job", 11, "#374151"),
  T("l-publish", 700, 240, "publish outbox", 11, "#374151"),
  T("l-scan", 700, 411, "scan due rows", 11, "#374151"),
  T("l-consume", 795, 146, "consume", 11, "#374151"),
  T("l-claim", 880, 286, "3 claim, fenced", 11, "#374151"),
  T("l-s3", 1082, 346, "get / put", 11, "#374151"),
  T("l-embed", 150, 381, "embed query", 11, "#374151"),

  T("t-strip", 60, 774, "Invariants & query path", 14, "#92400e"),
  T("t-inv1", 60, 800, "Query path — question → embed → Postgres hybrid (BM25 + vector, RRF k=60) → rerank (5 s) → LLM → answer with validated sources.", 12, "#4b5563"),
  T("t-inv2", 60, 820, "Postgres is the only source of truth. The broker carries messages and nothing else: losing it delays work but loses no state.", 12, "#4b5563"),
  T("t-inv3", 60, 840, "Every terminal write is guarded by lease_epoch, so a worker that lost its lease cannot overwrite the current attempt.", 12, "#4b5563"),
  T("t-inv4", 60, 860, "The jobs row is the outbox: the API commits, the reconciler publishes. A 202 means committed, not delivered.", 12, "#4b5563"),
  T("t-inv5", 60, 880, "Duplicate deliveries are normal: a stale message matches no claim, is acknowledged, and increments duplicate_delivery_total.", 12, "#4b5563")
];

const scene = {
  type: "excalidraw",
  version: 2,
  source: "https://excalidraw.com",
  elements: [...zones, ...boxes, ...arrows, ...texts],
  appState: { gridSize: null, viewBackgroundColor: "#ffffff" },
  files: {}
};

const out = path.join(__dirname, "hld-architecture.excalidraw");
fs.writeFileSync(out, JSON.stringify(scene, null, 1));
console.log(out, scene.elements.length, "elements", texts.length, "texts");
