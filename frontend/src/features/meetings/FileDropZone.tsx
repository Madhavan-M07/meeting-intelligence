import { type DragEvent, useState } from 'react'

import { Icon } from '../../components/Icon'
import { ACCEPTED_EXTENSIONS, isAudioFile } from './uploadRules'

const KILOBYTE = 1024

/**
 * The drop area of the upload card: drop a file or click to browse. Styled by UploadCard.css.
 * `onChoose` gets the picked file (undefined if the picker was cancelled).
 */
export function FileDropZone({
  inputId,
  file,
  onChoose,
}: {
  inputId: string
  file: File | null
  onChoose: (file: File | undefined) => void
}) {
  const [dragging, setDragging] = useState(false)

  function onDrop(event: DragEvent) {
    event.preventDefault()
    setDragging(false)
    onChoose(event.dataTransfer.files[0])
  }

  return (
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
        onChange={(event) => onChoose(event.target.files?.[0])}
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
            .txt or .vtt with speakers and timestamps (up to 5 MB) · .mp3, .wav or .m4a recording
            (up to 15 MB)
          </span>
        </>
      )}
    </label>
  )
}

function formatSize(bytes: number): string {
  const kilobytes = bytes / KILOBYTE
  return kilobytes < KILOBYTE
    ? `${kilobytes.toFixed(1)} KB`
    : `${(kilobytes / KILOBYTE).toFixed(1)} MB`
}
