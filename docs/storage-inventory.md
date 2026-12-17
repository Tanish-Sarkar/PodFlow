# Private upload inventory

Run `backend/scripts/storage_inventory.sql` using an authorized read-only database
connection that can see all PodFlow resources and `storage.objects` metadata. A
restricted owner connection produces an incomplete project-wide inventory. The query
returns counts only and makes no changes. Apply migration 0008 before running it.
Objects associated with pending uploads or deletions are counted with those operations
rather than as unreferenced objects.

An unreferenced object can belong to an upload currently in progress. Object metadata
does not establish that the underlying bytes are present. Compare repeated inventories,
investigate the associated resource and upload activity, and recheck exact references
before taking any recovery action. Remove objects through the Storage API after the
durable recovery workflow is available. Never alter `storage.objects` directly.

To inspect pending deletion intents, set `PODFLOW_RECOVERY_DATABASE_URL` to an
authorized database connection with visibility across owners, then run
`uv run python scripts/retry_storage_deletions.py` from `backend/`. This defaults
to a dry run and prints counts. To retry eligible deletions, provide an authorized
Storage bearer token in `PODFLOW_RECOVERY_STORAGE_TOKEN` and add `--apply`.
Keep both credentials private and configure the ordinary Supabase URL and API key.
The command skips keys referenced by resources, pending uploads, recent upload leases,
and deletion intents less than ten minutes old. A failed or ambiguous Storage response
leaves the deletion pending for investigation or another retry.

If a retry returns an empty deletion result after an earlier ambiguous response,
an operator may add `--confirm-storage-project` after verifying that
`PODFLOW_RECOVERY_DATABASE_URL` and the configured Supabase Storage URL refer
to the same project. With `--apply`, the command then checks that the private
bucket exists and the exact object has no Storage metadata before completing
the deletion intent. A mismatched database can produce a false absence. Other
Storage errors remain pending. The metadata check does not inspect underlying
object bytes.

Add `--include-abandoned-uploads` to inspect expired upload intents as well.
With `--apply`, an unreferenced intent is eligible only after its lease and the
ten-minute grace period have elapsed. The intent row is locked during the Storage
request so a retry cannot finalize it concurrently. Successful cleanup marks the
intent aborted and retains its record, allowing later runs to check for late writes.
Ambiguous Storage responses leave the record available for later investigation.
