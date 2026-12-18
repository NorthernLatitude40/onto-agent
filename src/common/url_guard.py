import os
import socket
from urllib.parse import urlparse
from ipaddress import ip_address


def validate_public_url(url: str) -> None:
    """
    Validate that a URL is public and accessible.
    
    Rules:
    1. Only http and https schemes are allowed
    2. Must have a hostname
    3. Hostname must resolve to a public IP (not private, loopback, etc.)
    4. Domain resolution failure rejects the URL
    5. If DRY_RUN_ALLOW_PRIVATE env var is "true", skip IP validation
        but still enforce scheme and hostname rules
    
    Raises:
        ValueError: If the URL doesn't meet any of the validation criteria
    """
    parsed = urlparse(url)
    
    # Rule 1: Only allow http and https
    if parsed.scheme not in ('http', 'https'):
        raise ValueError(f"Unsupported scheme: {parsed.scheme}")
    
    # Rule 2: Must have hostname
    if not parsed.hostname:
        raise ValueError("URL must contain a hostname")
    
    # Rule 5: Check if we should skip IP validation
    dry_run = os.getenv('DRY_RUN_ALLOW_PRIVATE', '').lower() == 'true'
    
    if not dry_run:
        # Rule 3: Validate IP address is public
        try:
            # First check if hostname is already an IP address
            try:
                ip = ip_address(parsed.hostname)
                # Rule 3: Reject private/reserved IPs
                if (ip.is_private or
                    ip.is_loopback or
                    ip.is_link_local or
                    ip.is_reserved or
                    ip.is_multicast or
                    ip.is_unspecified):
                    raise ValueError(
                        f"Hostname resolves to private/reserved IP: {parsed.hostname}"
                    )
                # If it's a valid public IP, we're good
            except ValueError:
                # Not an IP address, try to resolve it
                addr_info = socket.getaddrinfo(parsed.hostname, None)
                
                for family, socktype, proto, canonname, sockaddr in addr_info:
                    ip_str = sockaddr[0]
                    
                    ip = ip_address(ip_str)
                    
                    # Rule 3: Reject private/reserved IPs
                    if (ip.is_private or
                        ip.is_loopback or
                        ip.is_link_local or
                        ip.is_reserved or
                        ip.is_multicast or
                        ip.is_unspecified):
                        raise ValueError(
                            f"Hostname resolves to private/reserved IP: {ip_str}"
                        )
        
        except socket.gaierror:
            # Rule 4: Domain resolution failure
            raise ValueError("無法解析主機")

