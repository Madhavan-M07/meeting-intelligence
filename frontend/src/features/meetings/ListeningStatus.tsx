import { Elapsed } from './Elapsed'

/** After this long, the hint says the local model may be transcribing instead (ADR 0011). */
const SLOW_TRANSCRIPTION_S = 15

/** Shown while a recording is being transcribed. Styled by UploadCard.css. */
export function ListeningStatus({ fileName }: { fileName: string }) {
  return (
    <div className="upload__listening" role="status">
      <span className="upload__pulse" aria-hidden="true" />
      <div>
        <strong>Listening to {fileName}…</strong>
        <div className="muted">
          <Elapsed hint={listeningHint} />
        </div>
      </div>
    </div>
  )
}

function listeningHint(seconds: number): string {
  return seconds < SLOW_TRANSCRIPTION_S
    ? 'Gemini writes down who said what, and when. Usually 10–60 s.'
    : 'Still working. If Gemini is busy, this computer transcribes it instead: about 1 minute ' +
        'for every 5–10 minutes of audio. You can wait here.'
}
