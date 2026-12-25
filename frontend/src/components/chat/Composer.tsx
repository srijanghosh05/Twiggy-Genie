import { Mic, MicOff, SendHorizontal, Square, Volume2, VolumeX } from 'lucide-react'
import { forwardRef, useEffect, useImperativeHandle, useRef, useState, type KeyboardEvent } from 'react'
import { useDictation, useSpeaker } from '../../hooks/useSpeech'
import { useToast } from '../ui/Toast'

export interface ComposerHandle {
  focus: () => void
}

interface Props {
  streaming: boolean
  onSend: (text: string) => void
  onStop: () => void
  speaker: ReturnType<typeof useSpeaker>
}

const MAX_CHARS = 2000

/** Auto-growing input. Enter sends, Shift+Enter adds a line; disabled while Genie answers. */
export const Composer = forwardRef<ComposerHandle, Props>(function Composer({ streaming, onSend, onStop, speaker }, ref) {
  const [text, setText] = useState('')
  const area = useRef<HTMLTextAreaElement>(null)
  const toast = useToast()
  const base = useRef('')
  const dictation = useDictation(
    (spoken) => setText(`${base.current}${base.current && spoken ? ' ' : ''}${spoken}`),
    (msg) => toast(msg, 'error'),
  )

  useImperativeHandle(ref, () => ({ focus: () => area.current?.focus() }), [])

  useEffect(() => {
    const el = area.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`
  }, [text])

  // Back to the input once Genie has answered.
  useEffect(() => {
    if (!streaming) area.current?.focus()
  }, [streaming])

  const send = () => {
    const t = text.trim()
    if (!t || streaming) return
    dictation.stop()
    onSend(t)
    setText('')
  }

  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault()
      send()
    }
  }

  const mic = () => {
    if (dictation.listening) dictation.stop()
    else {
      base.current = text.trim()
      dictation.start()
    }
  }

  return (
    <div className="glass flex items-end gap-1.5 rounded-2xl p-1.5 shadow-xl shadow-black/30 transition focus-within:border-saffron/50 focus-within:ring-2 focus-within:ring-saffron/20">
      {dictation.supported && (
        <button type="button" onClick={mic} disabled={streaming}
          aria-label={dictation.listening ? 'Stop voice input' : 'Speak your message'} aria-pressed={dictation.listening}
          className={`grid size-10 shrink-0 place-items-center rounded-xl transition disabled:opacity-40 ${
            dictation.listening ? 'bg-coral/20 text-coral motion-safe:animate-pulse' : 'text-ink-400 hover:bg-white/5 hover:text-ink-100'}`}>
          {dictation.listening ? <MicOff size={18} /> : <Mic size={18} />}
        </button>
      )}
      <textarea
        ref={area}
        rows={1}
        value={text}
        maxLength={MAX_CHARS}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={onKey}
        disabled={streaming}
        aria-label="Message Genie"
        placeholder={streaming ? 'Genie is working…' : dictation.listening ? 'Listening…' : 'Ask Genie for food…'}
        className="max-h-[200px] min-h-10 flex-1 resize-none bg-transparent px-2 py-2.5 text-[15px] text-ink-100 outline-none placeholder:text-ink-400 disabled:opacity-60"
        style={{ outline: 'none' }}
      />
      {speaker.supported && (
        <button type="button" onClick={speaker.toggle} aria-pressed={speaker.enabled}
          aria-label={speaker.enabled ? 'Stop reading replies aloud' : 'Read replies aloud'}
          className={`grid size-10 shrink-0 place-items-center rounded-xl transition ${
            speaker.enabled ? 'text-saffron hover:bg-white/5' : 'text-ink-400 hover:bg-white/5 hover:text-ink-100'}`}>
          {speaker.enabled ? <Volume2 size={18} /> : <VolumeX size={18} />}
        </button>
      )}
      {streaming ? (
        <button type="button" onClick={onStop} aria-label="Stop"
          className="grid size-10 shrink-0 place-items-center rounded-xl bg-ink-700 text-ink-100 hover:bg-ink-600">
          <Square size={15} fill="currentColor" />
        </button>
      ) : (
        <button type="button" onClick={send} disabled={!text.trim()} aria-label="Send"
          className="accent-gradient grid size-10 shrink-0 place-items-center rounded-xl text-ink-950 transition hover:brightness-110 disabled:opacity-40 disabled:grayscale">
          <SendHorizontal size={18} />
        </button>
      )}
    </div>
  )
})
