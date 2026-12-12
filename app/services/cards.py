import unicodedata


def _key(value):
    return ' '.join(unicodedata.normalize('NFC', value).split()).casefold()


def front_key(front):
    """Case-, whitespace- and Unicode-insensitive identity of a card in a deck."""
    return _key(front)


def find_duplicate(c, deck_id, front, exclude_id=0):
    """Return an existing card with the same front, or None."""
    return c.execute(
        'SELECT id, front, back, note, tags FROM cards '
        'WHERE deck_id=? AND front_key=? AND id<>? LIMIT 1',
        (deck_id, front_key(front), exclude_id),
    ).fetchone()
