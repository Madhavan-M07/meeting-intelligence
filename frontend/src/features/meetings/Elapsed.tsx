import { useEffect, useState } from 'react'

/**
 * Seconds since this appeared, ticking, followed by a hint about how long it usually takes.
 * The hint may depend on the seconds so far, e.g. to explain a longer wait.
 */
export function Elapsed({ hint }: { hint: string | ((seconds: number) => string) }) {
  const [start] = useState(() => Date.now())
  const [now, setNow] = useState(start)
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [])
  const seconds = Math.round((now - start) / 1000)
  return (
    <>
      <span className="mono">{seconds}s</span> · {typeof hint === 'string' ? hint : hint(seconds)}
    </>
  )
}
