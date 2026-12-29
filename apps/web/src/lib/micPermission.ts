// SPDX-License-Identifier: Apache-2.0

/**
 * Whether this webview has already been given leave to use the microphone, so
 * that asking for it again opens no prompt.
 *
 * Hands-free uses this to switch the microphone on without a tap when a
 * conversation opens. Where the webview cannot say (it has no Permissions API,
 * or does not know the microphone by that name), the answer is no and the
 * player is shown the "Enable mic" button instead.
 */
export async function microphoneAlreadyAllowed(): Promise<boolean> {
  try {
    const status = await navigator.permissions.query({ name: 'microphone' as PermissionName })
    return status.state === 'granted'
  } catch {
    return false
  }
}
