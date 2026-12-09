from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel

from app.domain.meeting import (
    Meeting,
    MeetingDetail,
    MeetingPage,
    MeetingStatus,
    SpeakerStats,
    SummaryStatus,
)
from app.domain.outcomes import ActionItem, ActionItemStatus, Decision, OutcomeSource
from app.domain.transcript import UtterancePage
from app.services.ingestion import UploadedMeeting


class UploadResponse(BaseModel):
    id: UUID
    title: str
    status: MeetingStatus
    utterance_count: int
    speakers: list[str]
    duration_s: float

    @classmethod
    def from_uploaded(cls, uploaded: UploadedMeeting) -> "UploadResponse":
        meeting = uploaded.meeting
        return cls(
            id=meeting.id,
            title=meeting.title,
            status=meeting.status,
            utterance_count=uploaded.utterance_count,
            speakers=uploaded.speakers,
            duration_s=meeting.duration_s,
        )


class MeetingListItem(BaseModel):
    id: UUID
    title: str
    meeting_date: date | None
    status: MeetingStatus
    error: str | None
    duration_s: float
    speakers: list[str]
    summary: str | None
    summary_status: SummaryStatus
    conversation_count: int
    created_at: datetime

    @classmethod
    def from_meeting(cls, meeting: Meeting) -> "MeetingListItem":
        return cls(
            id=meeting.id,
            title=meeting.title,
            meeting_date=meeting.meeting_date,
            status=meeting.status,
            error=meeting.error,
            duration_s=meeting.duration_s,
            speakers=list(meeting.speakers),
            summary=meeting.summary,
            summary_status=meeting.summary_status,
            conversation_count=meeting.conversation_count,
            created_at=meeting.created_at,
        )


class MeetingListResponse(BaseModel):
    items: list[MeetingListItem]
    next_cursor: str | None

    @classmethod
    def from_page(cls, page: MeetingPage) -> "MeetingListResponse":
        return cls(
            items=[MeetingListItem.from_meeting(m) for m in page.items],
            next_cursor=page.next_cursor,
        )


class SpeakerStatsResponse(BaseModel):
    name: str
    talk_time_s: float
    talk_time_pct: float
    utterance_count: int

    @classmethod
    def from_stats(cls, stats: SpeakerStats) -> "SpeakerStatsResponse":
        return cls(
            name=stats.name,
            talk_time_s=stats.talk_time_s,
            talk_time_pct=stats.talk_time_pct,
            utterance_count=stats.utterance_count,
        )


class OutcomeSourceResponse(BaseModel):
    """A transcript line an outcome cites; open it with GET /meetings/{id}/utterances?from_seq=."""

    seq: int
    speaker: str
    start_s: float

    @classmethod
    def from_source(cls, source: OutcomeSource) -> "OutcomeSourceResponse":
        return cls(seq=source.seq, speaker=source.speaker, start_s=source.start_s)


class DecisionResponse(BaseModel):
    id: UUID
    text: str
    made_by: list[str]
    sources: list[OutcomeSourceResponse]

    @classmethod
    def from_decision(cls, decision: Decision) -> "DecisionResponse":
        return cls(
            id=decision.id,
            text=decision.text,
            made_by=list(decision.made_by),
            sources=[OutcomeSourceResponse.from_source(s) for s in decision.sources],
        )


class ActionItemResponse(BaseModel):
    id: UUID
    task: str
    owner: str | None
    due_text: str | None
    status: ActionItemStatus
    sources: list[OutcomeSourceResponse]

    @classmethod
    def from_action_item(cls, item: ActionItem) -> "ActionItemResponse":
        return cls(
            id=item.id,
            task=item.task,
            owner=item.owner,
            due_text=item.due_text,
            status=item.status,
            sources=[OutcomeSourceResponse.from_source(s) for s in item.sources],
        )


class MeetingDetailResponse(BaseModel):
    id: UUID
    title: str
    meeting_date: date | None
    source_filename: str
    status: MeetingStatus
    error: str | None
    duration_s: float
    summary: str | None
    summary_status: SummaryStatus
    topics: list[str]
    speakers: list[SpeakerStatsResponse]
    decision_count: int
    open_action_item_count: int
    decisions: list[DecisionResponse]
    action_items: list[ActionItemResponse]
    created_at: datetime

    @classmethod
    def from_detail(cls, detail: MeetingDetail) -> "MeetingDetailResponse":
        meeting, outcomes = detail.meeting, detail.outcomes
        return cls(
            id=meeting.id,
            title=meeting.title,
            meeting_date=meeting.meeting_date,
            source_filename=meeting.source_filename,
            status=meeting.status,
            error=meeting.error,
            duration_s=meeting.duration_s,
            summary=meeting.summary,
            summary_status=meeting.summary_status,
            topics=list(meeting.topics),
            speakers=[SpeakerStatsResponse.from_stats(s) for s in detail.speakers],
            decision_count=len(outcomes.decisions),
            open_action_item_count=outcomes.open_action_item_count,
            decisions=[DecisionResponse.from_decision(d) for d in outcomes.decisions],
            action_items=[ActionItemResponse.from_action_item(a) for a in outcomes.action_items],
            created_at=meeting.created_at,
        )


class UtteranceResponse(BaseModel):
    seq: int
    speaker: str
    start_s: float
    end_s: float | None
    text: str


class UtteranceListResponse(BaseModel):
    items: list[UtteranceResponse]
    next_cursor: str | None  # pass as `from_seq` to get the next page

    @classmethod
    def from_page(cls, page: UtterancePage) -> "UtteranceListResponse":
        return cls(
            items=[
                UtteranceResponse(
                    seq=u.seq, speaker=u.speaker, start_s=u.start_s, end_s=u.end_s, text=u.text
                )
                for u in page.items
            ],
            next_cursor=str(page.next_from_seq) if page.next_from_seq is not None else None,
        )
