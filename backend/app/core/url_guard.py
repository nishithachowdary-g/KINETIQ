import ipaddress
import socket
from typing import Optional, Tuple
from urllib.parse import urlparse

import httpx

from app.core.config import get_settings

BLOCKED_HOSTNAMES = {
    "localhost",
    "localhost.localdomain",
    "metadata.google.internal",
    "metadata.goog",
    "169.254.169.254",
    "100.100.100.200",
}


class TargetValidationError(ValueError):
    """Raised when a target URL violates safety or SSRF guardrails."""


def _is_restricted_ip(ip_obj: ipaddress._BaseAddress) -> bool:
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        if _is_restricted_ip(ip_obj.ipv4_mapped):
            return True
    return (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def resolve_and_pin_url(
    url: str, allow_private: Optional[bool] = None, require_pinning: bool = False
) -> Tuple[str, Optional[str], Optional[str]]:
    """Validate URL, resolve all DNS records, reject any restricted IP, and return (url, pinned_ip, hostname).

    Pinning the validated IP eliminates the DNS-rebinding TOCTOU window between
    validation and TCP connection. In production (APP_ENV=production) or when
    require_pinning=True (all outbound httpx requests), DNS resolution failure
    is strictly rejected.
    """
    settings = get_settings()
    allow_local = settings.allow_private_targets if allow_private is None else allow_private
    must_pin = settings.app_env.strip().lower() == "production" or require_pinning

    if not url or not isinstance(url, str):
        raise TargetValidationError("Target URL is required.")

    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https"):
        raise TargetValidationError("Target URL must use http:// or https:// scheme.")

    hostname = (parsed.hostname or "").strip().lower()
    if not hostname:
        raise TargetValidationError("Target URL must include a valid hostname.")

    if not allow_local:
        if hostname in BLOCKED_HOSTNAMES or hostname.endswith(".local") or hostname.endswith(".internal"):
            raise TargetValidationError(
                f"Target hostname '{hostname}' is blocked by safety policy (private/local/metadata target)."
            )

        # Direct IP literal
        try:
            ip_obj = ipaddress.ip_address(hostname)
            if _is_restricted_ip(ip_obj):
                raise TargetValidationError(
                    f"Target IP '{hostname}' is in a restricted network range."
                )
            return parsed.geturl(), str(ip_obj), hostname
        except ValueError:
            pass

        # Resolve DNS and validate EVERY returned address
        pinned_ip: Optional[str] = None
        try:
            port = parsed.port or (443 if parsed.scheme == "https" else 80)
            addr_info = socket.getaddrinfo(hostname, port, proto=socket.IPPROTO_TCP)
            for _, _, _, _, sockaddr in addr_info:
                resolved_ip = ipaddress.ip_address(sockaddr[0])
                if _is_restricted_ip(resolved_ip):
                    raise TargetValidationError(
                        f"Target '{hostname}' resolves to a restricted IP address ({resolved_ip})."
                    )
                if pinned_ip is None:
                    pinned_ip = str(resolved_ip)
        except socket.gaierror as exc:
            if must_pin:
                raise TargetValidationError(
                    f"DNS resolution failed for target '{hostname}'; outbound request blocked."
                ) from exc
            return parsed.geturl(), None, hostname

        if not pinned_ip:
            raise TargetValidationError(f"No valid IP addresses resolved for target '{hostname}'.")

        return parsed.geturl(), pinned_ip, hostname

    return parsed.geturl(), None, hostname


def validate_target_url(url: str, allow_private: Optional[bool] = None) -> str:
    """Validate target URL format and enforce SSRF protections."""
    validated_url, _, _ = resolve_and_pin_url(url, allow_private=allow_private)
    return validated_url


def apply_ip_pinning(request: httpx.Request, allow_private: Optional[bool] = None) -> None:
    """Validate outbound request URL (including redirects) and pin its resolved IP.

    Rewrites the TCP destination host to the validated IP while preserving the
    HTTP Host header and TLS SNI hostname so no second DNS lookup occurs.
    """
    _, pinned_ip, original_host = resolve_and_pin_url(
        str(request.url), allow_private=allow_private, require_pinning=True
    )
    if pinned_ip and original_host and pinned_ip != original_host:
        original_netloc = request.url.netloc.decode("ascii")
        request.headers["host"] = original_netloc
        request.url = request.url.copy_with(host=pinned_ip)
        if request.url.scheme == "https":
            request.extensions["sni_hostname"] = original_host
