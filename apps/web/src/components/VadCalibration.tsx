// SPDX-License-Identifier: Apache-2.0
import { useState, useEffect, useRef, useCallback } from 'react'
import type { UseVadReturn, VadSettings } from '../hooks/useVad'
import { useSteamAchievements, SteamAchievement } from '../hooks/useSteamAchievements'
import { useTranslation } from '../i18n'
import { HANDS_FREE_WAIT_CHOICES_MS } from '../lib/voicePrefs'

interface VadCalibrationProps {
  vad: UseVadReturn
  stream: MediaStream | null
  onDone: () => void
  /**
   * Hands-free: how long the player must be quiet before their words are sent,
   * and the callback that changes it. The choice is shown when both are given.
   */
  waitMs?: number
  onWaitMsChange?: (ms: number) => void
}

type Phase = 'ready' | 'countdown' | 'recording' | 'done' | 'error'

const CALIBRATION_SECONDS = 3

export default function VadCalibration({ vad, stream, onDone, waitMs, onWaitMsChange }: VadCalibrationProps) {
  const { t } = useTranslation()
  const [phase, setPhase] = useState<Phase>('ready')
  const [countdown, setCountdown] = useState(CALIBRATION_SECONDS)
  const [settings, setLocalSettings] = useState<VadSettings>(vad.settings)
  const { unlock } = useSteamAchievements()

  // Read through a ref so beginRecording keeps its current dependency list.
  const unlockRef = useRef(unlock)
  unlockRef.current = unlock

  const recorderRef = useRef<MediaRecorder | null>(null)
  const chunksRef = useRef<Blob[]>([])
  const countdownTimerRef = useRef<ReturnType<typeof setInterval> | null>(null)
  const stopTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)

  // Keep local settings preview in sync with saved settings.
  useEffect(() => {
    setLocalSettings(vad.settings)
  }, [vad.settings])

  // Stop any in-progress recording and clear timers when the panel unmounts.
  useEffect(() => () => {
    if (countdownTimerRef.current !== null) {
      clearInterval(countdownTimerRef.current)
      countdownTimerRef.current = null
    }
    if (stopTimerRef.current !== null) {
      clearTimeout(stopTimerRef.current)
      stopTimerRef.current = null
    }
    const rec = recorderRef.current
    if (rec && rec.state === 'recording') rec.stop()
  }, [])

  const beginRecording = useCallback(() => {
    if (!stream) return
    chunksRef.current = []
    const mimeType = MediaRecorder.isTypeSupported('audio/webm;codecs=opus')
      ? 'audio/webm;codecs=opus'
      : MediaRecorder.isTypeSupported('audio/ogg;codecs=opus')
        ? 'audio/ogg;codecs=opus'
        : ''
    const rec = new MediaRecorder(stream, mimeType ? { mimeType } : undefined)
    recorderRef.current = rec

    rec.ondataavailable = (e) => {
      if (e.data.size > 0) chunksRef.current.push(e.data)
    }

    rec.onstop = async () => {
      const blob = new Blob(chunksRef.current, { type: rec.mimeType || 'audio/webm' })
      setPhase('recording') // brief "processing" label before calibrate resolves
      try {
        await vad.calibrate(blob)
        setPhase('done')
        void unlockRef.current(SteamAchievement.VAD_CALIBRATED)
      } catch {
        setPhase('error')
      }
    }

    setPhase('recording')
    rec.start(250)
    stopTimerRef.current = setTimeout(() => {
      stopTimerRef.current = null
      if (rec.state === 'recording') rec.stop()
    }, CALIBRATION_SECONDS * 1000)
  }, [stream, vad])

  // Always-current ref so startCalibration doesn't need beginRecording as a dep.
  const beginRecordingRef = useRef(beginRecording)
  beginRecordingRef.current = beginRecording

  const startCalibration = useCallback(() => {
    if (!stream) return
    setPhase('countdown')
    setCountdown(CALIBRATION_SECONDS)

    let remaining = CALIBRATION_SECONDS
    const tick = setInterval(() => {
      remaining -= 1
      setCountdown(remaining)
      if (remaining <= 0) {
        clearInterval(tick)
        countdownTimerRef.current = null
        beginRecordingRef.current()
      }
    }, 1000)
    countdownTimerRef.current = tick
  }, [stream])

  const handleThresholdChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const threshold = Number(e.target.value)
    setLocalSettings((s) => ({ ...s, threshold }))
    vad.setThreshold(threshold)
  }

  return (
    <div style={panelStyle}>
      {waitMs !== undefined && onWaitMsChange && (
        <>
          <label style={labelStyle}>
            {t('settings.talking.waitLabel')}
            <select
              value={waitMs}
              onChange={(e) => onWaitMsChange(Number(e.target.value))}
              style={selectStyle}
              data-testid="hands-free-wait-inline"
            >
              {HANDS_FREE_WAIT_CHOICES_MS.map((ms) => (
                <option key={ms} value={ms}>
                  {t('settings.talking.waitOption', { seconds: ms / 1000 })}
                </option>
              ))}
            </select>
            <span style={sliderHintStyle}>{t('handsFree.controls.waitHint')}</span>
          </label>
          <hr style={dividerStyle} />
        </>
      )}

      <p style={titleStyle}>Noise calibration</p>

      {phase === 'ready' && (
        <>
          <p style={descStyle}>
            Stay quiet for {CALIBRATION_SECONDS} seconds so the app can measure your ambient noise
            level. No audio is saved.
          </p>
          {!stream && (
            <p style={warnStyle}>Microphone not yet enabled — enable it first.</p>
          )}
          <button
            onClick={startCalibration}
            disabled={!stream}
            style={primaryBtnStyle}
          >
            Start {CALIBRATION_SECONDS}-second calibration
          </button>
        </>
      )}

      {phase === 'countdown' && (
        <p style={bigCountdownStyle} aria-live="assertive">
          Recording in {countdown}…
        </p>
      )}

      {phase === 'recording' && (
        <p style={descStyle} aria-live="polite">
          {vad.isCalibrating ? 'Analysing…' : 'Recording ambient noise…'}
        </p>
      )}

      {phase === 'done' && (
        <>
          <p style={{ ...descStyle, color: '#4ade80' }}>
            Calibration complete. Threshold set to{' '}
            <strong>{settings.threshold.toFixed(3)}</strong>.
          </p>
          <button onClick={startCalibration} style={secondaryBtnStyle}>
            Re-calibrate
          </button>
        </>
      )}

      {phase === 'error' && (
        <>
          <p style={{ ...descStyle, color: '#f87171' }}>
            Calibration failed. A default threshold is still in use.
          </p>
          <button onClick={startCalibration} style={secondaryBtnStyle}>
            Try again
          </button>
        </>
      )}

      <hr style={dividerStyle} />

      <label style={labelStyle}>
        Silence threshold:{' '}
        <strong>{settings.threshold.toFixed(3)}</strong>
        <input
          type="range"
          min={0.005}
          max={0.3}
          step={0.005}
          value={settings.threshold}
          onChange={handleThresholdChange}
          style={sliderStyle}
          aria-label="Silence threshold"
        />
        <span style={sliderHintStyle}>← quieter / louder →</span>
      </label>

      <button onClick={onDone} style={doneBtnStyle}>
        Done
      </button>
    </div>
  )
}

