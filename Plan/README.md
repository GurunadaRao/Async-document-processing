# Container files for the production plan

The plan is in [../docs/production-plan.md](../docs/production-plan.md). **These files have not been
built or run**: Docker on the development machine is broken.

| File | Contents | Used by the app today |
|:--|:--|:--|
| `compose.yml` | gateway, web, API, worker, escalation, PostgreSQL, storage stand-in | yes |
| `compose.data.yml` | Redis, Neo4j, MongoDB | no |
| `compose.observability.yml` | OpenTelemetry collector, Prometheus, Loki, Tempo, Grafana | no |
| `compose.load.yml`, `load/` | a k6 smoke load test | on demand |

From the repository root, after copying `.env.example` to `.env` here:

```bash
docker compose --env-file Plan/.env -f Plan/compose.yml up --build
```

Then open `http://localhost:8080` and add that domain to Firebase's authorised domains if it is not
there. Add `-f Plan/compose.data.yml -f Plan/compose.observability.yml` for the other services;
Grafana is on `http://localhost:3001`.

## Not ready for public use

- There is no TLS. Add a certificate at the gateway before exposing it, and change the storage
  setup origin to the public address.
- The storage stand-in keeps nothing and checks no signatures. Use a real bucket: set `S3_ENDPOINT_URL`,
  `S3_REGION` and real keys, and remove the `storage` services.
- Image versions are fixed by tag, not digest, and have not been scanned.
