"""Available mods, by name."""
from collections.abc import Iterable

from connect4_api.domain.errors import UnknownModError
from connect4_api.domain.mods import Mod
from connect4_api.mods.ai_suggestion import AiSuggestion
from connect4_api.mods.dual_colors import DualColors
from connect4_api.mods.opponent_colors import OpponentColors
from connect4_api.mods.skyline_shift import SkylineShift
from connect4_api.mods.threat_alert import ThreatAlert

__all__ = ["REGISTRY", "AiSuggestion", "DualColors", "OpponentColors", "SkylineShift", "ThreatAlert", "create_mods"]

REGISTRY: dict[str, type[Mod]] = {mod.name: mod for mod in (DualColors, OpponentColors, ThreatAlert, AiSuggestion, SkylineShift)}


def create_mods(names: Iterable[str]) -> list[Mod]:
    """New mod instances, in the given order. Duplicates are ignored."""
    mods = []
    for name in dict.fromkeys(names):
        try:
            mods.append(REGISTRY[name]())
        except KeyError:
            raise UnknownModError(name) from None
    return mods
