import { useEffect, useMemo, useRef, useState } from 'react'

import { SpeakerTag } from '../../components/Avatar'
import { Card } from '../../components/Card'
import { Icon } from '../../components/Icon'
import { EmptyState, ErrorState, Skeleton } from '../../components/States'
import { formatClock, plural } from '../../lib/format'
import { highlight } from './highlight'
import { useTranscript } from './useTranscript'
import './TranscriptView.css'

type TranscriptViewProps = {
  meetingId: string
  /** The line to scroll to and highlight (a citation, decision or action item points here). */
  activeSeq: number | null
  onSelectLine: (seq: number) => void
}

/** Timestamped, speaker-tagged lines with search and jump-to-line. */
export function TranscriptView({ meetingId, activeSeq, onSelectLine }: TranscriptViewProps) {
  const transcript = useTranscript(meetingId)
  const [search, setSearch] = useState('')
  const [speaker, setSpeaker] = useState('')
  const listRef = useRef<HTMLOListElement>(null)

  const speakers = useMemo(
    () => [...new Set(transcript.utterances.map((line) => line.speaker))],
    [transcript.utterances],
  )
  const needle = search.trim().toLowerCase()
  const filtering = needle !== '' || speaker !== ''
  const visible = transcript.utterances.filter(
    (line) =>
      (!speaker || line.speaker === speaker) &&
      (!needle || line.text.toLowerCase().includes(needle)),
  )
  const activeHidden = activeSeq !== null && filtering && !visible.some((l) => l.seq === activeSeq)
  const activeLoaded = transcript.utterances.some((line) => line.seq === activeSeq)

  // Scroll the cited line into view once it has loaded (later pages load in the background).
  useEffect(() => {
    if (activeSeq === null || !activeLoaded) return
    const row = listRef.current?.querySelector(`[data-seq="${activeSeq}"]`)
    row?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }, [activeSeq, activeLoaded, filtering])

  function clearFilters() {
    setSearch('')
    setSpeaker('')
  }

  return (
    <Card
      title="Transcript"
      icon="file"
      className="transcript"
      actions={
        transcript.utterances.length > 0 && (
          <span className="muted transcript__count">
            {filtering
              ? `${visible.length} of ${transcript.utterances.length}`
              : plural(transcript.utterances.length, 'line')}
            {transcript.isLoadingMore && ' · loading…'}
          </span>
        )
      }
    >
      <div className="transcript__tools">
        <label className="transcript__search">
          <Icon name="search" size={16} />
          <span className="visually-hidden">Search the transcript</span>
          <input
            type="search"
            placeholder="Search the transcript…"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
        </label>
        {speakers.length > 1 && (
          <label>
            <span className="visually-hidden">Filter by speaker</span>
            <select
              className="transcript__speaker"
              value={speaker}
              onChange={(event) => setSpeaker(event.target.value)}
            >
              <option value="">All speakers</option>
              {speakers.map((name) => (
                <option key={name}>{name}</option>
              ))}
            </select>
          </label>
        )}
      </div>

      {activeHidden && (
        <p className="transcript__hidden-note">
          The selected line is hidden by your filter.{' '}
          <button type="button" className="link-button" onClick={clearFilters}>
            Show all lines
          </button>
        </p>
      )}

      {transcript.isPending ? (
        <Skeleton lines={8} />
      ) : transcript.error && transcript.utterances.length === 0 ? (
        <ErrorState error={transcript.error} onRetry={transcript.retry} />
      ) : visible.length === 0 ? (
        <EmptyState icon="search" title="No lines match">
          <button type="button" className="link-button" onClick={clearFilters}>
            Clear the filters
          </button>
        </EmptyState>
      ) : (
        <ol ref={listRef} className="transcript__lines">
          {visible.map((line) => (
            <li
              key={line.seq}
              data-seq={line.seq}
              className={line.seq === activeSeq ? 'transcript__line is-active' : 'transcript__line'}
            >
              <button
                type="button"
                className="transcript__time mono"
                onClick={() => onSelectLine(line.seq)}
                aria-label={`Select line at ${formatClock(line.start_s)}`}
              >
                {formatClock(line.start_s)}
              </button>
              <span className="transcript__dot" aria-hidden="true" />
              <div className="transcript__body">
                <SpeakerTag name={line.speaker} />
                <p>{highlight(line.text, search)}</p>
              </div>
            </li>
          ))}
        </ol>
      )}
      {transcript.error && transcript.utterances.length > 0 && (
        <ErrorState error={transcript.error} onRetry={transcript.retry} />
      )}
    </Card>
  )
}
