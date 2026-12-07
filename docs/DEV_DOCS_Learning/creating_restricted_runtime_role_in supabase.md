
# 🐘 Creating a Restricted Runtime Role in Supabase (Step-by-Step Learning Guide)

This document walks through the process of creating a **least-privilege database role** for application runtime, separate from the `postgres` admin role used for migrations. It explains the *why* behind each SQL statement, not just the *what*.

---

## 📌 Why This Matters

Your application has two distinct needs:

| Need                                            | Role                         | Permissions                  |
| ----------------------------------------------- | ---------------------------- | ---------------------------- |
| **Migrations** (create/alter/drop tables) | `postgres` (admin)         | Full DDL + DML               |
| **Runtime** (serve user requests)         | `podflow_app` (restricted) | DML only, on specific tables |

If the runtime connection uses the `postgres` admin role and the application is compromised (e.g., via SQL injection), an attacker gains **full administrative control** over the entire database — they can drop tables, read all data across all users, and modify schema. A restricted role limits the blast radius to only the permissions you explicitly grant.

> Supabase's default `postgres` role is an **admin role**, not a restricted application user. Supabase explicitly recommends creating a separate database user for each external service rather than sharing the default admin password.

---

## 🗺️ The Full Process at a Glance

```
1. Get the admin connection string (ALEMBIC_DATABASE_URL)  ← from Connect button
2. Connect to Supabase SQL Editor as postgres
3. Create restricted role (podflow_app)
4. Grant schema usage
5. Grant table + sequence permissions
6. Construct the restricted connection string (DATABASE_URL)
7. Run migrations with ALEMBIC_DATABASE_URL
8. Re-grant permissions on newly created tables
9. Verify the restricted role works
```

---

## Step 1: Get the Admin Connection String

**Where:** Supabase Dashboard → green **`Connect`** button → **Session pooler** tab.

You get something like:

```
postgresql://postgres.tlyotvcxcwzmbgbuqohv:[YOUR-PASSWORD]@aws-0-ap-northeast-1.pooler.supabase.com:5432/postgres
```

**Why Session pooler (port 5432) and not Transaction pooler (6543)?**
Migrations execute DDL statements that require a persistent session. Transaction mode (`6543`) resets the session after each transaction and will break some migration statements (e.g., `SET` commands, advisory locks, prepared statements).

**Why the username `postgres.tlyotvcxcwzmbgbuqohv`?**
When connecting through the pooler, the username format is `[ROLE].[PROJECT-REF]`. The pooler uses the project ref to route the connection to the correct database instance.

Fill this into `.env`:

```env
ALEMBIC_DATABASE_URL=postgresql+psycopg://postgres.tlyotvcxcwzmbgbuqohv:[YOUR-PASSWORD]@aws-0-ap-northeast-1.pooler.supabase.com:5432/postgres
```

> The `+psycopg` suffix tells SQLAlchemy to use the psycopg driver. Without it, SQLAlchemy defaults to psycopg2, which may not be installed.

---

## Step 2: Open the SQL Editor

**Where:** Supabase Dashboard → left sidebar → **SQL Editor** (the `>_` icon) → **New query**.

This editor connects as the `postgres` role automatically, so you have the privileges needed to create roles and grant permissions.

---

## Step 3: Create the Restricted Role

```sql
create role podflow_app with login password 'your-strong-password';
```

### What each keyword does

| Keyword            | Meaning                                                                                   |
| ------------------ | ----------------------------------------------------------------------------------------- |
| `create role`    | Creates a new database role (a role with `login` is effectively a user)                 |
| `podflow_app`    | The role name. Convention: name it after the application, not the environment             |
| `with login`     | Allows this role to authenticate and open connections. Without it, the role cannot log in |
| `password '...'` | Sets the password used during authentication                                              |

### Choosing a good password

- Use a password manager or generate one: `openssl rand -base64 32`
- Avoid special characters that need URL-encoding if possible (or remember to encode them: `@` → `%40`, `#` → `%23`, `%` → `%25`)
- Store it in your `.env` only, never commit it

### What this role *cannot* do yet

At this point, `podflow_app` can **log in** but has **no access to any schema or table**. It's a blank slate. The next steps grant specific permissions.

---

## Step 4: Grant Schema Usage

```sql
grant usage on schema public to podflow_app;
```

### Why this is necessary

In PostgreSQL, permissions are layered:

1. **Schema-level**: Can the role "see" the schema at all?
2. **Table-level**: Can the role read/write specific tables?
3. **Column-level**: Can the role access specific columns? (optional, more granular)

`grant usage on schema public` answers question 1: it allows `podflow_app` to **look inside** the `public` schema. Without this, even if you grant table permissions, the role cannot access the tables because it cannot "enter" the schema.

> Think of it like a building: `usage on schema` gives the role a key to the building's front door. Table grants give keys to specific rooms inside.

---

## Step 5: Grant Table and Sequence Permissions

```sql
-- Table permissions (adjust based on your needs)
grant select, insert, update, delete on all tables in schema public to podflow_app;

-- Sequence permissions (for auto-incrementing IDs)
grant usage, select on all sequences in schema public to podflow_app;
```

### Why each permission

| Permission              | What it allows                        | Do you need it?                                     |
| ----------------------- | ------------------------------------- | --------------------------------------------------- |
| `select`              | Read rows                             | Almost always yes                                   |
| `insert`              | Add new rows                          | Yes for most apps                                   |
| `update`              | Modify existing rows                  | Yes for most apps                                   |
| `delete`              | Remove rows                           | Yes for most apps                                   |
| `usage` on sequences  | Call `nextval()` to get the next ID | Required if you use `SERIAL`/`IDENTITY` columns |
| `select` on sequences | Read the current sequence value       | Optional, but harmless                              |

