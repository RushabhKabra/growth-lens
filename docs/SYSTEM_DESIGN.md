# System design: Growth Lens

_Written 26 December 2026 against commit `0c16938`. Labels: [Confirmed] = measured or reproduced for this document, [Code] = read from the code but not reproduced, [Assumption] = a choice to check, [Unknown] = not known. **All five phases are built (0.17.0 to 0.21.0). Phase 5 is off unless it is set up.** Sections 1 to 3 describe the app before phase 1._

## Summary

**Keep the shape: one API, one web app, DuckDB, files.** It handled 30 times today's data in testing. The risks are not about scale. They are about a bad file, two jobs at once, one expensive question, and a lost disk.

These came first, and phase 1 fixed them:

1. **One mistyped year ruins every number.** One row dated 2027 instead of 2026 passed the file check, and 52-week sales went from $25.9M to $775. [Confirmed]
2. **An Assistant question can run without limit.** A permitted query was still running when the 25-second test ended. [Confirmed]
3. **Docker Compose doesn't keep the data.** Only accounts are on a volume. Uploads, tags and acknowledgements go when the container is replaced. [Code]
4. **Two rebuilds at once crash one of them.** This happened in 3 of 3 tries. [Confirmed]

## 1. Requirements

**What it must do:** load vendor files, check and reconcile them, serve about 20 analysis pages, answer questions in plain English, and produce the Monday report, buyer decks and BI exports.

| Quality | Target | Basis |
|---|---|---|
| Users | One company per deployment, up to 50 people, 10 at once | [Assumption] |
| Data | 120,000 fact rows today; design for 30 times that | [Confirmed] today, [Assumption] growth |
| Freshness | Weekly files, visible within 5 minutes of loading | [Assumption] |
| Page time | Under 1 s usually, under 3 s at worst, also just after a load | [Assumption] |
| Correctness | A bad file never replaces good numbers, and any figure can be traced to its files | Core promise of the tool |
| Loss | At most 1 day of uploads, tags and acknowledgements | [Assumption] |
| Recovery | Back within 1 hour | [Assumption] |

**Out of scope:** several companies in one deployment, live data, and writing back to retailer systems.

## 2. Capacity

Weekly files and a small team mean almost no traffic: 50 people opening 40 pages a day, at about 3 requests each, is 6,000 requests a day, or **0.2 a second** over an 8-hour day. Even 20 times that at 9 am on Monday is 4 a second. Request volume does not drive this design. Slow calculations and correctness do.

Measured on a 4-core machine with 15 GB of memory. [Confirmed]

| | Today | 10 times | 30 times |
|---|---|---|---|
| Fact rows | 121,000 | 1.2 million | 3.6 million |
| Rebuild | 1.8 s | 8.0 s | 22 s |
| Memory at the peak | 497 MB | 867 MB | 1,644 MB |
| Database file | 8 MB | 30 MB | 89 MB |
| Overview page | 0.24 s | 0.34 s | 0.46 s |
| Stores page | 0.49 s | 1.2 s | 1.8 s |
| **Promo planner, first time** | **17 s** | **22 s** | **23 s** |
| Promo planner, after that | under 0.01 s | under 0.01 s | under 0.01 s |

What this says:

- **More products are cheap.** 30 times the rows cost 12 times the rebuild time.
- **The planner is slow at any size.** It works per brand, segment and market, so its cost barely follows row count.
- **Memory is the first hard limit.** The free host has 512 MB, and rebuilding is already switched off there. A server that rebuilds needs 2 GB now and 4 GB at 30 times.

Limits of the test: one run per size, the three sizes ran at the same time, and growth came from copying products. More retailers, regions or brands would slow the planner, and that was not measured.

## 3. Today's design

```mermaid
flowchart LR
  V[Vendor files] --> HUB[Data hub or inbox]
  HUB --> UP[(uploads/ and raw/)]
  UP --> P[pipeline.py<br/>map, stage, model, check]
  P -->|swap file| DB[(growth_lens.duckdb)]
  P --> J[(JSON state<br/>issues, alerts, tags)]
  DB --> API[FastAPI, one process<br/>caches in memory]
  J <--> API
  API --> WEB[Next.js web server] --> B[Browser]
  DB --> R[Report, decks, BI export]
  DB --> M[MCP server]
```

**Worth keeping**

