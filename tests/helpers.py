from connect4_api.domain.board import Board

SYMBOLS = {".": 0, "X": 1, "O": 2}


def board_from(picture: str) -> Board:
    """Board from a drawing, top row first: ``.`` empty, ``X`` disc 1, ``O`` disc 2."""
    rows = [line.split() for line in picture.strip().splitlines()]
    return Board.from_rows([[SYMBOLS[s] for s in row] for row in rows])
