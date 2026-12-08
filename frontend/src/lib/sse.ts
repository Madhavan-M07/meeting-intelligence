/**
 * Parser for Server-Sent Events (text/event-stream). `EventSource` only supports GET, and the
 * chat endpoint is a POST, so the stream is read with fetch and parsed here.
 * Spec: https://html.spec.whatwg.org/multipage/server-sent-events.html#parsing-an-event-stream
 */

export type SseMessage = { event: string; data: string }

/** Feed text as it arrives; complete messages come back. Text can be split anywhere. */
export function createSseParser(): (chunk: string) => SseMessage[] {
  let buffer = ''
  return (chunk) => {
    buffer += chunk.replace(/\r\n?/g, '\n')
    const blocks = buffer.split('\n\n')
    buffer = blocks.pop() ?? '' // the last block may still be incomplete
    return blocks.map(parseBlock).filter((message): message is SseMessage => message !== null)
  }
}

function parseBlock(block: string): SseMessage | null {
  let event = 'message'
  const data: string[] = []
  for (const line of block.split('\n')) {
    if (line === '' || line.startsWith(':')) continue // comments are keep-alives
    const colon = line.indexOf(':')
    const field = colon === -1 ? line : line.slice(0, colon)
    const value = colon === -1 ? '' : line.slice(colon + 1).replace(/^ /, '')
    if (field === 'event') event = value
    else if (field === 'data') data.push(value)
  }
  return data.length > 0 ? { event, data: data.join('\n') } : null
}
