# DoQ front-end

DoQ (RFC 9250) is served by [AdGuard dnsproxy](https://github.com/AdguardTeam/dnsproxy)
(`adguard/dnsproxy` image), configured via `command:` in `docker-compose.yml`.
It forwards plain DNS to `resolver-classic`.

Owner: DoT + DoQ owner. If a native DoQ resolver is added later (e.g. a newer Unbound or
CoreDNS build), put its config here.
