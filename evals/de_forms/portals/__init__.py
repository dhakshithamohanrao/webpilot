"""The practice portals. All organisations are made up."""

from __future__ import annotations

from ..fields import Portal
from . import anmeldung, bafoeg, kfz_quote, kindergeld, krankenkasse

PORTALS: dict[str, Portal] = {
    module.PORTAL.name: module.PORTAL
    for module in (anmeldung, kfz_quote, krankenkasse, kindergeld, bafoeg)
}
