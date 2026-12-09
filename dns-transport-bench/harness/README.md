# Measurement harness

Owner: Python / data-analysis member.

- `smoke_test.py` – one query per transport, checks everything is wired up.
- Next: `bench.py` (N queries per transport, cold vs warm connection, CSV into `/results`),
  then `analyze.py` (plots + stats).

Inside the client container this folder is mounted at `/harness`, results at `/results`.
