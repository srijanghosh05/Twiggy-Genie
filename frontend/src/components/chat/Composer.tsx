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
    <div className="flex items-end gap-1 rounded-xl border border-line bg-surface p-1.5 shadow-md shadow-black/5 transition-colors focus-within:border-accent focus-within:ring-2 focus-within:ring-accent/25">
      {dictation.supported && (
        <button type="button" onClick={mic} disabled={streaming}
          aria-label={dictation.listening ? 'Stop voice input' : 'Speak your message'} aria-pressed={dictation.listening}
          className={`grid size-11 shrink-0 place-items-center rounded-lg transition-colors disabled:opacity-40 ${
            dictation.listening ? 'animate-bob bg-danger/15 text-danger' : 'text-muted hover:bg-sunken hover:text-fg'}`}>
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
        placeholder={streaming ? 'Genie is working' : dictation.listening ? 'Listening' : 'Ask for food'}
        className="max-h-[200px] min-h-11 min-w-0 flex-1 resize-none bg-transparent px-2.5 py-2.5 text-lg leading-6 outline-none placeholder:text-muted disabled:opacity-60"
        style={{ outline: 'none' }}
      />
      {speaker.supported && (
        <button type="button" onClick={speaker.toggle} aria-pressed={speaker.enabled}
          aria-label={speaker.enabled ? 'Stop reading replies aloud' : 'Read replies aloud'}
          className={`grid size-11 shrink-0 place-items-center rounded-lg transition-colors ${
            speaker.enabled ? 'text-accent hover:bg-sunken' : 'text-muted hover:bg-sunken hover:text-fg'}`}>
          {speaker.enabled ? <Volume2 size={18} /> : <VolumeX size={18} />}
        </button>
      )}
      {streaming ? (
        <button type="button" onClick={onStop} aria-label="Stop"
          className="grid size-11 shrink-0 place-items-center rounded-lg bg-sunken text-fg transition-colors hover:bg-line">
          <Square size={15} fill="currentColor" />
        </button>
      ) : (
        <button type="button" onClick={send} disabled={!text.trim()} aria-label="Send"
          className="grid size-11 shrink-0 place-items-center rounded-lg bg-turmeric text-[#231a00] transition active:scale-90 hover:bg-[#ffc63a] disabled:bg-sunken disabled:text-muted">
          <SendHorizontal size={18} />
        </button>
      )}
    </div>
  )
})
