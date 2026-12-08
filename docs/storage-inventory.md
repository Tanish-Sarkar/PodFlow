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
