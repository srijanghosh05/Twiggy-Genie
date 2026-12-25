import { useCallback, useEffect, useRef, useState } from 'react'

/** Minimal typings for the Web Speech API (not in TypeScript's DOM lib everywhere). */
interface RecognitionResult { 0: { transcript: string }; isFinal: boolean }
interface RecognitionEvent { resultIndex: number; results: ArrayLike<RecognitionResult> }
interface Recognition {
  lang: string
  interimResults: boolean
  continuous: boolean
  onresult: ((e: RecognitionEvent) => void) | null
  onend: (() => void) | null
  onerror: ((e: { error: string }) => void) | null
  start(): void
  stop(): void
}
type RecognitionCtor = new () => Recognition

function recognitionCtor(): RecognitionCtor | null {
  const w = window as unknown as { SpeechRecognition?: RecognitionCtor; webkitSpeechRecognition?: RecognitionCtor }
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null
}

/** 🎤 Dictation (en-IN) into the input box. `supported` is false where the API is missing. */
export function useDictation(onText: (text: string) => void, onError?: (message: string) => void) {
  const [listening, setListening] = useState(false)
  const rec = useRef<Recognition | null>(null)
  const supported = recognitionCtor() !== null
  const cb = useRef({ onText, onError })
  useEffect(() => {
    cb.current = { onText, onError }
  })

  const stop = useCallback(() => rec.current?.stop(), [])

  const start = useCallback(() => {
    const Ctor = recognitionCtor()
    if (!Ctor) return
    const r = new Ctor()
    r.lang = 'en-IN'
    r.interimResults = true
    r.continuous = false
    r.onresult = (e) => {
      let text = ''
      for (let i = 0; i < e.results.length; i++) text += e.results[i][0].transcript
      cb.current.onText(text)
    }
    r.onerror = (e) => {
      if (e.error !== 'aborted' && e.error !== 'no-speech') {
        cb.current.onError?.(e.error === 'not-allowed' ? 'Microphone access was blocked.' : 'Voice input failed. Try typing instead.')
      }
    }
    r.onend = () => setListening(false)
    rec.current = r
    r.start()
    setListening(true)
  }, [])

  useEffect(() => () => rec.current?.stop(), [])
  return { supported, listening, start, stop }
}

const SPEAK_KEY = 'twiggy.speak'

/** 🔊 Read Genie's replies aloud. The on/off choice is remembered. */
export function useSpeaker() {
  const supported = typeof window !== 'undefined' && 'speechSynthesis' in window
  const [enabled, setEnabled] = useState(() => supported && localStorage.getItem(SPEAK_KEY) === '1')

  const toggle = useCallback(() => {
    setEnabled((on) => {
      const next = !on
      localStorage.setItem(SPEAK_KEY, next ? '1' : '0')
      if (!next) window.speechSynthesis.cancel()
      return next
    })
  }, [])

  const speak = useCallback((text: string) => {
    if (!supported || !enabled || !text) return
    window.speechSynthesis.cancel()
    const u = new SpeechSynthesisUtterance(text)
    u.lang = 'en-IN'
    window.speechSynthesis.speak(u)
  }, [supported, enabled])

  const silence = useCallback(() => {
    if (supported) window.speechSynthesis.cancel()
  }, [supported])

  return { supported, enabled, toggle, speak, silence }
}
