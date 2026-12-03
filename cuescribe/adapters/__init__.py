"""Connectors for DJ software libraries."""
from __future__ import annotations

from .base import Adapter
from .rekordbox import RekordboxAdapter, find_exports as _rb
from .serato import SeratoAdapter, find_databases as _serato
from .traktor import TraktorAdapter, find_collections as _traktor
from .virtualdj import VirtualDJAdapter, find_databases as _vdj

ADAPTERS = {
    "serato": SeratoAdapter,
    "rekordbox": RekordboxAdapter,
    "traktor": TraktorAdapter,
    "virtualdj": VirtualDJAdapter,
}


def detect() -> list[tuple[str, str]]:
    """[(adapter_key, location)] for every library found on this computer."""
    found = []
    for key, finder in (("serato", _serato), ("rekordbox", _rb),
                        ("traktor", _traktor), ("virtualdj", _vdj)):
        try:
            locs = finder()
        except Exception:
            locs = []
        if key == "traktor":
            locs = locs[:1]  # newest Traktor version only
        found += [(key, loc) for loc in locs]
    return found


def open_adapter(key: str, location: str) -> Adapter:
    return ADAPTERS[key](location)
