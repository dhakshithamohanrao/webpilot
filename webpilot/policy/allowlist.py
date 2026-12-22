"""Which addresses a run may load. Phase 1 permits local pages only (see ADR-001)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import url2pathname

LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
_INERT_SCHEMES = frozenset({"about", "data", "blob"})


class NotAllowedError(ValueError):
    """The address is outside what this run may open."""


def _file_path(url: str) -> Path:
    return Path(url2pathname(urlparse(url).path)).resolve()


@dataclass(frozen=True)
class Allowlist:
    """One origin (scheme, host and port), or one folder for file:// pages."""

    origin: tuple[str, str, int | None] | None = None
    folder: Path | None = None

    @classmethod
    def for_start_url(cls, url: str, file_root: Path | None = None) -> Allowlist:
        parsed = urlparse(url)
        if parsed.scheme == "file":
            return cls(folder=(file_root or _file_path(url).parent).resolve())
        if parsed.scheme in {"http", "https"} and parsed.hostname in LOCAL_HOSTS:
            return cls(origin=(parsed.scheme, parsed.hostname, parsed.port))
        raise NotAllowedError(
            f"WebPilot only opens pages on this computer for now, not {url!r} (see ADR-001)."
        )

    def allows(self, url: str) -> bool:
        parsed = urlparse(url)
        if parsed.scheme in _INERT_SCHEMES:
            return True
        if parsed.scheme == "file":
            return self.folder is not None and _file_path(url).is_relative_to(self.folder)
        return self.origin == (parsed.scheme, parsed.hostname or "", parsed.port)
