import { type DragEvent, type FormEvent, useId, useRef, useState } from 'react'
import { Link } from 'react-router'

import { ApiError, type UploadResponse } from '../../api/client'
import { Button } from '../../components/Button'
import { Card } from '../../components/Card'
import { Icon } from '../../components/Icon'
import { ErrorState } from '../../components/States'
import { formatDuration, plural } from '../../lib/format'
import { useUploadMeeting } from './queries'
import { ACCEPTED_EXTENSIONS, MAX_TITLE_LENGTH, checkFile, titleFromFilename } from './uploadRules'
import './UploadCard.css'

/** How many line errors to list before "and N more". */
const SHOWN_LINE_ERRORS = 8

/**
 * Drop or pick a .txt/.vtt transcript, optionally give it a title and date, and upload it.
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
  const upload = useUploadMeeting()

  function choose(chosen: File | undefined) {
    if (!chosen) return
    upload.reset()
    setUploaded(null)
    const problem = checkFile(chosen)
    setFileProblem(problem)
    setFile(problem ? null : chosen)
  }

  function onDrop(event: DragEvent) {
    event.preventDefault()
    setDragging(false)
    choose(event.dataTransfer.files[0])
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    if (!file) return
    upload.mutate(
      { file, title: title || undefined, meetingDate: meetingDate || undefined },
      {
        onSuccess: (response) => {
          setUploaded(response)
          onUploaded?.(response.id)
          setFile(null)
          setTitle('')
          setMeetingDate('')
          formRef.current?.reset()
        },
      },
    )
  }

  return (
    <Card title="Upload a transcript" icon="upload" className="upload">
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
            <Icon name={file ? 'file' : 'upload'} size={22} />
          </span>
          {file ? (
            <>
              <strong>{file.name}</strong>
              <span className="muted">{(file.size / 1024).toFixed(1)} KB · click to change</span>
            </>
          ) : (
            <>
              <strong>Drop a transcript here, or click to browse</strong>
              <span className="muted">.txt or .vtt with speakers and timestamps · up to 5 MB</span>
            </>
          )}
        </label>

        {fileProblem && (
          <p className="upload__problem" role="alert">
            {fileProblem}
          </p>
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

        <Button type="submit" variant="primary" icon="upload" disabled={!file || upload.isPending}>
          {upload.isPending ? 'Uploading…' : 'Upload and analyse'}
        </Button>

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
