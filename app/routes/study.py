from fastapi import APIRouter, Depends, Form, HTTPException

from .. import auth, db, srs
from ..i18n import error
from ..services.decks import introduced_counts, introduced_today
from ..services.ownership import own_card, own_deck
from ..services.tags import tags_from_db

router = APIRouter()


def _active_decks(c, uid):
    return c.execute('SELECT id, new_per_day FROM decks WHERE user_id=? AND paused=0 ORDER BY pos, id', (uid,)).fetchall()


# Numeric card kind: 0 = new, 1 = learning/relearning, 2 = review. The column
# is maintained on every rating, so the study queries stay indexable.
_REVIEW_CONDITION = "kind=2"
_LEARNING_CONDITION = "kind=1"


def _card_payload(row, left):
    return {
        'id': row['id'],
        'deck_id': row['deck_id'],
        'front': row['front'],
        'back': row['back'],
        'note': row['note'],
        'tags': tags_from_db(row['tags']),
        'kind': srs.card_kind(row['state']),
        'state': row['state'],
        'due': row['due'],
        'left': left,
    }


def _next_active_payload(c, user):
    uid = user['id']
    now = srs.now()
    today = srs.day_start(user['tz'])
    decks = _active_decks(c, uid)
    if not decks:
        return None

    introduced = introduced_counts(c, uid, today)

    # Session order: accumulated reviews, then today's new quota, then
    # cards already rated in this session (learning and relearning).
    due_review = c.execute(
        f"""SELECT id, deck_id, front, back, note, tags, state, due
        FROM cards
        WHERE deck_id IN (SELECT id FROM decks WHERE user_id=? AND paused=0)
          AND due<=? AND {_REVIEW_CONDITION}
        ORDER BY RANDOM()
        LIMIT 1""",
        (uid, now),
    ).fetchone()
    counts = c.execute(
        f"""SELECT
          SUM(CASE WHEN {_REVIEW_CONDITION} THEN 1 ELSE 0 END) AS review_left,
          SUM(CASE WHEN {_LEARNING_CONDITION} THEN 1 ELSE 0 END) AS learning_left
        FROM cards
        WHERE deck_id IN (SELECT id FROM decks WHERE user_id=? AND paused=0)
          AND kind IN (1, 2) AND due<=?""",
        (uid, now),
    ).fetchone()
    review_left = int(counts['review_left'] or 0)
    learning_left = int(counts['learning_left'] or 0)

    # One grouped count instead of a query per deck.
    unseen_by_deck = dict(c.execute(
        """SELECT deck_id, COUNT(*) FROM cards
        WHERE kind=0 AND deck_id IN (SELECT id FROM decks WHERE user_id=? AND paused=0)
        GROUP BY deck_id""",
        (uid,),
    ).fetchall())

    actual_new_left = 0
    eligible_new_decks = []
    for deck in decks:
        quota_left = max(0, int(deck['new_per_day']) - int(introduced.get(deck['id'], 0)))
        can_new = min(int(unseen_by_deck.get(deck['id'], 0)), quota_left)
        actual_new_left += can_new
        if can_new > 0:
            eligible_new_decks.append(deck['id'])

    left = review_left + learning_left + actual_new_left

    if due_review:
        return _card_payload(due_review, left)

    if actual_new_left > 0 and eligible_new_decks:
        placeholders = ','.join('?' * len(eligible_new_decks))
        new_row = c.execute(
            f"""SELECT id, deck_id, front, back, note, tags, state, due
            FROM cards
            WHERE deck_id IN ({placeholders}) AND kind=0
            ORDER BY RANDOM()
            LIMIT 1""",
            eligible_new_decks,
        ).fetchone()
        if new_row:
            return _card_payload(new_row, left)

    due_learning = c.execute(
        f"""SELECT id, deck_id, front, back, note, tags, state, due
        FROM cards
        WHERE deck_id IN (SELECT id FROM decks WHERE user_id=? AND paused=0)
          AND due<=? AND {_LEARNING_CONDITION}
        ORDER BY RANDOM()
        LIMIT 1""",
        (uid, now),
    ).fetchone()
    if due_learning:
        return _card_payload(due_learning, left)
    return None


