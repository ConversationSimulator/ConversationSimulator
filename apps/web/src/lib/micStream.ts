// SPDX-License-Identifier: Apache-2.0

/**
 * Whether the microphone behind `stream` has gone: unplugged, or taken back by
 * the system. A stream whose sound was only switched off has not.
 */
export function microphoneEnded(stream: MediaStream | null | undefined): boolean {
  try {
    const tracks = typeof stream?.getAudioTracks === 'function' ? stream.getAudioTracks() : []
    return tracks.length > 0 && tracks.every((track) => track.readyState === 'ended')
  } catch {
    return false
  }
}
