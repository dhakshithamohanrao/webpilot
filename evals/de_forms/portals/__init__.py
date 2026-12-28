"""The practice portals. All organisations are made up."""

from __future__ import annotations

from ..fields import Portal
from . import (
    anmeldung,
    arbeitsuchend,
    bafoeg,
    hausrat,
    kfz_quote,
    kindergeld,
    krankenkasse,
    rundfunk,
)

PORTALS: dict[str, Portal] = {
    module.PORTAL.name: module.PORTAL
    for module in (
        anmeldung,
        kfz_quote,
        krankenkasse,
        kindergeld,
        bafoeg,
        rundfunk,
        arbeitsuchend,
        hausrat,
    )
}
