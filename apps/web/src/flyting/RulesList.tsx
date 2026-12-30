// SPDX-License-Identifier: Apache-2.0
//
// What decides a flyting run, as the engine says it. Every sentence arrives
// written from the values the run is played by, so nothing here can promise a
// rule that is not enforced. Shown on the brief and again on the debrief.
import type { FlytingRules, PlayFormat } from '@convsim/shared'

export default function RulesList({ rules, format }: { rules: FlytingRules; format: PlayFormat }) {
  const text = { fontSize: '0.82rem', color: '#d4d4d8', lineHeight: 1.55 } as const
  return (
    <div data-testid="flyting-rules" style={{ display: 'grid', gap: '0.5rem' }}>
      <p style={{ ...text, margin: 0, color: '#f4f4f5' }}>{rules.summary}</p>
      <ul style={{ ...text, margin: 0, paddingLeft: '1.1rem', display: 'grid', gap: '0.25rem' }}>
        {[...(rules.formats[format] ?? []), ...rules.always].map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ul>
      <p style={{ ...text, margin: 0, color: '#a1a1aa' }}>{rules.model}</p>
    </div>
  )
}
