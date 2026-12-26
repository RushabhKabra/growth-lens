---
name: system-design
description: Design or review the architecture of a system, from requirements to a phased plan. Use when asked for a system design, an architecture review, a scaling or capacity plan, "what breaks first", or whether to add a database, queue, cache or service.
---

# System design

Produce a design somebody can act on: grounded in the real code, sized with measured numbers, and no bigger than the problem.

## Steps

1. **Read the system first.** Find the data flow, every place state is written, every lock and cache, how it is deployed, and what past decisions say (here: `DECISIONS.md`). Don't design from the README alone.
2. **Fix the scope.** Who uses it, how many, how much data, how fresh, how much loss and downtime is acceptable, and what is out of scope. Label each number [Confirmed], [Assumption] or [Unknown].
3. **Estimate, then measure.** Do the arithmetic for rows, bytes and requests. Then time the real code at 1x, 10x and 30x data in a throwaway folder (`GL_DATA_DIR`), never on the user's data. Say what the test does not cover.
4. **Try to break it.** For each write path ask: what if two run at once, it stops halfway, the input is wrong, or the disk is lost? For each read path: what if it is slow, or deliberately expensive? Reproduce what you can, and say which risks are only read from the code.
5. **Draw the high-level design.** One diagram, the main flows, the data model, and who owns each piece of state.
6. **Go deep on the two or three parts that decide success.** Give the options, the choice and what it costs.
7. **Plan in phases.** Order by harm prevented per effort. Give every later phase a measurable trigger, so nothing is built early.
8. **Say what not to build**, and why.

## Rules

- The simplest design that meets the numbers wins. Kafka, Redis, sharding or microservices need a number that demands them.
- Prefer changing what exists over replacing it.
- Every claim about behaviour needs a file and line, a measurement, or a label saying it is a guess.
- Never present a proposal as if it were built.

## Which topics to check

| If the system has | Check |
|---|---|
| Rebuilt or derived data | Atomic publish, validation before publish, rollback, recalculation from raw files |
| Several writers | Locks that work across processes, safe repeats, lost updates |
| Expensive reads | Precomputing, cache keys, many requests missing the cache together |
| User-written queries | Time, memory and concurrency limits, not only permissions |
| Scheduled jobs | Overlap, partial failure, retries, noticing that a run never happened |
| Sign-in | Rate limits, session expiry, roles checked on the server |
| Money figures | Reconciliation, audit trail, reproducible results |

## Output

`docs/SYSTEM_DESIGN.md`: summary, requirements, measured capacity, current design, target design, deep dives, failure table, phased plan, what not to build, open questions.

The method follows the usual interview framework (scope, high-level design, deep dive, wrap-up). Background reading: [system-design-notes](https://github.com/liquidslr/system-design-notes), notes on Alex Xu's *System Design Interview*. Link to it; it has no licence, so don't copy from it.