- The model is always rebuilt from raw files, so any fix can be replayed over history.
- The new model is built beside the old one and swapped in whole (`growthlens/pipeline.py:81`), so readers never see half a model.
- Cleaning rules live in readable SQL and leave flags.
- Assistant SQL runs read-only, with file access off and settings locked (`growthlens/nlq.py:67`).
- Roles are read on every request, so removing a person takes effect at once.

**What breaks**

| # | Weakness | Evidence |
|---|---|---|
| 1 | The calendar runs from the earliest to the latest week in the file (`sql/10_dimensions.sql:21`), and no check rejects a future week. The bad load also raised logged issues from 12 to 844, but nothing stopped it going live | [Confirmed] |
| 2 | Assistant queries have a 500-row cap but no time limit (`growthlens/nlq.py:366`). In the online demo that request also holds the one-at-a-time lock (`api/answers.py:44`), so one viewer could block every page that isn't already saved | Runaway query [Confirmed], demo blocking [Code] |
| 3 | `docker-compose.yml:20` keeps only `accounts` | [Code] |
| 4 | The rebuild lock works inside one process only (`growthlens/pipeline.py:66`), and both jobs use the same temporary file name. A scheduled job and the API can collide | [Confirmed] |
| 5 | After each load the caches are empty, and only a restart warms them. The first promo page took 13 s while others stayed at 0.1 s | [Confirmed] |
| 6 | Reading an upload blocks the whole API (`api/main.py:687`). A 2 MB Excel file froze it for 2.3 s, and the cap is 25 MB | [Confirmed] |
| 7 | The scheduled job examples in `ops/` run `make report`, which doesn't load the inbox. `make weekly` does | [Code] |
| 8 | Acknowledging an issue reads and rewrites a file with no lock (`growthlens/register.py:76`), so one made during a rebuild can be lost | [Code] |

## 4. Target design

```mermaid
flowchart TB
  V[Vendor files] --> HUB[Data hub or inbox]
  HUB --> C{File check<br/>with date limits}
  C -->|bad| Q[Held, with the reason]
  C -->|good| RAW[(Raw files, never edited)]
  RAW --> P[Rebuild<br/>one at a time, any process]
  P --> G{Publish check}
  G -->|fails| OLD[Old numbers stay live,<br/>person is told]
  G -->|passes| W[Work out the planner] --> S[(Snapshot<br/>model + caches)]
  S --> CUR[current: newest good snapshot]
  CUR --> API[FastAPI] --> WEB[Next.js] --> B[Browser]
  CUR --> R[Report, decks, BI, MCP]
  API <--> ST[(state.db<br/>issues, alerts, tags, audit)]
  RAW & ST -.nightly.-> BK[(Backup elsewhere)]
```

Same services, same languages, no new server. Three ideas are new: **check before publishing, numbered snapshots, and one small database for what people type in.**

### Who owns which data

| Data | Can it be rebuilt? | Store | Backup |
|---|---|---|---|
| Vendor files, product and store lists | No | Files, never edited | Nightly |
| Column mappings, company settings, aliases | No | Files | Nightly |
| Tags, acknowledgements, alert history, audit log | No | SQLite, `state.db` | Nightly |
| Accounts | No | Current accounts file | Nightly, only when the backup is encrypted |
| Model and caches | Yes | Snapshot folder, last 5 kept | Not needed |
| Reports and decks | Mostly | Files | Nightly, as a record of what was sent |

## 5. The parts that matter most

### Loading data safely

1. **Check the file.** Hold a file with any week in the future, or one that jumps more than 4 weeks past the data already loaded. Someone can approve a real gap. _Built (`growthlens/filecheck.py`, `holds`). The week in progress is allowed, and only market data is checked for gaps. A future date also stops the rebuild itself, so a file put straight in the folder can't get through._
2. **Take a lock that every process respects:** an operating-system file lock on `.build.lock`. It frees itself if the job dies. _Built, as `growth_lens.lock` beside the model. With the lock, one temporary name is enough._
3. **Build** the model exactly as now.
4. **Check the result before publishing.** Stop if the latest week is in the future, if sales for weeks already loaded move by more than 20%, or if issues more than triple. An analyst can override with a note in the audit log. [Assumption] The limits need tuning on real restatements. _Built (`growthlens/snapshots.py`, `problems`), with three additions: the latest week can't go backwards, a new week must be within a third to three times the retailer's usual week, and the issue count is ignored when a first file of a new kind arrives. Only items and retailers already loaded count as "moved"._
5. **Work out the planner,** then publish by switching `current` to the new snapshot in one step.
6. **If anything fails,** the old snapshot stays live and the new file goes back to where it came from, not left in `uploads/` where it would spoil the next rebuild too.

