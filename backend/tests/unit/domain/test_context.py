from uuid import UUID

from app.domain.answer import ContextLine
from app.domain.context import merge_lines


def test_merged_lines_keep_each_line_once_in_transcript_order_and_relabel() -> None:
    first, second = UUID(int=1), UUID(int=2)

    def line(meeting_id: UUID, seq: int) -> ContextLine:
        return ContextLine("old", meeting_id, str(meeting_id), seq, "Priya", float(seq), "text")

    merged = merge_lines([line(first, 5), line(first, 2)], [line(second, 1), line(first, 2)])

    assert [(m.label, m.meeting_id, m.seq) for m in merged] == [
        ("S1", first, 2),
        ("S2", first, 5),
        ("S3", second, 1),
    ]
