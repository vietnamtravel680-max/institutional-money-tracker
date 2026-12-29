import test from "node:test";
import assert from "node:assert/strict";
import worker from "../src/index.js";

const encoder = new TextEncoder();
const digest = "a".repeat(64);
const manifestDigest = "b".repeat(64);
const prefix = "archive/v1/pilot/portfolio_snapshots/partition=2026-11-30/";
const manifest = {
  dataset: "portfolio_snapshots",
  partition: "2026-11-30",
  row_count: 2,
  file_bytes: 6,
  sha256: digest,
  compression: "gzip",
  validation: { source_rows_modified: false, source_rows_deleted: false },
  file: "part-test.csv.gz",
};
const pointer = {
  dataset: "portfolio_snapshots",
  partition: "2026-11-30",
  key: prefix + "sha256=" + digest + "/part-test.csv.gz",
  manifest_key: prefix + "sha256=" + digest + "/manifest-sha256=" + manifestDigest + "/manifest.json",
  sha256: digest,
  manifest_sha256: manifestDigest,
};

function object(body, customMetadata = {}, size = 6) {
  return {
    body: new Response(body).body,
    size,
    customMetadata,
    httpEtag: '"test-etag"',
    async json() { return JSON.parse(body); },
  };
}

function envWithObjects(overrides = {}) {
  const values = new Map([
    [prefix + "latest.json", object(JSON.stringify(pointer), {}, 100)],
    [pointer.manifest_key, object(JSON.stringify(manifest), { sha256: manifestDigest }, 250)],
    [pointer.key, object(encoder.encode("gzip!"), { sha256: digest }, 6)],
  ]);
  return {
    ARCHIVE_BUCKET: {
      async get(key) { return overrides[key] ?? values.get(key) ?? null; },
    },
  };
}

test("health endpoint responds", async () => {
  const response = await worker.fetch(new Request("https://archive.example/health"), envWithObjects());
  assert.equal(response.status, 200);
  assert.equal((await response.json()).ok, true);
});

test("serves a validated archive object", async () => {
  const response = await worker.fetch(new Request("https://archive.example/v1/pilot/portfolio_snapshots/2026-11-30"), envWithObjects());
  assert.equal(response.status, 200);
  assert.equal(response.headers.get("Content-Type"), "application/gzip");
  assert.equal(await response.text(), "gzip!");
});

test("serves a validated manifest", async () => {
  const response = await worker.fetch(new Request("https://archive.example/v1/pilot/portfolio_snapshots/2026-11-30/manifest"), envWithObjects());
  assert.equal(response.status, 200);
  assert.equal((await response.json()).row_count, 2);
});

test("rejects unsupported datasets and malformed partitions", async () => {
  const env = envWithObjects();
  const badDataset = await worker.fetch(new Request("https://archive.example/v1/pilot/private_table/2026-11-30"), env);
  const badPartition = await worker.fetch(new Request("https://archive.example/v1/pilot/portfolio_snapshots/2026"), env);
  assert.equal(badDataset.status, 400);
  assert.equal(badPartition.status, 400);
});

test("fails closed when a partition pointer is missing", async () => {
  const env = { ARCHIVE_BUCKET: { async get() { return null; } } };
  const response = await worker.fetch(new Request("https://archive.example/v1/pilot/portfolio_snapshots/2026-11-30"), env);
  assert.equal(response.status, 404);
});

test("rejects a pointer whose object key escapes its partition", async () => {
  const badPointer = { ...pointer, key: "archive/v1/pilot/other/part.csv.gz" };
  const env = envWithObjects({
    [prefix + "latest.json"]: object(JSON.stringify(badPointer), {}, 100),
  });
  const response = await worker.fetch(new Request("https://archive.example/v1/pilot/portfolio_snapshots/2026-11-30"), env);
  assert.equal(response.status, 502);
});
