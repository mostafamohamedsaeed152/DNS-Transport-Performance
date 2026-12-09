#!/usr/bin/env bash
# Run from the repo root, with the stack up (make up).
set -euo pipefail
C="docker compose exec -T client"
echo "== classic (dig) ==";  $C dig +short @resolver-classic host1.bench.test
echo "== DoT (kdig) ==";      $C kdig +short +tls +tls-ca=/certs/ca.crt +tls-hostname=resolver-dot @resolver-dot host1.bench.test
echo "== DoH (kdig) ==";      $C kdig +short +https=/dns-query +tls-ca=/certs/ca.crt +tls-hostname=resolver-doh @resolver-doh host1.bench.test
echo "== all transports (python) =="; $C python smoke_test.py
