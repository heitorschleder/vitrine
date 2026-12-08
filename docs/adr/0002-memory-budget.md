# 0002 — A memory limit for every container, and a lite mode

- Status: accepted
- Date: 2026-12-08

## Context and problem

On 2026-12-07 the four showcases plus Ollama on the host ran out of memory in Docker Desktop's default
8 GB VM. The kernel killed a Java process, Prosa's Postgres crashed and restarted in a loop, and the
agent answered `503 Database unavailable`. No container had a limit and no JVM heap was capped, so
each Spring Boot service could grow to a quarter of the VM, OpenSearch reserved a 512 MB heap and Kafka
its 1 GB default.

## Considered options

1. **Ask for more memory** in the README. It moves the problem to every reader, and one runaway
   container can still kill the others.
2. **Limits per container, heaps sized from them**, in each showcase's own compose file.
3. **Drop services from the demo.** The observability stack is the only part nothing else depends on.

## Decision

Option 2 everywhere, and option 3 as an opt-in (`./demo up --lite`).

Limits were set from `docker stats` with everything up, then checked under a copilot answer, a seed
round and a 30-second k6 run; any container above 85 % of its limit at peak got more room.

| Container | Limit | Heap / note |
|---|---|---|
| Spring Boot services | 512 MB (Vintém payments 640 MB) | `-XX:MaxRAMPercentage=60` |
| Kafka (Vintém, Balaio) | 640 MB | `KAFKA_HEAP_OPTS=-Xms256m -Xmx256m` |
| OpenSearch | 768 MB | `-Xms256m -Xmx256m`; catalog search still answers |
| Postgres | 256 MB (Prosa with pgvector: 384 MB) | ~40 MB each, except Vintém's (three databases): ~150 MB after the load test; shared buffers fill over time |
| Redis | 64 MB | |
| Next.js and Python services | 256 MB | |
| Grafana, Prometheus | 256 MB | |
| Tempo | 384 MB | `GOMEMLIMIT=300MiB`: Go's lazy GC reached the cap under load without it |
| Prosa's bundled Ollama | none | runs the 7B model when the host has no Ollama |

`--lite` leaves Vintém's Grafana, Tempo and Prometheus out of `up --wait` and stops them if a previous
run started them. Payments keeps working; its span exporter logs that Tempo is unreachable.

## Consequences

- Measured peak: 4.6 GB for everything, 4.0 GB with `--lite`, in an 8 GB VM, with Ollama on the host.
  Prosa's bundled Ollama adds about 5 GB when it runs the chat model. The limits add up to
  about 9.4 GB, more than the VM, because they are ceilings for one container, not reservations.
- A service that outgrows its limit is killed alone (exit 137) instead of taking a neighbour down. The
  services have no restart policy, so it stays down until `./demo up` runs again; the numbers above
  are the place to start if that happens. The tightest at peak were Tempo before `GOMEMLIMIT`, then
  OpenSearch (79 %) and Vintém's Postgres (58 %).
- Limits live in each showcase's compose file, so they also apply when a showcase runs alone.
