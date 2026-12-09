#!/usr/bin/env bash
# Generates a throwaway lab CA and one server cert valid for all resolver hostnames.
# Usage: scripts/gen-certs.sh [--force]
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p certs && cd certs

if [[ -f server.crt && "${1:-}" != "--force" ]]; then
  echo "certs/ already populated (use --force to regenerate)"; exit 0
fi

openssl ecparam -name prime256v1 -genkey -noout -out ca.key
openssl req -x509 -new -key ca.key -sha256 -days 365 -subj "/CN=dns-lab-ca" -out ca.crt

openssl ecparam -name prime256v1 -genkey -noout -out server.key
openssl req -new -key server.key -subj "/CN=dns.lab.test" -out server.csr

cat > san.cnf <<EOT
subjectAltName = DNS:dns.lab.test,DNS:resolver-classic,DNS:resolver-dot,DNS:resolver-doh,DNS:resolver-doq,DNS:localhost,IP:127.0.0.1,IP:172.30.0.11,IP:172.30.0.12,IP:172.30.0.13,IP:172.30.0.14
basicConstraints = CA:FALSE
keyUsage = digitalSignature
extendedKeyUsage = serverAuth
EOT

openssl x509 -req -in server.csr -CA ca.crt -CAkey ca.key -CAcreateserial \
  -out server.crt -days 365 -sha256 -extfile san.cnf

# Lab-only: keys must be readable by non-root users inside containers
chmod 644 ./*.key ./*.crt
rm -f server.csr san.cnf ca.srl
echo "Generated lab certs in certs/ (never commit them)"
