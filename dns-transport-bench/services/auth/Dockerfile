FROM debian:bookworm-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends nsd \
 && rm -rf /var/lib/apt/lists/*
COPY nsd.conf /etc/nsd/nsd.conf
COPY bench.test.zone /etc/nsd/bench.test.zone
EXPOSE 53/udp 53/tcp
CMD ["nsd", "-d", "-c", "/etc/nsd/nsd.conf"]
