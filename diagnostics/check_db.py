#!/usr/bin/env python3
"""
Diagnostics: resolve DB host, attempt IPv4 TCP connect, and try psycopg2 connection.
Usage: set MM_DATABASE_URL env var or edit the SAMPLE_URL below.
"""
import os
import socket
from urllib.parse import urlparse

SAMPLE_URL = "postgresql://postgres:Yamuna%402005%23@db.mjypxckwsedegsntrdcz.supabase.co:5432/postgres"

def main():
    url = os.environ.get("MM_DATABASE_URL", SAMPLE_URL)
    print("Using DSN:", url if os.environ.get("MM_DATABASE_URL") else "(sample from script)")
    try:
        parsed = urlparse(url)
        host = parsed.hostname
        port = parsed.port or 5432
        print("Host:", host)
        print("Port:", port)
    except Exception as e:
        print("Failed to parse URL:", e)
        return

    try:
        addrs = socket.getaddrinfo(host, port)
        print("getaddrinfo returned %d entries" % len(addrs))
        for af, socktype, proto, canonname, sa in addrs:
            fam = 'AF_INET' if af == socket.AF_INET else ('AF_INET6' if af == socket.AF_INET6 else str(af))
            print(f" - {fam} {socktype} proto={proto} addr={sa}")
    except Exception as e:
        print("DNS resolution error:", e)

    # Try IPv4 connect if possible
    try:
        v4 = socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)
        if v4:
            print("Attempting IPv4 TCP connect to", v4[0][4])
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(8)
            try:
                s.connect(v4[0][4])
                print("IPv4 TCP connect succeeded")
                s.close()
            except Exception as e:
                print("IPv4 TCP connect failed:", e)
        else:
            print("No IPv4 addresses returned by DNS")
    except Exception as e:
        print("IPv4 connect check failed:", e)

    # Try psycopg2 connect
    try:
        import psycopg2
        print("psycopg2 available — attempting DB connect (timeout=10, sslmode=require)")
        try:
            conn = psycopg2.connect(url, connect_timeout=10, sslmode='require')
            print("psycopg2: connection successful")
            conn.close()
        except Exception as e:
            print("psycopg2 connection error:", e)
    except ImportError:
        print("psycopg2 not installed in this environment — skipping DB connect test")

if __name__ == '__main__':
    main()