Rolling back means pointing `current` at an earlier snapshot, and holding the file that caused it. _Built: `growth_lens.duckdb` is the pointer, a link into `snapshots/`. Going back is on Data health, or `python -m growthlens.snapshots`. Files loaded since then move to `held/`, and return if you go forward again. It can't undo a change to a file in `raw/`._

**Cost:** a load takes 13 to 23 s longer, because the planner runs before publishing instead of when the first person opens the page. That makes a load about 15 to 20 s at today's size, which one request can carry. Past 30 s, move it to the background (phase 3). _Built early, at about 18 s (`growthlens/loads.py`). The app writes the load down in `state.db` and starts a separate program for it, rather than keeping a worker service running: there is nothing more to run, and the memory comes back when it ends. The page shows the step and can be closed. One load runs at a time, and a second is refused with the reason. If the program dies, the live numbers stay and the uploaded file goes back, because each file is written down before it is moved in. There is no cancel button._ _Since phase 4 a load of the demo takes about 7 s, or 3 s when the market data hasn't changed._

### The planner

_Built in phase 4, not as first planned._ The plan was to work out only the groups whose data changed. But a normal weekly market file adds a week to every brand, segment and market, so every group changes and nothing would be saved on the most common load. Profiling showed the time went on handling rows one at a time, not on the calculations. So:

- **The work is done in bulk.** One query reads every series (it was one query each), and switching, baselines and events are worked out on whole columns. The numbers are the same: every output was compared with the old code on three data sets, and the plain versions are kept in `tests/test_faster_planner.py` as the reference.
- **It is skipped when nothing it reads has changed.** A load of store sales, shipments or panel data takes over the live version's finished models (`growthlens/prebuild.py`, `_reuse`). Sales, products, retailers, calendar, weather, company settings and code all count as changes.

| Planner, worked out from nothing | Before | After |
|---|---|---|
| Demo: 10 markets, 260 series | 14 s | 5 s |
| 40 markets, 1,040 series | 57 s | 11 s |
| Load that doesn't touch market data | 14 s | 1.4 s |

[Confirmed] One run each on 4 cores, so treat them as rough. The 40-market data is the demo's, copied and varied. Time still grows with the number of series: extending the line, about 200 markets would take a minute.

### Caches

Caches are keyed today by the database file's modified time. Key them by snapshot number instead. Each request picks its snapshot once at the start, so a page can't mix old and new numbers when a load finishes halfway through. _Built (`growthlens/db.py`, `pinned`)._

No Redis: there is one API process, and the caches are a few megabytes.

### Assistant questions

The guard decides what a query may touch. It also needs limits on what it may spend:

| Limit | Value | How |
|---|---|---|
| Time | 10 s | A timer calls DuckDB's `interrupt()`, tested on the runaway query above |
| Memory | 512 MB, or less on the free host | Set before the settings are locked |
| At once | 2 | A counter; others get "busy, try again". One per person can wait until somebody hogs both |
| Rows | 500 | Already there |

_Built (`growthlens/nlq.py`, `run_limited`)._ The MCP server and the page share these limits, but each is its own program, so each has its own two places. `GL_ASK_SECONDS` changes the time.

### Why not Postgres?

| | DuckDB snapshots + SQLite | Postgres for everything |
|---|---|---|
| Speed on these queries | Measured, fast enough at 30 times | [Unknown], and it is not a column store |
| Rebuild and swap | One file | Schema swaps or partitions |
| Several API servers | Needs a shared copy of the snapshot | Easy |
| Running it | Nothing to run | A server to patch, back up and pay for |
| Work to move | Small | The SQL uses DuckDB features throughout |

**Choice: DuckDB and SQLite.** Look again if more than one API server is ever needed.

### More than one API server

_Built in phase 5 (`growthlens/shared.py`), and off unless `GL_STATE_URL` is set. [MORE_SERVERS.md](MORE_SERVERS.md) has the steps and what happens when each part fails._

DuckDB stays. Only the small things people type in move to Postgres, because that is what several servers must agree on. The analysis SQL is unchanged.

- **The lock is in Postgres,** because file locks can't be relied on across machines. It goes when its holder's connection does, so a dead server can't leave it stuck. The live version is changed over that same connection, so a server that has lost the lock can't publish.
- **Postgres names the live version.** A link in a network folder can look old for a while, and then a page could show old numbers after a load.
- **Each server reads its own copy** of the version, so pages don't depend on the speed or the locks of the shared folder.

