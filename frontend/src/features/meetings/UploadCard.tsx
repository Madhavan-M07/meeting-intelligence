import { type FormEvent, useId, useRef, useState } from 'react'

import { type UploadResponse } from '../../api/client'
import { Button } from '../../components/Button'
import { Card } from '../../components/Card'
import { ErrorState } from '../../components/States'
import { FileDropZone } from './FileDropZone'
import { ListeningStatus } from './ListeningStatus'
import { TranscriptReview } from './TranscriptReview'
import { UploadError, UploadSuccess } from './UploadResult'
import { useTranscribeAudio, useUploadMeeting } from './queries'
import {
  MAX_TITLE_LENGTH,
  checkFile,
  dateFromFilename,
  isAudioFile,
  titleFromFilename,
} from './uploadRules'
import './UploadCard.css'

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
    // A date in the file name is only a suggestion: it fills the field, which the user can change.
    const suggestedDate = chosen && !problem ? dateFromFilename(chosen.name) : null
    if (suggestedDate) setMeetingDate(suggestedDate)
    if (!chosen) formRef.current?.reset()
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
        <FileDropZone inputId={inputId} file={file} onChoose={choose} />

        {fileProblem && (
          <p className="upload__problem" role="alert">
            {fileProblem}
          </p>
        )}

        {transcribe.isPending && file && <ListeningStatus fileName={file.name} />}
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

/** The reviewed draft, uploaded as an ordinary canonical .txt transcript. */
function draftAsFile(draft: Draft): File {
  const name = draft.fromFile.replace(/\.[^.]+$/, '') + '.txt'
  return new File([draft.text], name, { type: 'text/plain' })
}
