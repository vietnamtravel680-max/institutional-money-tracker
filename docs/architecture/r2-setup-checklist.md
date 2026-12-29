# R2 pilot setup checklist

This setup is required only when the user is ready to test the historical archive pilot. The public website continues to read from Supabase until the archive upload and read path have both been verified.

## 1. Create the private R2 bucket

In the Cloudflare dashboard, open R2 Object Storage and create a bucket with this exact name:

`institutional-money-archive`

Keep the bucket private. The Worker accesses it through an R2 binding; visitors do not receive bucket credentials.

## 2. Create an R2 S3 API token

Create an R2 API token restricted to the `institutional-money-archive` bucket with object read/write access. Copy its Access Key ID and Secret Access Key once. Do not paste either value into chat, source files, workflow logs or the repository.

Add these GitHub repository Actions secrets:

| Secret | Value |
|---|---|
| `R2_ACCESS_KEY_ID` | R2 token Access Key ID |
| `R2_SECRET_ACCESS_KEY` | R2 token Secret Access Key |
| `R2_BUCKET_NAME` | `institutional-money-archive` |
| `CLOUDFLARE_ACCOUNT_ID` | Cloudflare account ID |

## 3. Create a Worker deployment token

Create a separate Cloudflare API token with permission to deploy Workers and bind/read/write the named R2 bucket. Add it as the GitHub repository secret:

- `CLOUDFLARE_API_TOKEN`

The deployment workflow also uses `CLOUDFLARE_ACCOUNT_ID` from the previous step.

## 4. Deploy the read-only archive API

In GitHub, open Actions and manually run **Deploy historical archive API**. It deploys `workers/archive-api/` with the `ARCHIVE_BUCKET` binding. Do not change the Worker bucket name unless the matching `wrangler.toml` is also updated.

After deployment, record the generated Worker URL. Check its `/health` endpoint before attempting an archive upload.

## 5. Run a small pilot

Manually run **Historical archive pilot** with:

- Dataset: `portfolio_snapshots`
- Period: `2026-11-30`
- Upload to R2: enabled only after the Worker and all four R2 secrets are ready

The workflow exports and validates the selected partition first, uploads immutable checksum-addressed data and manifest objects, writes a small `latest.json` pointer, and verifies that all three objects exist.

Then check:

- `/v1/pilot/portfolio_snapshots/2026-11-30/manifest`
- `/v1/pilot/portfolio_snapshots/2026-11-30`

The first endpoint should return the manifest; the second should return the compressed archive object.

## 6. Migration safety

Do not delete, truncate or move any Supabase source rows as part of this pilot. Before any production read-path change, compare source row counts, entity counts, date bounds, schema and checksums; test the Worker under realistic load; and keep a rollback path that reads the original Supabase tables. R2 is an archive copy at this stage, not a replacement database.