### Why `on all tables in schema public`

This grants the permissions to **every table that currently exists** in the `public` schema. It's a convenience that avoids listing each table individually.

### ⚠️ Critical caveat: `on all tables` is a snapshot, not a rule

This is the most important thing to understand about this process:

> `grant ... on all tables in schema public` grants permissions **only to tables that exist at the moment the grant runs**. It does **not** automatically apply to tables created in the future.

If you run migrations *after* this grant, the new tables will **not** have permissions for `podflow_app` — and your app will start throwing `permission denied for table ...` errors.

**This is why Step 8 (re-granting after migrations) exists.**

### Why not use `alter default privileges`?

You might see advice to use:

```sql
alter default privileges in schema public grant select, insert, update, delete on tables to podflow_app;
```

This sets up a rule so future tables automatically get the grants. However, it only applies to tables created by **the same role that ran the `alter default privileges` command**. If your migrations run as `postgres`, and you set default privileges as `postgres`, it works. But it's easy to get wrong, and the explicit re-grant in Step 8 is more predictable for a learning setup.

---

## Step 6: Construct the Restricted `DATABASE_URL`

Take your admin connection string and change **only the username segment**:

**Before (admin):**

```
postgresql://postgres.tlyotvcxcwzmbgbuqohv:[PASSWORD]@aws-0-ap-northeast-1.pooler.supabase.com:5432/postgres
```

**After (restricted):**

```
postgresql+psycopg://podflow_app.tlyotvcxcwzmbgbuqohv:your-strong-password@aws-0-ap-northeast-1.pooler.supabase.com:5432/postgres
```

### What changed

| Segment  | Before                                       | After                                          |
| -------- | -------------------------------------------- | ---------------------------------------------- |
| Driver   | `postgresql://`                            | `postgresql+psycopg://`                      |
| Username | `postgres.tlyotvcxcwzmbgbuqohv`            | `podflow_app.tlyotvcxcwzmbgbuqohv`           |
| Password | `[PASSWORD]`                               | `your-strong-password` (the one from Step 3) |
| Host     | `aws-0-ap-northeast-1.pooler.supabase.com` | **unchanged**                            |
| Port     | `5432`                                     | **unchanged**                            |
| Database | `postgres`                                 | **unchanged**                            |

Fill this into `.env`:

```env
DATABASE_URL=postgresql+psycopg://podflow_app.tlyotvcxcwzmbgbuqohv:your-strong-password@aws-0-ap-northeast-1.pooler.supabase.com:5432/postgres
```

---

## Step 7: Run Migrations

In your terminal, from the `backend/` directory:

```powershell
.venv\Scripts\alembic upgrade head
```

This uses `ALEMBIC_DATABASE_URL` (the admin role) to create your tables. If it succeeds, your schema now exists on Supabase.

---

## Step 8: Re-Grant Permissions on New Tables

**This is the step that catches everyone.** After migrations run, the tables are brand new — and `podflow_app` has no permissions on them, because the grant in Step 5 only covered tables that existed at that time.

Go back to the **SQL Editor** and run the grants again:

```sql
grant select, insert, update, delete on all tables in schema public to podflow_app;
grant usage, select on all sequences in schema public to podflow_app;
```

> **Rule of thumb:** Every time you run a migration that creates a new table, re-run the grants. You can wrap this in a script or a post-migration hook if it becomes tedious.

---

## Step 9: Verify the Restricted Role Works

In the **SQL Editor**, you can test the role's permissions:

```sql
-- See what tables the role can access
set role podflow_app;
select * from users limit 1;   -- should succeed
reset role;
```

If you see rows (or an empty result, not an error), the permissions are working. If you see `permission denied`, go back to Step 8.

You can also verify the role **cannot** do admin things:

```sql
set role podflow_app;
drop table users;   -- should fail with "must be owner of table users"
reset role;
```

That failure is the point — the restricted role can read and write data but cannot destroy your schema.

---

## 🧠 Summary: The Mental Model

| Concept                   | Key takeaway                                                                                        |
| ------------------------- | --------------------------------------------------------------------------------------------------- |
| **Two roles**       | Admin (`postgres`) for migrations; restricted (`podflow_app`) for runtime                       |
| **Schema usage**    | `usage on schema` is the "front door key" — without it, table grants are useless                 |
| **Table grants**    | `on all tables` is a **snapshot**, not a rule — re-run after migrations                    |
| **Sequences**       | Needed for `SERIAL`/`IDENTITY` columns; easy to forget                                          |
| **Pooler username** | Format is `[ROLE].[PROJECT-REF]`; only the role part changes between admin and restricted strings |
| **Port 5432**       | Session mode, required for migrations; `6543` breaks DDL                                          |
| **URL-encode**      | Special characters in passwords must be percent-encoded                                             |

---

## 📋 Copy-Paste Checklist

```sql
-- 1. Create the role
create role podflow_app with login password 'your-strong-password';

-- 2. Grant schema access
grant usage on schema public to podflow_app;

-- 3. Grant table + sequence permissions (run AFTER migrations)
grant select, insert, update, delete on all tables in schema public to podflow_app;
grant usage, select on all sequences in schema public to podflow_app;
```

```env
# .env — admin (migrations only)
ALEMBIC_DATABASE_URL=postgresql+psycopg://postgres.[PROJECT-REF]:[ADMIN-PASSWORD]@aws-0-[REGION].pooler.supabase.com:5432/postgres

# .env — restricted (runtime only)
DATABASE_URL=postgresql+psycopg://podflow_app.[PROJECT-REF]:[APP-PASSWORD]@aws-0-[REGION].pooler.supabase.com:5432/postgres
```
