from connect4_api.ai import Level
from connect4_api.domain.mods import Mod


class AiSuggestion(Mod):
    """
    Suggests a column to the human player to move: the one the hard AI would play in their place. The rules don't
    change; handy to learn, or to follow games with random colors.
    """

    name = "ai_suggestion"
    title = "AI suggestion"
    level = Level.HARD
    """The AI that looks for the suggestion. The service runs it in the background, see ``GameService``."""
