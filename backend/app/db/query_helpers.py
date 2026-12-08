"""Small helpers shared by the repositories: pagination cursors and LIKE escaping.

A cursor is the (timestamp, id) of the last row of a page, base64-encoded. Pages are ordered by
(timestamp, id) descending, so the next page is "rows before this pair".
"""

import base64
import binascii
from datetime import datetime
from uuid import UUID

from app.domain.errors import InvalidCursorError

_SEPARATOR = "|"


def encode_cursor(timestamp: datetime, row_id: UUID) -> str:
    raw = f"{timestamp.isoformat()}{_SEPARATOR}{row_id}"
    return base64.urlsafe_b64encode(raw.encode()).decode()


def decode_cursor(cursor: str) -> tuple[datetime, UUID]:
    """Raises InvalidCursorError for a cursor this API did not produce."""
    try:
        raw = base64.urlsafe_b64decode(cursor.encode()).decode()
        timestamp, row_id = raw.split(_SEPARATOR)
        return datetime.fromisoformat(timestamp), UUID(row_id)
    except (binascii.Error, UnicodeDecodeError, ValueError) as error:
        raise InvalidCursorError("invalid pagination cursor") from error


def escape_like(text: str) -> str:
    """Make %, _ and backslash in user input match literally in a LIKE pattern."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
