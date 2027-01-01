"""Calls to Linear's GraphQL API, shared by the tools that talk to Linear.

Sends LINEAR_API_KEY if it is set. A cloud session leaves it unset and lets
the environment's network secret for api.linear.app supply the key.
"""
import json
import os
import pathlib
import ssl
import sys
import urllib.error
import urllib.request

API = "https://api.linear.app/graphql"
CERTIFICATE_FILES = ("/etc/ssl/cert.pem", "/etc/ssl/certs/ca-certificates.crt", "/etc/pki/tls/certs/ca-bundle.crt")


class Unreachable(Exception):
    """The request never got an answer from Linear: no network, or this machine could not check Linear's certificate."""


class Refused(Exception):
    """Linear answered and turned the request down."""


def fail(doing, why):
    """Say what could not be done and stop with exit code 2."""
    print(f"could not {doing}: {why}", file=sys.stderr)
    sys.exit(2)


def certificates():
    """Return the certificates to check Linear against, adding the system's list when Python came with none.

    Python from python.org on a Mac ships without a certificate list until its
    Install Certificates step is run. The system's own list is used then.
    """
    context = ssl.create_default_context()
    if context.cert_store_stats()["x509_ca"] == 0:
        for path in CERTIFICATE_FILES:
            if pathlib.Path(path).exists():
                context.load_verify_locations(cafile=path)
                break
        else:
            try:
                import certifi
                context.load_verify_locations(cafile=certifi.where())
            except ImportError:
                pass
    return context


def ask(query, variables=None, key=None):
    """Run one GraphQL call and return its data. Raise Unreachable or Refused when there is none.

    `key` is the Linear key to send. Without one, LINEAR_API_KEY is used.
    """
    headers = {"Content-Type": "application/json"}
    key = key or os.environ.get("LINEAR_API_KEY")
    if key:
        headers["Authorization"] = key
    body = json.dumps({"query": query, "variables": variables or {}}).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(API, body, headers), timeout=30, context=certificates()) as r:
            reply = json.load(r)
    except urllib.error.HTTPError as e:
        raise Refused(f"HTTP {e.code} {e.read().decode(errors='replace')[:300]}") from e
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
        raise Unreachable(str(e)) from e
    if reply.get("errors"):
        raise Refused("; ".join(e.get("message", "unknown error") for e in reply["errors"]))
    return reply["data"]


def gql(doing, query, variables=None):
    """Run one GraphQL call and return its data, or stop with exit code 2."""
    try:
        return ask(query, variables)
    except (Unreachable, Refused) as e:
        fail(doing, str(e))
