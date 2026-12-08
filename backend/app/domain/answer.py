"""The transcript lines an answer may use, and the citations that point back to them."""

from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True, slots=True)
class ContextLine:
    """One transcript line given to the model, labelled `S1`, `S2`, ... so it can be cited."""

    label: str
    meeting_id: UUID
    meeting_title: str
    seq: int
    speaker: str
    start_s: float
    text: str


@dataclass(frozen=True, slots=True)
class Citation:
    """A label the model used that matches a line it was actually given."""

    label: str
    meeting_id: UUID
    meeting_title: str
    seq: int
    speaker: str
    start_s: float
    quote: str
