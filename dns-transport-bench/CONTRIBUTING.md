# Team workflow

- `main` is protected: no direct pushes, merge through pull requests (1 review).
- Branch naming: `feat/<area>-<short-desc>` (e.g. `feat/doh-config`, `feat/harness-bench`).
- Keep PRs small and describe what you tested (`make smoke` output is great evidence).
- Run `make test` before pushing: it covers the dashboard dataset cleaner (`tests/`).
- Never commit certs, keys, or raw results (see `.gitignore`). The one exception is
  `results/reference/`, which holds the runs the report quotes.

## Ownership

| Area | Folder(s) | Owner |
|------|-----------|-------|
| Classic DNS + Docker Compose orchestration | `docker-compose.yml`, `services/unbound/classic.conf`, `services/auth/` | Mostafa |
| DoT + DoQ | `services/unbound/dot.conf`, `docker-compose.yml` (resolver-doq), `docs/doq-frontend.md` | _member 3_ |
| DoH | `services/unbound/doh.conf` | _member 4_ |
| Measurement harness + analysis | `harness/`, `results/` | _member 2_ |
| Dashboard (API, page, datasets) | `dashboard/` | _to agree_ |
| Tests | `tests/` | _to agree_ |