The balancer is HAProxy. nginx was tried first and failed pages when a server's network was cut, because it gave up when its list of servers changed during a retry. HAProxy lost none in 3,697 pages while servers were killed or cut off eight times. [Confirmed]

| API servers on one machine | Pages a second | Usual page | Slowest 5% |
|---|---|---|---|
| 1 | 10 | 0.8 s | over 2.2 s |
| 2 | 22 | 0.4 s | over 0.9 s |
| 3 | 29 | 0.3 s | over 0.7 s |

[Confirmed] Ten requests at once without a pause, a mix of eight pages, demo data, 12 seconds each, one run, 4 cores. Treat them as rough: an earlier run gave 11, 30 and 41 pages a second. Python can use little more than one core for each server, which is why a second one helps even on the same machine. Ten people reading pages ask for far less than this. [Unknown] Several machines with a network folder: not tried.

## 6. When things go wrong

"Before" is before phase 1. Rows marked * are now as in the last column; the others were fixed in phase 2 (a load dying halfway: phase 3), except the last. The backup and the alert only happen once the jobs in `ops/crontab.example` are scheduled.

| Failure | Before | Target |
|---|---|---|
| File with a wrong date * | Goes live | Held with the reason |
| Rebuild fails from the Data hub | File goes back, old model stays | Same |
| Rebuild fails from the inbox * | Old model stays, but the file remains in `uploads/` [Code] | Files go back to the inbox |
| Two rebuilds at once * | One crashes | The second waits |
| Runaway question * | Runs without limit | Stopped at 10 s |
| Container replaced * | Uploads and tags lost | Kept on a volume |
| Disk lost | Everything lost | Restored from last night |
| Load dies halfway | Old model stays, but the file remains in `uploads/` | Old model stays, the file goes back, and the page says so |
| Monday job never runs | Nobody is told | Alert by 08:00 if there is no new report |
| API down | Pages fail | Same with one server, which is acceptable for this use, and restarts are automatic. With several, another answers |

**Watch four things:** age of the live snapshot, result and length of the last load, slowest pages, and whether the Monday report exists. `/api/health` says only that the process is alive, so `/api/ready` gives the snapshot number, its age, the last load and whether the Monday report is late. `make watch` turns the same facts into an alert. Slowest pages aren't recorded yet.

**Security:** sign-in, roles, the API key and the per-visitor lockout stay as they are. Keep one deployment per company, since separate folders are a stronger wall than a filter in every query. Real data needs an encrypted disk, HTTPS, and nothing sent to an outside AI service without the owner's agreement.

## 7. Plan

| Phase | Work | Start when |
|---|---|---|
| **1. Stop wrong numbers and loss (built)** | Date limits on files. Time limit on questions. Lock across processes. Data volume in Compose. Uploads read off the main loop. `make weekly` in the scheduled jobs | Done |
| **2. Safe publishing (built)** | Publish check, snapshots with rollback, planner worked out before publishing, `state.db`, nightly backup with a practised restore, `/api/ready` and the Monday alert | Done |
| **3. Background loads (built)** | A separate program for each load, with progress on the page | Done |
| **4. Faster planner (built, differently)** | Do the work in bulk instead of row by row, and skip it when a load changed nothing the planner reads | Done |
| **5. More API servers (built, off by default)** | Versions in a shared folder, state in Postgres | Turn it on when one server can't keep pages under 3 s, or downtime becomes unacceptable |

Phase 5's tests are in `tests/test_more_servers.py`, which runs two real servers and kills one during a load, and `scripts/compose_two_servers.sh`. Phase 3's tests are in `tests/test_loads.py`. Phase 2's are in `tests/test_versions.py`. Phase 1's are in `tests/test_safe_loading.py`, and `scripts/compose_keeps_data.sh` replaces the container and checks that a tag and a report are still there.

## 8. What not to build

| Idea | Why not |
|---|---|
| Kafka or streaming | Files arrive weekly |
| Spark or a cloud warehouse | 3.6 million rows rebuild in 22 s on one machine |
| Microservices | One small codebase, with no part that needs to scale alone |
| Redis | One process, small caches |
| Kubernetes | Two containers |
| Several companies in one database | One missed filter would show a client's data to its competitor |

## 9. Open questions

1. How many people will use it, and from how many offices?
2. How large is a real vendor export? No real file has been tried yet.
3. Do vendors restate history, and by how much? This sets the publish limits.
4. Where may the data be stored, and for how long, under the retailer agreements?
5. Is a day of lost tags and uploads acceptable?
