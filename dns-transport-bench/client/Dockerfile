# Stage 1: build `q`, a multi-protocol DNS client (supports DoT/DoH/DoQ)
FROM golang:bookworm AS qbuild
RUN go install github.com/natesales/q@latest

# Stage 2: client toolbox
FROM python:3.12-slim-bookworm
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      knot-dnsutils dnsutils curl iproute2 iputils-ping tcpdump ca-certificates \
 && rm -rf /var/lib/apt/lists/*
COPY --from=qbuild /go/bin/q /usr/local/bin/q
COPY harness/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
WORKDIR /harness
