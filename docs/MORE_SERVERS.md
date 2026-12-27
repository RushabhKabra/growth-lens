# More than one API server

_Phase 5 of [SYSTEM_DESIGN.md](SYSTEM_DESIGN.md). Most deployments don't need this: one server is simpler, has nothing extra to run, and is the default._

Use it when pages are slow with many people on at once, or when the app has to stay up if one server fails.

## What is shared

| What | One server | Several servers |
|---|---|---|
| Tags, issues, alerts, activity log, the running load | `data/state.db` | Postgres |
| Accounts, and the count of wrong passwords | `users.json`, and memory | Postgres |
| One rebuild at a time | A file lock | A Postgres lock |
| Which version is live | A link in the data folder | Postgres, with the link as a fallback |
| Vendor files, versions, datasets, reports, exports | The data folder | The same folder, shared by all servers |
| The model that pages read | The data folder | Each server's own copy, made when a version goes live |

## On one machine, with Docker

1. In `.env`, set `GL_POSTGRES_PASSWORD` (letters and digits only) and `GL_API_SERVERS`, for example `2`.
2. Back up first, and copy the backup out of the container:

   ```bash
   docker compose exec -e GL_BACKUP_DIR=/tmp/backup -e GL_BACKUP_PASSWORD="a long password" api python -m growthlens.backup
   docker compose cp api:/tmp/backup ./backup
   ```

3. Start it:

   ```bash
   docker compose -f docker-compose.yml -f docker-compose.servers.yml up --build -d
   ```

The first start brings over tags, history and accounts from the files, and renames those files to `*.imported`. Add people with the same two `-f` files and `exec api python -m growthlens.auth add NAME`.

This gives more pages a second, and survives an API server crashing. It doesn't survive the machine failing: Postgres, the balancer, the website and the disk are all still on it.

## On several machines

[Assumption] Built for this, but only tried on one machine. You need:

- **A folder every server can read and write, under the same path** (NFS, Amazon EFS, Azure Files). Put `GL_DATA_DIR` there, and the reports and exports folders too for the demo company. A real company's reports are already inside its data folder.
- **A Postgres database for this deployment only.** Two companies must never share one. Connect directly, not through a pooler in transaction mode, or the lock doesn't hold. Use encryption: add `?sslmode=require` to the address.
- **A balancer** that can send any request to any server. People don't need to stay on one.
- On every server: the same `GL_STATE_URL`, `GL_SESSION_SECRET` and `GL_API_KEY`, the same version of the code, and the same time zone.

`GL_LOCAL_DIR` is where a server keeps its copies of the model (default `~/.cache/growth-lens`). It must be on that server's own disk. Up to five versions are kept there.

## When something fails

| Failure | What happens |
|---|---|
| An API server stops | The balancer asks another, and the page takes a second longer. A request that changes something isn't sent twice, so the person may have to press again |
| An API server loses its network | The same, but pages it was working on can take about 7 seconds |
| The server running a load stops | The live numbers stay. Within about 30 seconds the others say so, and the file goes back |
| A server loses Postgres during a load | It can't publish. The load fails and can be tried again |
| Postgres is down | With sign-in on, nobody gets in until it is back, because roles are checked on every request. With sign-in off, pages still show numbers. Loading data, tags and the activity log don't work either way |
| The shared folder is lost | Restore last night's backup |

## Backups, and going back to one server

A backup works as before, and includes what is in Postgres. Run it from one server only. Accounts are included only when `GL_BACKUP_PASSWORD` is set.

To go back to one server, or to move to a new database: make an encrypted backup, restore it into a new folder, and start on that folder. With `GL_STATE_URL` empty the app uses the files. With a new, empty database it brings them over again. Don't point a restored folder at the old database, which would still hold the newer tags and history.

## Limits

- Each server has its own two places for Assistant questions, so two servers can run four at once.
- Updating with Compose restarts all API servers together, so pages stop for a few seconds.
- The online demo can't use this: it keeps its answers in one server's memory, and refuses to start with `GL_STATE_URL` set.
