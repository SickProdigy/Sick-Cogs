"""Validation and display helpers for manually configured connection details."""
import ipaddress
import re


def validate_address(host, port=None):
    host = str(host).strip()
    if host.startswith('[') and host.endswith(']'):
        host = host[1:-1]
    try:
        host = str(ipaddress.ip_address(host))
    except ValueError:
        if (len(host) > 253 or not re.fullmatch(r'[A-Za-z0-9.-]+', host)
                or any(not label or len(label) > 63 or label.startswith('-') or label.endswith('-')
                       for label in host.rstrip('.').split('.'))):
            raise ValueError('Enter an IP address or hostname without a scheme, path or port.')
        host = host.rstrip('.').lower()
    if port is not None and not 1 <= int(port) <= 65535:
        raise ValueError('Choose a port from 1 to 65535.')
    return host, int(port) if port is not None else None


def connection_address(host, port):
    if port is None:
        return host
    return f'[{host}]:{port}' if ':' in host else f'{host}:{port}'
