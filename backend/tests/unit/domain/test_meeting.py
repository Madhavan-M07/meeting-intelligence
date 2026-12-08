from app.domain.meeting import SpeakerStats, SpeakerTalkTime, speaker_stats


def test_speaker_stats_adds_share_of_talk_time_and_keeps_order() -> None:
    stats = speaker_stats([SpeakerTalkTime("Priya", 30.0, 3), SpeakerTalkTime("Bob", 10.0, 2)])

    assert stats == (
        SpeakerStats("Priya", 30.0, 75.0, 3),
        SpeakerStats("Bob", 10.0, 25.0, 2),
    )


def test_speaker_stats_rounds_to_one_decimal() -> None:
    stats = speaker_stats([SpeakerTalkTime(n, 1.0, 1) for n in ("A", "B", "C")])

    assert [s.talk_time_pct for s in stats] == [33.3, 33.3, 33.3]


def test_speaker_stats_with_no_talk_time_is_zero_not_an_error() -> None:
    stats = speaker_stats([SpeakerTalkTime("Priya", 0.0, 1)])

    assert stats[0].talk_time_pct == 0.0
