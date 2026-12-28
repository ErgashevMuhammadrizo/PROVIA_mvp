import random
import unicodedata
from dataclasses import dataclass


def answer_letters(value):
    normalized = unicodedata.normalize("NFKC", value).upper()
    return "".join(char for char in normalized if char.isalpha())


DIRECTIONS = {"across": (0, 1), "down": (1, 0)}


@dataclass(frozen=True)
class Placement:
    row: int
    col: int
    direction: str
    letters: str
    item: dict

    def cells(self):
        dr, dc = DIRECTIONS[self.direction]
        return [(self.row + index * dr, self.col + index * dc) for index in range(len(self.letters))]


def choices(item, board):
    letters = answer_letters(item["answer"])
    for (row, col), (matching, directions) in board.items():
        if len(directions) == 2:
            continue
        direction = "down" if "across" in directions else "across"
        dr, dc = DIRECTIONS[direction]
        for index, letter in enumerate(letters):
            if letter == matching:
                yield Placement(row - index * dr, col - index * dc, direction, letters, item)


def evaluate(placement, board):
    cells = placement.cells()
    dr, dc = DIRECTIONS[placement.direction]
    row, col = cells[0]
    end_row, end_col = cells[-1]
    if (row-dr, col-dc) in board or (end_row+dr, end_col+dc) in board:
        return None
    crossings = 0
    for (r, c), ch in zip(cells, placement.letters):
        existing = board.get((r, c))
        if existing:
            if ch != existing[0] or placement.direction in existing[1]:
                return None
            crossings += 1
        elif (r-dc, c-dr) in board or (r+dc, c+dr) in board:
            return None
    if not crossings:
        return None
    positions = [*board, *cells]
    rows, cols = zip(*positions)
    height, width = max(rows)-min(rows)+1, max(cols)-min(cols)+1
    if height > 18 or width > 18:
        return None
    return crossings * 100 - height * width - abs(height-width)


def put(placement, board):
    for cell, letter in zip(placement.cells(), placement.letters):
        _, directions = board.setdefault(cell, (letter, set()))
        directions.add(placement.direction)


def build_crossword(items, size):
    rng = random.Random(42)
    for _ in range(25):
        remaining = list(items)
        rng.shuffle(remaining)
        first = remaining.pop()
        placed = [Placement(0, 0, "across", answer_letters(first["answer"]), first)]
        board = {}
        put(placed[0], board)
        while len(placed) < size:
            best, best_score = None, None
            for item in remaining:
                for candidate in choices(item, board):
                    score = evaluate(candidate, board)
                    if score is not None and (best_score is None or score > best_score):
                        best, best_score = candidate, score
            if best is None:
                break
            put(best, board)
            placed.append(best)
            remaining.remove(best.item)
        if len(placed) == size:
            return serialize(board, placed)
    return None


def serialize(board, placed):
    min_row, min_col = min(r for r, _ in board), min(c for _, c in board)
    max_row, max_col = max(r for r, _ in board), max(c for _, c in board)
    numbers = {cell: index for index, cell in enumerate(sorted({(p.row, p.col) for p in placed}), 1)}
    grid = [
        [{"letter": board[(r, c)][0], "number": numbers.get((r, c))} if (r, c) in board else None
         for c in range(min_col, max_col + 1)]
        for r in range(min_row, max_row + 1)
    ]
    clues = [
        {**p.item, "number": numbers[(p.row, p.col)], "direction": p.direction, "length": len(p.letters)}
        for p in placed
    ]
    return {"grid": grid, "clues": sorted(clues, key=lambda clue: (clue["direction"], clue["number"]))}
