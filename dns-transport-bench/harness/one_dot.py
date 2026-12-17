"""Open ONE new DoT connection, send one query, close. Used for packet captures.
Run from /harness inside the client container:  python one_dot.py
"""
import bench

send, close = bench.connect("dot", 5)
print("rcode:", send("host1.bench.test").rcode())
close()
