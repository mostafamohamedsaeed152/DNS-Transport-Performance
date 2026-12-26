# Experiments

Owner: DoT + DoQ member.

One-off scripts that answered a question and are kept as evidence. Nothing here is part
of the harness or the dashboard, and nothing imports from it.

- `one_dot.py` - opens ONE new DoT connection, sends one query and closes. It is what
  found the Unbound delayed-ACK stall in cold DoT (the caveat in the README).

The client container only mounts `harness/`, `results/` and `certs/`, so a script has to
be copied in before it runs:

```bash
docker compose cp experiments/one_dot.py client:/harness/one_dot.py
docker compose exec client python one_dot.py
```
