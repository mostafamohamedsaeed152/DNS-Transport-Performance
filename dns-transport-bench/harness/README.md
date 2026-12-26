# Measurement harness

Owner: Python / data-analysis member.

- `smoke_test.py` – one query per transport, checks everything is wired up.
- `bench.py` – N queries per transport in cold and warm mode, one CSV row per query
  into `/results`. Also the library the dashboard imports, so the dashboard and the
  report measure with the same code.
- `overhead.py` – packets and bytes per query, counted from a tcpdump capture.

Analysis lives in the report and in the dashboard rather than in a separate script.

Inside the client container this folder is mounted at `/harness`, results at `/results`.
The dashboard mounts it read-only and puts it on `PYTHONPATH`.
