const DATASETS = new Set([
  "portfolio_snapshots",
  "fund_holding_changes",
  "scheme_aum_history",
  "scheme_nav_history",
]);
const ALLOWED_ORIGINS = new Set([
  "https://institutional-money-tracker.pages.dev",
]);

function corsHeaders(origin) {
  const headers = new Headers({ "Vary": "Origin" });
  if (origin && ALLOWED_ORIGINS.has(origin)) {
    headers.set("Access-Control-Allow-Origin", origin);
    headers.set("Access-Control-Allow-Methods", "GET, HEAD, OPTIONS");
    headers.set("Access-Control-Allow-Headers", "Content-Type");
  }
  return headers;
}

function jsonResponse(data, status, origin, extra = {}) {
  const headers = corsHeaders(origin);
  headers.set("Content-Type", "application/json; charset=utf-8");
  headers.set("Cache-Control", "no-store");
  for (const [key, value] of Object.entries(extra)) headers.set(key, value);
  return new Response(JSON.stringify(data), { status, headers });
}

function validPartition(dataset, partition) {
  return dataset === "scheme_nav_history"
    ? /^\d{4}$/.test(partition)
    : /^\d{4}-\d{2}-\d{2}$/.test(partition);
}

function safeObjectKey(key, prefix) {
  return typeof key === "string" && key.startsWith(prefix) &&
    !key.includes("..") && !key.startsWith("/");
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const origin = request.headers.get("Origin");
    if (request.method === "OPTIONS") {
      const headers = corsHeaders(origin);
      headers.set("Access-Control-Max-Age", "86400");
      return new Response(null, { status: 204, headers });
    }
    if (!["GET", "HEAD"].includes(request.method)) {
      return jsonResponse({ error: "Method not allowed" }, 405, origin, { Allow: "GET, HEAD, OPTIONS" });
    }
    if (url.pathname === "/health") {
      return jsonResponse({ ok: true, service: "institutional-money-archive-api", archive: "pilot-only" }, 200, origin);
    }

    const match = url.pathname.match(/^\/v1\/pilot\/([a-z_]+)\/([^/]+)(\/manifest)?$/);
    if (!match) return jsonResponse({ error: "Unknown archive endpoint" }, 404, origin);
    const [, dataset, partition, manifestSuffix] = match;
    if (!DATASETS.has(dataset) || !validPartition(dataset, partition)) {
      return jsonResponse({ error: "Unsupported dataset or invalid partition" }, 400, origin);
    }
    if (!env.ARCHIVE_BUCKET) {
      return jsonResponse({ error: "Archive bucket binding is not configured" }, 503, origin);
    }

    const prefix = `archive/v1/pilot/${dataset}/partition=${partition}/`;
    const pointerKey = prefix + "latest.json";
    const pointerObject = await env.ARCHIVE_BUCKET.get(pointerKey);
    if (!pointerObject) return jsonResponse({ error: "Archive partition not found" }, 404, origin);

    let pointer;
    try {
      pointer = await pointerObject.json();
    } catch {
      return jsonResponse({ error: "Archive pointer is invalid JSON" }, 502, origin);
    }
    if (pointer.dataset !== dataset || pointer.partition !== partition ||
        !/^[a-f0-9]{64}$/.test(pointer.sha256 || "") ||
        !/^[a-f0-9]{64}$/.test(pointer.manifest_sha256 || "") ||
        !safeObjectKey(pointer.key, prefix) ||
        !safeObjectKey(pointer.manifest_key, prefix)) {
      return jsonResponse({ error: "Archive pointer failed validation" }, 502, origin);
    }

    const manifestObject = await env.ARCHIVE_BUCKET.get(pointer.manifest_key);
    if (!manifestObject) return jsonResponse({ error: "Archive manifest is missing" }, 502, origin);
    if (manifestObject.customMetadata?.sha256 &&
        manifestObject.customMetadata.sha256 !== pointer.manifest_sha256) {
      return jsonResponse({ error: "Archive manifest checksum metadata mismatch" }, 502, origin);
    }
    let manifest;
    try {
      manifest = await manifestObject.json();
    } catch {
      return jsonResponse({ error: "Archive manifest is invalid JSON" }, 502, origin);
    }
    if (manifest.dataset !== dataset || manifest.partition !== partition ||
        manifest.sha256 !== pointer.sha256 || !Number.isInteger(manifest.row_count) ||
        manifest.row_count < 1 || !Number.isInteger(manifest.file_bytes) ||
        manifest.file_bytes < 1 || manifest.compression !== "gzip" ||
        manifest.validation?.source_rows_modified !== false ||
        manifest.validation?.source_rows_deleted !== false) {
      return jsonResponse({ error: "Archive manifest failed validation" }, 502, origin);
    }

    if (manifestSuffix) {
      return jsonResponse(manifest, 200, origin, { "Cache-Control": "public, max-age=300" });
    }

    const archiveObject = await env.ARCHIVE_BUCKET.get(pointer.key);
    if (!archiveObject) return jsonResponse({ error: "Archive data object is missing" }, 502, origin);
    if (archiveObject.size !== manifest.file_bytes ||
        (archiveObject.customMetadata?.sha256 &&
         archiveObject.customMetadata.sha256 !== pointer.sha256)) {
      return jsonResponse({ error: "Archive data object failed size or checksum-metadata validation" }, 502, origin);
    }

    const headers = corsHeaders(origin);
    headers.set("Content-Type", "application/gzip");
    headers.set("Content-Length", String(archiveObject.size));
    headers.set("Content-Disposition", `attachment; filename="${dataset}-${partition}.csv.gz"`);
    headers.set("Cache-Control", "public, max-age=31536000, immutable");
    if (archiveObject.httpEtag) headers.set("ETag", archiveObject.httpEtag);
    if (request.method === "HEAD") return new Response(null, { status: 200, headers });
    return new Response(archiveObject.body, { status: 200, headers });
  },
};