def _next_deck_payload(c, user, deck_id):
    uid = user['id']
    now = srs.now()
    today = srs.day_start(user['tz'])
    deck = own_deck(c, uid, deck_id)
    # A paused deck is not studied from the API either.
    if deck['paused']:
        return None
    # New-card quota is calculated per user's local day.
    seen_today = introduced_today(c, deck_id, today)
    new_left = max(0, int(deck['new_per_day']) - seen_today)
    unseen = c.execute(
        'SELECT COUNT(*) FROM cards WHERE deck_id=? AND kind=0',
        (deck_id,),
    ).fetchone()[0]
    actual_new_left = min(unseen, new_left)

    counts = c.execute(
        f"""SELECT
          SUM(CASE WHEN {_REVIEW_CONDITION} THEN 1 ELSE 0 END) AS review_left,
          SUM(CASE WHEN {_LEARNING_CONDITION} THEN 1 ELSE 0 END) AS learning_left
        FROM cards
        WHERE deck_id=? AND kind IN (1, 2) AND due<=?""",
        (deck_id, now),
    ).fetchone()
    review_left = int(counts['review_left'] or 0)
    learning_left = int(counts['learning_left'] or 0)
    left = review_left + learning_left + actual_new_left

    # Same order as the active queue: accumulated reviews, new cards, then
    # cards rated earlier in this session.
    due_review = c.execute(
        f"""SELECT id, deck_id, front, back, note, tags, state, due
        FROM cards
        WHERE deck_id=? AND due<=? AND {_REVIEW_CONDITION}
        ORDER BY RANDOM()
        LIMIT 1""",
        (deck_id, now),
    ).fetchone()
    if due_review:
        return _card_payload(due_review, left)

    if actual_new_left > 0:
        new_row = c.execute(
            """SELECT id, deck_id, front, back, note, tags, state, due
            FROM cards
            WHERE deck_id=? AND kind=0
            ORDER BY RANDOM()
            LIMIT 1""",
            (deck_id,),
        ).fetchone()
        if new_row:
            return _card_payload(new_row, left)

    due_learning = c.execute(
        f"""SELECT id, deck_id, front, back, note, tags, state, due
        FROM cards
        WHERE deck_id=? AND due<=? AND {_LEARNING_CONDITION}
        ORDER BY RANDOM()
        LIMIT 1""",
        (deck_id, now),
    ).fetchone()
    if due_learning:
        return _card_payload(due_learning, left)
    return None


def _next_payload(c, user, queue):
    """Resolve the client's queue name after a rating.

    An unknown/deleted deck must not turn a successful rating into a 404, so it
    simply ends the session locally.
    """
    queue = (queue or '').strip()
    if queue == 'active':
        return _next_active_payload(c, user)
    if queue.isdigit():
        try:
            return _next_deck_payload(c, user, int(queue))
        except HTTPException:
            return None
    return None


@router.get('/api/next/active')
def next_active_card(user=Depends(auth.current_user)):
    with db.conn() as c:
        return _next_active_payload(c, user)


@router.get('/api/next/{deck_id}')
def next_card(deck_id: int, user=Depends(auth.current_user)):
    with db.conn() as c:
        return _next_deck_payload(c, user, deck_id)


@router.post('/api/rate/{card_id}')
def rate_card(
    card_id: int,
    rating: int = Form(...),
    queue: str = Form(''),
    user=Depends(auth.current_user),
):
    if rating not in (1, 2, 3, 4):
        raise error(400, 'error.rating_range')
    uid = user['id']
    ts = srs.now()
    with db.conn() as c:
        row = own_card(c, uid, card_id)
        # FSRS updates both the serialized state and the next due timestamp.
        state_json, due = srs.review(row['state'], rating)
        kind = 1 if srs.card_kind(state_json) == 'learning' else 2
        c.execute(
            'UPDATE cards SET state=?, due=?, kind=? WHERE id=?',
            (state_json, due, kind, card_id),
        )
        c.execute('INSERT INTO reviews(card_id, rating, ts) VALUES(?,?,?)', (card_id, rating, ts))
        next_card_data = _next_payload(c, user, queue) if queue else None
    if queue:
        return {'ok': True, 'next': next_card_data}
    return {'ok': True}


@router.post('/api/undo/{card_id}')
def undo_card(card_id: int, prev_state: str = Form(''), prev_due: str = Form(''), user=Depends(auth.current_user)):
    uid = user['id']
    with db.conn() as c:
        own_card(c, uid, card_id)
        last = c.execute(
            'SELECT id FROM reviews WHERE card_id=? ORDER BY ts DESC, id DESC LIMIT 1',
            (card_id,),
        ).fetchone()
        if not last:
            raise error(400, 'error.nothing_to_undo')
        c.execute('DELETE FROM reviews WHERE id=?', (last['id'],))
        prev_kind = 0 if not prev_state else (1 if srs.card_kind(prev_state) == 'learning' else 2)
        c.execute(
            'UPDATE cards SET state=?, due=?, kind=? WHERE id=?',
            (prev_state if prev_state else None, prev_due if prev_due else None, prev_kind, card_id),
        )
    return {'ok': True}
