import { Mic, Square, Volume2, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { api, errorText } from '../lib/api'
import { useStatus } from '../lib/queries'
import { useStored } from '../lib/stored'
import { IconButton, Notice } from './ui'

const MAX_SECONDS = 120

/** IDs of replies to questions that were spoken. They are read aloud once they are complete. */
export const askedAloud = new Set<string>()

/** Off on this server, or a browser that has no microphone access (it needs HTTPS or localhost). */
const canRecord = () => !!navigator.mediaDevices && 'MediaRecorder' in window

const microphoneError = (error: unknown) => {
  const name = error instanceof DOMException ? error.name : ''
  if (name === 'NotAllowedError') return "The browser isn't allowed to use the microphone. Allow it in the site settings, then try again."
  if (name === 'NotFoundError') return 'No microphone found.'
  return "The microphone can't be used right now. Another app may be using it."
}

type State = 'idle' | 'starting' | 'recording' | 'transcribing'

/** Records a question and hands over its text. The text is checked by the user before it is asked. */
export function useDictation(onText: (text: string) => void) {
  const { data: status } = useStatus()
  const [state, setState] = useState<State>('idle')
  const [seconds, setSeconds] = useState(0)
  const [error, setError] = useState('')
  const [stream, setStream] = useState<MediaStream>()
  const recorder = useRef<MediaRecorder>(undefined)
  const gone = useRef(false)

  const release = () => recorder.current?.stream.getTracks().forEach((track) => track.stop())
  useEffect(() => {
    gone.current = false
    return () => {
      gone.current = true
      release()
    }
  }, [])

  useEffect(() => {
    if (state !== 'recording') return
    const start = Date.now()
    const timer = setInterval(() => {
      const passed = Math.floor((Date.now() - start) / 1000)
      setSeconds(passed)
      if (passed >= MAX_SECONDS) recorder.current?.stop()
    }, 250)
    return () => clearInterval(timer)
  }, [state])

  const transcribe = async (recording: Blob) => {
    setState('transcribing')
    const form = new FormData()
    form.append('file', recording, 'question')
    try {
      const { text } = await api<{ text: string }>('voice/transcriptions', { form })
      if (!gone.current) onText(text)
    } catch (e) {
      setError(errorText(e))
    }
    setState('idle')
  }

  const start = async () => {
    setError('')
    setSeconds(0)
    setState('starting')
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      if (gone.current) return stream.getTracks().forEach((track) => track.stop())
      const parts: Blob[] = []
      const current = (recorder.current = new MediaRecorder(stream, { audioBitsPerSecond: 32_000 }))
      current.ondataavailable = (e) => parts.push(e.data)
      current.onstop = () => {
        release()
        if (!gone.current) transcribe(new Blob(parts, { type: current.mimeType }))
      }
      current.start()
      setStream(stream)
      setState('recording')
    } catch (e) {
      setError(microphoneError(e))
      setState('idle')
    }
  }

  return {
    available: !!status?.voices && canRecord(),
    state, seconds, error, stream, start,
    clearError: () => setError(''),
    stop: () => recorder.current?.stop(),
    cancel: () => {
      recorder.current!.onstop = release
      recorder.current!.stop()
      setState('idle')
    },
  }
}

type Dictation = ReturnType<typeof useDictation>

export function MicButton({ dictation, disabled }: { dictation: Dictation; disabled: boolean }) {
  if (!dictation.available) return null
  return <IconButton label="Ask by voice" disabled={disabled || dictation.state !== 'idle'} onClick={dictation.start}><Mic size={18} /></IconButton>
}

const BARS = 28

/** How loud it is, most recent on the right. It shows that the microphone hears you. */
function Meter({ stream }: { stream: MediaStream }) {
  const bars = useRef<HTMLSpanElement>(null)
  useEffect(() => {
    const context = new AudioContext()
    const analyser = new AnalyserNode(context, { fftSize: 512 })
    context.createMediaStreamSource(stream).connect(analyser)
    const samples = new Uint8Array(analyser.fftSize)
    const levels = Array<number>(BARS).fill(0)
    const timer = setInterval(() => {
      analyser.getByteTimeDomainData(samples)
      const loudness = Math.sqrt(samples.reduce((sum, s) => sum + ((s - 128) / 128) ** 2, 0) / samples.length)
      levels.push(Math.min(1, loudness * 5))
      levels.shift()
      levels.forEach((level, i) => { (bars.current!.children[i] as HTMLElement).style.transform = `scaleY(${0.12 + level * 0.88})` })
    }, 70)
    return () => {
      clearInterval(timer)
      void context.close()
    }
  }, [stream])
  return <span className="meter" ref={bars} aria-hidden>{Array.from({ length: BARS }, (_, i) => <i key={i} />)}</span>
}

