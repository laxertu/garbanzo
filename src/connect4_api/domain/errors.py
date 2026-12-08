class Connect4Error(Exception):
    """Base class for every error the application raises on purpose."""


class InvalidColumnError(Connect4Error):
    def __init__(self, column: int):
        super().__init__(f"Column {column} does not exist")


class ColumnFullError(Connect4Error):
    def __init__(self, column: int):
        super().__init__(f"Column {column} is full")


class NotYourTurnError(Connect4Error):
    def __init__(self):
        super().__init__("It is not your turn")


class GameOverError(Connect4Error):
    def __init__(self):
        super().__init__("The game is over")


class GameNotStartedError(Connect4Error):
    def __init__(self):
        super().__init__("Waiting for an opponent")


class SessionFullError(Connect4Error):
    def __init__(self):
        super().__init__("Both seats are taken")


class SessionNotFoundError(Connect4Error):
    def __init__(self, session_id: str):
        super().__init__(f"Session {session_id} not found")


class InvalidTokenError(Connect4Error):
    def __init__(self):
        super().__init__("Invalid player token")


class TooManySessionsError(Connect4Error):
    def __init__(self, limit: int):
        super().__init__(f"No more than {limit} sessions allowed")


class UnknownModError(Connect4Error):
    def __init__(self, name: str):
        super().__init__(f"Unknown mod {name}")
