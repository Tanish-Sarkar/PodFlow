# Backend contributor rules

## Alembic migration filenames

- Name every migration file `NNNN_<descriptive_name>.py`, where `NNNN` is a zero-padded, four-digit sequence starting at `0001` and incrementing by one from the highest existing prefix. Continue naturally past `9999` if needed.
- Keep Alembic's `revision` and `down_revision` identifiers unchanged when renaming migration files. Those identifiers are stored in databases and define the migration graph; the numeric filename prefix is for ordering and readability only.
- When creating a migration with Alembic, rename its generated file to the next sequence before committing it. Check all existing prefixes first, including branch migrations, and do not reuse a number.
