class GarbanzoError(Exception):
    """Base class for every error the application raises on purpose."""


class InvalidColumnError(GarbanzoError):
    def __init__(self, column: int):
        super().__init__(f"Column {column} does not exist")


class ColumnFullError(GarbanzoError):
    def __init__(self, column: int):
        super().__init__(f"Column {column} is full")


class NotYourTurnError(GarbanzoError):
    def __init__(self):
        super().__init__("It is not your turn")


class GameOverError(GarbanzoError):
    def __init__(self):
        super().__init__("The game is over")


class GameNotStartedError(GarbanzoError):
    def __init__(self):
        super().__init__("Waiting for an opponent")


class SessionFullError(GarbanzoError):
    def __init__(self):
        super().__init__("Both seats are taken")


class SessionNotFoundError(GarbanzoError):
    def __init__(self, session_id: str):
        super().__init__(f"Session {session_id} not found")


class InvalidTokenError(GarbanzoError):
    def __init__(self):
        super().__init__("Invalid player token")


class TooManySessionsError(GarbanzoError):
    def __init__(self, limit: int):
        super().__init__(f"No more than {limit} sessions allowed")


class UnknownModError(GarbanzoError):
    def __init__(self, name: str):
        super().__init__(f"Unknown mod {name}")
