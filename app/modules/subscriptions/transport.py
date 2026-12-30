"""Restricted, direct HTTPS transport for configured project adapters."""
import http.client
import ipaddress
import json
import os
import re
import socket
import ssl
import time
from urllib.parse import urlsplit

from flask import current_app

MAX_BODY = 16384
TIMEOUT = 4


class RemoteError(Exception):
    """Only fixed, non-sensitive messages may be recorded."""


class Retryable(RemoteError):
    pass


def credentials(project_id, endpoint):
    prefix = f"REVY_MONITOR_{project_id}_"
    configured = current_app.config.get(prefix + "URL", os.getenv(prefix + "URL"))
    token = current_app.config.get(prefix + "TOKEN", os.getenv(prefix + "TOKEN"))
    if not endpoint or endpoint != configured or not token or not re.fullmatch(r"[!-~]+", token):
        raise RemoteError("Missing endpoint authorization")
    return token


def destination(endpoint):
    if not re.fullmatch(r"https://[a-zA-Z0-9.-]+(?::443)?(?:/[A-Za-z0-9._~/-]*)?", endpoint):
        raise RemoteError("Invalid HTTPS endpoint")
    url = urlsplit(endpoint)
    if any(segment in (".", "..") for segment in url.path.split("/")):
        raise RemoteError("Invalid endpoint path")
    host = url.hostname
    if not host or len(host) > 253 or any(not label or len(label) > 63 for label in host.split(".")):
        raise RemoteError("Invalid endpoint host")
    # Only IPv4 connections are supported. Reject the entire answer on mixed trust.
    results = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    addresses = []
    for family, _, _, _, addr in results:
        ip = ipaddress.ip_address(addr[0])
        if not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_link_local:
            raise RemoteError("Non-public destination blocked")
        if family == socket.AF_INET:
            addresses.append(str(ip))
    if not addresses:
        raise RemoteError("Public IPv4 address required")
    return host, addresses[0], url.path or "/"


def exchange(endpoint, token):
    host, ip, path = destination(endpoint)
    headers = {"Authorization": "Bearer " + token, "Accept": "application/json",
               "Host": host, "Connection": "close"}
    # Pin the validated address while retaining SNI and certificate checks for the host.
    conn = http.client.HTTPSConnection(host, timeout=TIMEOUT)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as raw:
            raw.settimeout(TIMEOUT)
            raw.connect((ip, 443))
            conn.sock = ssl.create_default_context().wrap_socket(raw, server_hostname=host)
            conn.request("GET", path, headers=headers)
            with conn.getresponse() as result:
                if result.status in (408, 429) or 500 <= result.status < 600:
                    raise Retryable("Remote temporarily unavailable")
                if result.status != 200 or result.headers.get_content_type() != "application/json":
                    raise RemoteError("Unexpected HTTP response")
                data = result.read(MAX_BODY + 1)
                if len(data) > MAX_BODY:
                    raise RemoteError("Response too large")
                return data
    finally:
        conn.close()


def unique_keys(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise RemoteError("Duplicate response fields")
    return result


def validate(data, project_id):
    try:
        result = json.loads(data.decode("utf-8"), object_pairs_hook=unique_keys)
    except (ValueError, RecursionError):
        raise RemoteError("Invalid JSON") from None
    if (not isinstance(result, dict) or type(result.get("project_id")) is not int
            or result["project_id"] != project_id
            or result.get("status") not in ("active", "suspended", "offline")
            or result.get("currency") != "EGP"):
        raise RemoteError("Unexpected project or service status")
    for field in ("usage_units", "cost_minor"):
        value = result.get(field)
        if type(value) is not int or not 0 <= value <= 2**63 - 1:
            raise RemoteError("Invalid usage or cost")
    return result


def fetch(project_id, endpoint):
    token = credentials(project_id, endpoint)
    for attempt in range(3):
        try:
            return validate(exchange(endpoint, token), project_id)
        except ssl.SSLCertVerificationError:
            raise RemoteError("Certificate verification failed") from None
        except (OSError, http.client.HTTPException, Retryable):
            if attempt == 2:
                raise RemoteError("Remote unavailable after three attempts") from None
            time.sleep(0.2 * 2**attempt)
