# Production plan (proposed)

The next stage after the college-project build: the same product, run as a production AI service.
Nothing here is a requirement yet. A new service becomes one when it is recorded in
[design.md](design.md) section 10.

## Target architecture

```mermaid
flowchart LR
    U[Browser] --> G[Gateway: Traefik]
    G --> W[Next.js]
    G --> A[FastAPI]
    U -->|signed URL| S[(Object storage)]
    A --> P[(PostgreSQL + pgvector)]
    A --> R[(Redis)]
    A --> S
    P -->|outbox| K[Workers]
    K --> S
    K --> N[(Neo4j)]
    K --> M[(MongoDB)]
    K --> L[Model provider]
    A --> N
    A -.-> O[OpenTelemetry]
    K -.-> O
    O --> D[Prometheus, Loki, Tempo, Grafana]
```

## What each part is for

| Part | Job | Why it is there |
|:--|:--|:--|
| Traefik gateway | TLS, routing, rate limits, body limits, request ids | one public door; the API still verifies every token |
| PostgreSQL + pgvector | the only source of truth; vectors | built |
| Object storage | documents and photos, signed URLs | built; needs a real bucket |
| Redis | shared rate limits, caches, the work stream | the rate limit is in one process's memory today, so a second API copy breaks it |
| Neo4j | relations between cases, places, assets, departments, documents and precedents | multi-hop questions, below |
| MongoDB | one record for each AI run: prompt version, model, tokens, latency, passages used, officer's verdict | varied shapes, written often, read for evaluation |
| OpenTelemetry and Grafana stack | metrics, logs, traces, alerts | see what is slow or failing |

At one municipality's size, PostgreSQL could do the graph and AI-record jobs. Neo4j and MongoDB are
in the plan to meet the owner's aim of a full production stack; each gets one narrow job, so either
can be removed without losing data that matters.

### Graph questions

- Which assets or streets fail repeatedly, across departments?
- Which new reports are probably one underlying fault (a burst main causing road damage)?
- For a new case, which SOPs and past fixes apply to this kind of asset in this area (graph-guided
  retrieval)?
- Which departments hand cases to each other, and where do they wait?

The graph is a copy built from PostgreSQL events and can be rebuilt from scratch. It needs data the
app does not collect yet: an asset or street for each case. It holds ids and categories, not report
text or names.

## Rules that hold in every phase

- PostgreSQL decides. Redis, Neo4j and MongoDB may be emptied and rebuilt or lost.
- A change and its event are written in one transaction (outbox); consumers are safe to repeat.
- If Redis, Neo4j, MongoDB or the model is down, citizens can still submit and officers can still
  resolve.
- No complaint text, token or email in logs, traces or metrics.
- Officers approve AI text before a citizen sees it.

## Phases

| # | Phase | Contents | Done when |
|:--|:--|:--|:--|
| P0 | Finish the project build | browser push, script security policy, citizen-to-commissioner run | the current plan is complete |
| P1 | Containers and CI | Dockerfiles for web, API, worker; one Compose stack; image and dependency scans; migrations as a release step | a clean machine starts everything with one command; CI runs all tests |
| P2 | Observability | OpenTelemetry, dashboards, alerts, health and readiness checks | one request can be followed from gateway to database to model |
| P3 | Gateway and Redis | Traefik, shared rate limits, caching, two API copies | limits hold across copies; one copy can stop with no errors to users |
| P4 | Events and workers | outbox, Redis Streams, separate ingestion, triage and push workers, dead-letter queue | a killed worker loses nothing and repeats nothing visible |
| P5 | AI engineering | run records in MongoDB, versioned prompts, evaluation sets as a CI gate, hybrid search with reranking, model fallback, prompt-injection tests | a change that lowers retrieval or triage scores fails CI |
| P6 | Knowledge graph | asset model, graph projection, the four questions, graph-guided retrieval | graph retrieval beats vector-only on a fixed question set, or is switched off |
| P7 | Load and resilience | k6 scenarios, stubbed model, failure drills, tuning | the targets below are met and written down |
| P8 | Production release | cloud deployment, secrets manager, backups and a restore drill, runbooks, retention and deletion | a restore has been tried; a release can be rolled back |

Observability comes early so that later phases can be measured.

## Targets (proposed)

| Measure | Target |
|:--|:--|
| Availability of submit and view | 99.5% a month |
| API reads and writes without a model call, 95th percentile | under 500 ms |
| Case submission, 95th percentile | under 4 s (it may call the model for duplicates) |
| Triage finished after submission, 95th percentile | under 2 minutes |
| Load test | 200 concurrent users for 30 minutes, errors under 0.5% |
| Recovery | lose at most 15 minutes of data; restore within 2 hours |

AI is also measured: retrieval hit rate, how often officers edit drafts or override triage, tokens
and cost per case, and provider errors.

## Before real citizens

- A paid or self-hosted model: the free Gemini tier may keep and review what it receives.
- A written rule for keeping and deleting personal data.
- A security review and a penetration test.

## Decisions for the owner

| Question | Suggested |
|:--|:--|
| Where does it run? | one cloud VM with Docker Compose first; no Kubernetes until one machine is not enough |
| Managed or self-run databases? | managed PostgreSQL; the others in containers |
| Budget | needed before P8: hosting and a paid model both cost money |
| Real asset or street data | needed before P6 |

The local Docker installation is broken at present and must work before P1.
