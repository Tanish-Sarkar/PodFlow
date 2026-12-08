-- Read-only metadata inventory. An object without a reference may be an active upload.
WITH resource_paths AS (
    SELECT id, owner_id, metadata ->> 'storage_path' AS path
    FROM public.resources
    WHERE kind = 'upload'
),
bucket_objects AS (
    SELECT name, created_at
    FROM storage.objects
    WHERE bucket_id = 'resource-files'
),
findings AS (
    SELECT 'missing_path' AS category, r.id::text AS identifier
    FROM resource_paths r
    WHERE r.path IS NULL OR r.path = ''
    UNION ALL
    SELECT 'owner_path_mismatch', r.id::text
    FROM resource_paths r
    WHERE r.path IS NOT NULL AND r.path <> ''
      AND split_part(r.path, '/', 1) <> r.owner_id::text
    UNION ALL
    SELECT 'missing_object_metadata', r.id::text
    FROM resource_paths r
    WHERE r.path IS NOT NULL AND r.path <> ''
      AND NOT EXISTS (SELECT 1 FROM bucket_objects o WHERE o.name = r.path)
    UNION ALL
    SELECT 'duplicate_reference', r.path
    FROM resource_paths r
    WHERE r.path IS NOT NULL AND r.path <> ''
    GROUP BY r.path HAVING count(*) > 1
    UNION ALL
    SELECT 'unreferenced_object_metadata', o.name
    FROM bucket_objects o
    WHERE NOT EXISTS (SELECT 1 FROM resource_paths r WHERE r.path = o.name)
)
SELECT category, count(*) AS count
FROM findings
GROUP BY category
ORDER BY category;
