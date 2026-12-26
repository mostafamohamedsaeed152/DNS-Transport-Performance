"""Open ONE new DoT connection, send one query, close. Used for packet captures.

This is the one-off experiment that found the Unbound delayed-ACK stall in cold DoT
(Unbound sends two TLS session tickets, then waits for the client's ACK). It is kept
as evidence in experiments/, not as part of the harness.

The client container only mounts harness/, results/ and certs/, so copy the file in
before running it:

    docker compose cp experiments/one_dot.py client:/harness/one_dot.py
    docker compose exec client python one_dot.py
"""
import bench

send, close = bench.connect("dot", 5)
print("rcode:", send("host1.bench.test").rcode())
close()