/** Takes the place of the composer's buttons while a question is recorded. */
export function RecordingRow({ dictation }: { dictation: Dictation }) {
  const { state, seconds, stream, stop, cancel } = dictation
  if (state === 'transcribing') return <p className="composer-row recording" role="status"><span className="working">Turning speech into text</span></p>
  return (
    <div className="composer-row recording">
      <span role="status" className="on-air">Recording</span>
      <span className="detail" role="timer">{Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, '0')}</span>
      {stream && <Meter stream={stream} />}
      <button type="button" className="button quiet" onClick={cancel}>Cancel</button>
      <button type="button" className="button primary" autoFocus onClick={stop}><Square size={13} fill="currentColor" aria-hidden /> Done</button>
    </div>
  )
}

const SPEEDS = { '0.85': 'Slow', '1': 'Normal', '1.2': 'Fast' }

export function ListenButton({ onClick }: { onClick: () => void }) {
  const { data: status } = useStatus()
  if (!status?.voices) return null
  return <button type="button" className="button quiet" onClick={onClick}><Volume2 size={15} aria-hidden /> Listen</button>
}

/** Reads an answer aloud, starting right away. */
export function Player({ messageId, onClose }: { messageId: string; onClose: () => void }) {
  const voices = useStatus().data?.voices ?? {}
  const [voice, setVoice] = useStored('ara.voice', '')
  const [speed, setSpeed] = useStored('ara.speed', '1')
  const [audio, setAudio] = useState('')
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  const player = useRef<HTMLAudioElement>(null)
  const chosen = voice in voices ? voice : Object.keys(voices)[0]

  useEffect(() => {
    if (!chosen) return
    const request = new AbortController()
    let url = ''
    setAudio('')
    setError('')
    fetch(`/api/voice/messages/${messageId}?voice=${chosen}`, { signal: request.signal })
      .then(async (response) => {
        if (!response.ok) throw new Error((await response.json().catch(() => null))?.detail ?? "Reading aloud isn't available right now.")
        url = URL.createObjectURL(await response.blob())
        if (request.signal.aborted) URL.revokeObjectURL(url)
        else setAudio(url)
      })
      .catch((e) => request.signal.aborted || setError(e instanceof TypeError ? "Can't reach the server. Check your connection." : errorText(e)))
    return () => {
      request.abort()
      URL.revokeObjectURL(url)
    }
  }, [messageId, chosen, attempt])

  useEffect(() => {
    if (player.current) player.current.playbackRate = Number(speed)
  }, [speed, audio])

  if (error) return <Notice tone="error" action={<button type="button" className="button" onClick={() => setAttempt((n) => n + 1)}>Try again</button>}>{error}</Notice>
  return (
    <div className="player" role="group" aria-label="Answer read aloud">
      {audio
        ? <audio ref={player} src={audio} controls autoPlay onPlay={(e) => document.querySelectorAll('audio').forEach((a) => a !== e.currentTarget && a.pause())} />
        : <span className="working detail" role="status">Preparing audio</span>}
      <select aria-label="Voice" value={chosen} onChange={(e) => setVoice(e.target.value)}>
        {Object.entries(voices).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
      </select>
      <select aria-label="Speed" value={speed} onChange={(e) => setSpeed(e.target.value)}>
        {Object.entries(SPEEDS).sort(([a], [b]) => Number(a) - Number(b)).map(([rate, name]) => <option key={rate} value={rate}>{name}</option>)}
      </select>
      <IconButton label="Stop reading aloud" onClick={onClose}><X size={16} /></IconButton>
      <p className="detail">Read by Microsoft's speech service, which receives the text of this answer.</p>
    </div>
  )
}
