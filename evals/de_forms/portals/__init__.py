"""The practice portals. All organisations are made up."""

from __future__ import annotations

from evals.de_forms.fields import Portal
from evals.de_forms.portals import anmeldung, kfz_quote, krankenkasse

PORTALS: dict[str, Portal] = {
    module.PORTAL.name: module.PORTAL for module in (anmeldung, kfz_quote, krankenkasse)
}
