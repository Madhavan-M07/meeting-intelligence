import { type DragEvent, type FormEvent, useId, useRef, useState } from 'react'
import { Link } from 'react-router'

import { ApiError, type UploadResponse } from '../../api/client'
import { Button } from '../../components/Button'
import { Card } from '../../components/Card'
import { Icon } from '../../components/Icon'
import { ErrorState } from '../../components/States'
import { formatDuration, plural } from '../../lib/format'
import { Elapsed } from './Elapsed'
import { TranscriptReview } from './TranscriptReview'
import { useTranscribeAudio, useUploadMeeting } from './queries'
import {
  ACCEPTED_EXTENSIONS,
  MAX_TITLE_LENGTH,
  checkFile,
  isAudioFile,
  titleFromFilename,
} from './uploadRules'
import './UploadCard.css'

/** How many line errors to list before "and N more". */
const SHOWN_LINE_ERRORS = 8
const KILOBYTE = 1024

/** After this long, the hint says the local model may be transcribing instead (ADR 0011). */
const SLOW_TRANSCRIPTION_S = 15

/** A draft transcript made from a recording, being reviewed before upload. */
type Draft = { text: string; fromFile: string; speakersSeparated: boolean }

/**
 * Drop or pick a .txt/.vtt transcript, optionally give it a title and date, and upload it.
 * A recording (.mp3/.wav/.m4a) is transcribed first; the user reviews the draft, then uploads it.
 * `onUploaded` gets the new meeting's id, e.g. to follow its progress.
 */
