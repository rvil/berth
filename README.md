# berth

Local port + database allocator for parallel agent sessions on one machine.

Several agent sessions run in parallel, one per repo clone. They collide on
dev-server ports and share databases they should not share, on a
memory-constrained Mac where every long-running process has to justify
itself. Berth gives each clone an exclusive port and Postgres database,
allocated through plain files — no daemon, no broker, no Docker.

## How it works

The unit of allocation is a **repo clone path**: one clone = one session =
one lease. `berth claim`, run once from a repo root, hashes the clone's path
into a port range (8100–8299 by default), probes for a free port, creates the
database, and writes `PORT` and `DATABASE_URL` into the repo's `.env`
(merging with existing keys). The repo's dev tooling reads those two
variables and nothing else changes.

State is one JSON file per port under `~/.berth/leases/`, created with
`O_CREAT|O_EXCL` — atomic file creation is the entire locking story. Port
choice is deterministic, so the same clone re-claims the same port after a
reboot and a stale `.env` usually stays correct. Before writing a lease,
berth actually binds the port: the lease directory only knows about
cooperating processes, and plenty of things on a laptop use ports without
asking.

Databases live in the **shared host Postgres**, one database per lease,
named `<project>_<slug>`. A database inside a shared instance costs a few MB
of catalog and effectively zero incremental RAM — unlike per-agent Postgres
in Docker, which on macOS means a multi-GB VM plus 50–100 MB per instance.
Databases are created empty; the app decides how to populate them
(migrations, seeds, whatever the repo does).

## Commands

```
berth claim              # from a repo root: allocate port + db, write .env
berth release [--drop]   # free the lease; --drop also drops the database
berth ls                 # every lease, and whether anything is listening
berth reap [--dry-run]   # stop idle servers, release deleted clones
```

## Cleanup

Reaping is by **idleness, not age** — an age-based kill eventually takes out
the session you are actively using. If nothing under a clone (files, git
index) has been modified in `idle_hours` (default 2), whatever is listening
on its leased port is stopped. The lease and database are untouched:
recovery is restarting the dev server, same port, same data.

Deleting a clone is the natural end of a session, so `reap` treats a missing
path as an implicit release: the listener is stopped and the port freed.
**Databases are never dropped automatically** — a dropped database is
unrecoverable work from an unfinished branch. Only `berth release --drop`
removes one.

Run the reaper on a schedule with launchd:

```
make install-launchd     # runs `berth reap` every 30 minutes
```

## Install

```
make install             # symlinks berth into ~/.local/bin
make test                # stdlib unittest, no postgres needed
```

Requires Python 3.10+ and the Postgres client tools (`psql`, `createdb`) on
PATH, talking to a local Postgres as the current user.

Configuration is optional, in `~/.berth/config.json`:

```json
{
  "port_range": [8100, 8299],
  "idle_hours": 2,
  "database_url": "postgresql://localhost:5432/{db}"
}
```

## Telling agents about it

Add this to the user-level instruction file each agent reads
(`~/.claude/CLAUDE.md` for Claude Code, `~/.codex/AGENTS.md` for Codex):

```markdown
## Dev servers and databases: berth

Before starting a repo's dev server for the first time in a clone, run
`berth claim` from the repo root. It writes PORT and DATABASE_URL into the
repo's .env; use those instead of default ports or shared databases. It only
needs to run once per clone — the port and database are stable after that.

Idle dev servers are stopped automatically after ~2 hours of no repo
activity. If a server you started earlier is gone, that is expected: just
start it again. The port and database are unchanged.
```

## What this is not

- **Not an enforcement layer.** A rude process can still grab any port.
  Cooperative by design; the bind-check keeps us honest against
  non-participants.
- **Not multi-machine.** The lease directory is this Mac.
- **Not a process supervisor.** Berth allocates and reaps; starting servers
  is the agent's job.
