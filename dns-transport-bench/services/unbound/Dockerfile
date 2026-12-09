FROM debian:bookworm-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends unbound ca-certificates \
 && rm -rf /var/lib/apt/lists/*
# Config is bind-mounted at /etc/unbound/unbound.conf by docker-compose
EXPOSE 53/udp 53/tcp 853/tcp 443/tcp
CMD ["unbound", "-d", "-c", "/etc/unbound/unbound.conf"]
