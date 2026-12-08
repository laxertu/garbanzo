"""Available mods, by name."""
from collections.abc import Iterable

from garbanzo.domain.errors import UnknownModError
from garbanzo.domain.mods import Mod
from garbanzo.mods.ai_suggestion import AiSuggestion
from garbanzo.mods.dual_colors import DualColors
from garbanzo.mods.opponent_colors import OpponentColors
from garbanzo.mods.skyline_shift import SkylineShift
from garbanzo.mods.threat_alert import ThreatAlert
from garbanzo.mods.wildcard import Wildcard

__all__ = ["REGISTRY", "AiSuggestion", "DualColors", "OpponentColors", "SkylineShift", "ThreatAlert", "Wildcard", "create_mods"]

REGISTRY: dict[str, type[Mod]] = {
    mod.name: mod for mod in (DualColors, OpponentColors, ThreatAlert, AiSuggestion, SkylineShift, Wildcard)}


def create_mods(names: Iterable[str]) -> list[Mod]:
    """New mod instances, in the given order. Duplicates are ignored."""
    mods = []
    for name in dict.fromkeys(names):
        try:
            mods.append(REGISTRY[name]())
        except KeyError:
            raise UnknownModError(name) from None
    return mods