const panelStyle: React.CSSProperties = {
  display: 'flex',
  flexDirection: 'column',
  gap: '0.6rem',
  padding: '0.75rem',
  borderRadius: '8px',
  background: '#18181b',
  border: '1px solid #3f3f46',
}

const titleStyle: React.CSSProperties = {
  margin: 0,
  fontWeight: 600,
  color: '#e4e4e7',
  fontSize: '0.9rem',
}

const descStyle: React.CSSProperties = {
  margin: 0,
  color: '#a1a1aa',
  fontSize: '0.85rem',
}

const warnStyle: React.CSSProperties = {
  ...descStyle,
  color: '#fbbf24',
}

const bigCountdownStyle: React.CSSProperties = {
  margin: 0,
  fontSize: '1.5rem',
  fontWeight: 700,
  color: '#60a5fa',
  textAlign: 'center',
}

const labelStyle: React.CSSProperties = {
  display: 'flex',
  flexDirection: 'column',
  gap: '0.2rem',
  color: '#a1a1aa',
  fontSize: '0.82rem',
}

const sliderStyle: React.CSSProperties = {
  width: '100%',
  accentColor: '#2563eb',
}

const selectStyle: React.CSSProperties = {
  alignSelf: 'flex-start',
  padding: '0.3rem 0.5rem',
  borderRadius: '6px',
  border: '1px solid #3f3f46',
  background: '#09090b',
  color: '#e4e4e7',
  fontSize: '0.85rem',
}

const sliderHintStyle: React.CSSProperties = {
  fontSize: '0.75rem',
  color: '#52525b',
}

const dividerStyle: React.CSSProperties = {
  border: 'none',
  borderTop: '1px solid #3f3f46',
  margin: '0.25rem 0',
}

const base: React.CSSProperties = {
  padding: '0.4rem 0.9rem',
  borderRadius: '6px',
  border: 'none',
  cursor: 'pointer',
  fontWeight: 600,
  fontSize: '0.85rem',
  alignSelf: 'flex-start',
}

const primaryBtnStyle: React.CSSProperties = {
  ...base,
  background: '#2563eb',
  color: '#fff',
}

const secondaryBtnStyle: React.CSSProperties = {
  ...base,
  background: '#3f3f46',
  color: '#e4e4e7',
}

const doneBtnStyle: React.CSSProperties = {
  ...base,
  background: '#3f3f46',
  color: '#e4e4e7',
  alignSelf: 'flex-end',
}
