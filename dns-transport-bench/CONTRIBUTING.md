# Team workflow

- `main` is protected: no direct pushes, merge through pull requests (1 review).
- Branch naming: `feat/<area>-<short-desc>` (e.g. `feat/doh-config`, `feat/harness-bench`).
- Keep PRs small and describe what you tested (`make smoke` output is great evidence).
- Never commit certs, keys, or raw results (see `.gitignore`).

## Ownership

| Area | Folder(s) | Owner |
|------|-----------|-------|
| Classic DNS + Docker Compose orchestration | `docker-compose.yml`, `services/unbound/classic.conf`, `services/auth/` | Mostafa |
| DoT + DoQ | `services/unbound/dot.conf`, `services/doq/` | _member 3_ |
| DoH | `services/unbound/doh.conf` | _member 4_ |
| Measurement harness + analysis | `harness/`, `results/` | _member 2_ |