export function UploadCard({ onUploaded }: { onUploaded?: (meetingId: string) => void }) {
  const inputId = useId()
  const formRef = useRef<HTMLFormElement>(null)
  const [file, setFile] = useState<File | null>(null)
  const [fileProblem, setFileProblem] = useState<string | null>(null)
  const [title, setTitle] = useState('')
  const [meetingDate, setMeetingDate] = useState('')
  const [dragging, setDragging] = useState(false)
  const [uploaded, setUploaded] = useState<UploadResponse | null>(null)
  const [draft, setDraft] = useState<Draft | null>(null)
  const upload = useUploadMeeting()
  const transcribe = useTranscribeAudio()
  const needsTranscribing = file !== null && isAudioFile(file) && draft === null

  function choose(chosen: File | undefined, clear = false) {
    if (!chosen && !clear) return
    upload.reset()
    transcribe.reset()
    setUploaded(null)
    setDraft(null)
    const problem = chosen ? checkFile(chosen) : null
    setFileProblem(problem)
    setFile(problem ? null : (chosen ?? null))
    if (!chosen) formRef.current?.reset()
  }

  function onDrop(event: DragEvent) {
    event.preventDefault()
    setDragging(false)
    choose(event.dataTransfer.files[0])
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    if (!file) return
    if (needsTranscribing) {
      transcribe.mutate(file, {
        onSuccess: (response) =>
          setDraft({
            text: response.transcript,
            fromFile: file.name,
            speakersSeparated: response.speakers_separated,
          }),
      })
      return
    }
    const toUpload = draft ? draftAsFile(draft) : file
    upload.mutate(
      { file: toUpload, title: title || undefined, meetingDate: meetingDate || undefined },
      {
        onSuccess: (response) => {
          setUploaded(response)
          onUploaded?.(response.id)
          setFile(null)
          setDraft(null)
          setTitle('')
          setMeetingDate('')
          formRef.current?.reset()
        },
      },
    )
  }

  return (
    <Card title="Upload a transcript or recording" icon="upload" className="upload">
      <form ref={formRef} onSubmit={submit} className="upload__form">
        <label
          htmlFor={inputId}
          className={[
            'upload__drop',
            dragging && 'upload__drop--active',
            file && 'upload__drop--chosen',
          ]
            .filter(Boolean)
            .join(' ')}
          onDragOver={(event) => {
            event.preventDefault()
            setDragging(true)
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={onDrop}
        >
          <input
            id={inputId}
            type="file"
            accept={ACCEPTED_EXTENSIONS.join(',')}
            className="visually-hidden"
            onChange={(event) => choose(event.target.files?.[0])}
          />
          <span className="upload__drop-icon">
            <Icon name={file ? (isAudioFile(file) ? 'mic' : 'file') : 'upload'} size={22} />
          </span>
          {file ? (
            <>
              <strong>{file.name}</strong>
              <span className="muted">{formatSize(file.size)} · click to change</span>
            </>
          ) : (
            <>
              <strong>Drop a transcript or a recording here, or click to browse</strong>
              <span className="muted">
                .txt or .vtt with speakers and timestamps (up to 5 MB) · .mp3, .wav or .m4a
                recording (up to 15 MB)
              </span>
            </>
          )}
        </label>

        {fileProblem && (
          <p className="upload__problem" role="alert">
            {fileProblem}
          </p>
        )}

        {transcribe.isPending && file && (
          <div className="upload__listening" role="status">
            <span className="upload__pulse" aria-hidden="true" />
            <div>
              <strong>Listening to {file.name}…</strong>
              <div className="muted">
                <Elapsed hint={listeningHint} />
              </div>
            </div>
          </div>
        )}
        {transcribe.isError && <ErrorState error={transcribe.error} />}
        {draft && (
          <TranscriptReview
            text={draft.text}
            speakersSeparated={draft.speakersSeparated}
            onChange={(text) => setDraft({ ...draft, text })}
          />
        )}

        <div className="upload__fields">
          <label className="field">
            <span>Title</span>
            <input
              type="text"
              maxLength={MAX_TITLE_LENGTH}
              placeholder={file ? titleFromFilename(file.name) : 'Defaults to the file name'}
              value={title}
              onChange={(event) => setTitle(event.target.value)}
            />
          </label>
          <label className="field">
            <span>Meeting date</span>
            <input
              type="date"
              value={meetingDate}
              onChange={(event) => setMeetingDate(event.target.value)}
            />
          </label>
        </div>

        <div className="upload__actions">
          {needsTranscribing ? (
            <Button type="submit" variant="primary" icon="mic" disabled={transcribe.isPending}>
              {transcribe.isPending ? 'Transcribing…' : 'Transcribe recording'}
            </Button>
          ) : (
            <Button
              type="submit"
              variant="primary"
              icon="upload"
              disabled={!file || upload.isPending || draft?.text.trim() === ''}
            >
              {upload.isPending ? 'Uploading…' : 'Upload and analyse'}
            </Button>
          )}
          {draft && (
            <Button variant="ghost" onClick={() => choose(undefined, true)}>
              Discard draft
            </Button>
          )}
        </div>

        {upload.isError && <UploadError error={upload.error} />}
        {uploaded && <UploadSuccess meeting={uploaded} />}

        <details className="upload__help">
          <summary>Accepted format</summary>
          <pre className="mono">
            {
              '[00:01:23] Alice: We should ship the beta on Friday.\n[00:01:31] Bob: Agreed, but QA needs two more days.'
            }
          </pre>
          <p className="muted">WebVTT exports from Teams, Zoom or Meet also work.</p>
          <p className="muted">
            Recordings (.mp3, .wav, .m4a) are transcribed by Gemini first. You check the speakers
            and the text, then upload. Needs a Gemini API key.
          </p>
        </details>
      </form>
    </Card>
  )
}

/** A rejected file lists the lines that failed (422 from the parser). */
function UploadError({ error }: { error: Error }) {
  const lineErrors = error instanceof ApiError ? (error.problem.errors ?? []) : []
  return (
    <div className="upload__error">
      <ErrorState error={error} />
      {lineErrors.length > 0 && (
        <ul className="upload__lines">
          {lineErrors.slice(0, SHOWN_LINE_ERRORS).map((item, index) => (
            <li key={index}>
              {item.line !== undefined && <span className="mono">Line {item.line}</span>}{' '}
              {item.reason}
            </li>
          ))}
          {lineErrors.length > SHOWN_LINE_ERRORS && (
            <li className="muted">and {lineErrors.length - SHOWN_LINE_ERRORS} more</li>
          )}
        </ul>
      )}
    </div>
  )
}

function UploadSuccess({ meeting }: { meeting: UploadResponse }) {
  return (
    <div className="upload__success" role="status">
      <Icon name="check" />
      <div>
        <strong>{meeting.title}</strong> uploaded
        <div className="muted">
          {plural(meeting.utterance_count, 'line')} · {plural(meeting.speakers.length, 'speaker')} ·{' '}
          {formatDuration(meeting.duration_s)}. Analysing now: follow it in the briefing.
        </div>
      </div>
      <Link to={`/meetings/${meeting.id}`} className="upload__open">
        Open
      </Link>
    </div>
  )
}

/** The reviewed draft, uploaded as an ordinary canonical .txt transcript. */
function draftAsFile(draft: Draft): File {
  const name = draft.fromFile.replace(/\.[^.]+$/, '') + '.txt'
  return new File([draft.text], name, { type: 'text/plain' })
}

function formatSize(bytes: number): string {
  const kilobytes = bytes / KILOBYTE
  return kilobytes < KILOBYTE
    ? `${kilobytes.toFixed(1)} KB`
    : `${(kilobytes / KILOBYTE).toFixed(1)} MB`
}

function listeningHint(seconds: number): string {
  return seconds < SLOW_TRANSCRIPTION_S
    ? 'Gemini writes down who said what, and when. Usually 10–60 s.'
    : 'Still working. If Gemini is busy, this computer transcribes it instead: about 1 minute ' +
        'for every 5–10 minutes of audio. You can wait here.'
}
