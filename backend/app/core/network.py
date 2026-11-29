"""Bounded public-source extraction with redirect and private-address checks."""

from __future__ import annotations
import hashlib
import ipaddress
import socket
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import urlparse, urljoin
import httpx


def validate_public_url(url: str) -> str:
    parsed = urlparse(url)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.port not in {None, 80, 443}
    ):
        raise ValueError(
            "Source URL must be public HTTP(S) without credentials or custom ports."
        )
    addresses = socket.getaddrinfo(
        parsed.hostname,
        parsed.port or (443 if parsed.scheme == "https" else 80),
        type=socket.SOCK_STREAM,
    )
    if not addresses or any(
        not ipaddress.ip_address(item[4][0]).is_global for item in addresses
    ):
        raise PermissionError(
            "Private, loopback, link-local and reserved source addresses are blocked."
        )
    return url


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hidden = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "noscript"}:
            self.hidden += 1
        elif tag in {"p", "div", "section", "h1", "h2", "h3", "li", "br"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in {"script", "style", "noscript"}:
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def fetch_public_source(
    url: str, max_bytes: int = 2_000_000, max_chars: int = 16_000
) -> dict:
    current = url
    with httpx.Client(
        timeout=10,
        follow_redirects=False,
        trust_env=False,
        headers={"User-Agent": "RobinResearch/3.0"},
    ) as client:
        for _ in range(4):
            validate_public_url(current)
            with client.stream("GET", current) as response:
                if response.is_redirect:
                    location = response.headers.get("location")
                    if not location:
                        raise ValueError("Source redirected without a location.")
                    current = urljoin(current, location)
                    continue
                response.raise_for_status()
                chunks = []
                size = 0
                truncated = False
                for chunk in response.iter_bytes(64 * 1024):
                    available = max_bytes - size
                    chunks.append(chunk[:available])
                    size += min(len(chunk), available)
                    if len(chunk) > available:
                        truncated = True
                        break
                raw = b"".join(chunks)
                content_type = response.headers.get("content-type", "").lower()
            break
        else:
            raise ValueError("Source exceeded its redirect budget.")
    if "pdf" in content_type:
        import fitz

        with fitz.open(stream=raw, filetype="pdf") as document:
            content = "\n".join(
                document[number].get_text("text")
                for number in range(min(8, len(document)))
            )
        method = "pdf_first_8_pages"
    elif "html" in content_type or not content_type:
        parser = _TextExtractor()
        parser.feed(raw.decode("utf-8", errors="replace"))
        content = "\n".join(
            line.strip() for line in "".join(parser.parts).splitlines() if line.strip()
        )
        method = "html_text"
    elif content_type.startswith("text/"):
        content = raw.decode("utf-8", errors="replace")
        method = "plain_text"
    else:
        raise ValueError("Unsupported source content type.")
    if not content.strip():
        raise ValueError("Source had no extractable text.")
    return {
        "retrieved_url": current,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "content": content[:max_chars],
        "content_hash": hashlib.sha256(raw).hexdigest(),
        "extraction_method": method,
        "truncated": truncated or len(content) > max_chars,
        "inspection_status": "inspected",
    }
