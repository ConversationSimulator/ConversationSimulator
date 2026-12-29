// SPDX-License-Identifier: Apache-2.0
import { useEffect, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { useBundledModelId } from '../edition'
import { GET_INCLUDED_MODEL_READY, useSetupFlow, SetupFlowView } from '../setup'

export default function ModelManager() {
  const { state } = useLocation()
  const navigate = useNavigate()
  const pressed = (state as Partial<typeof GET_INCLUDED_MODEL_READY> | null)?.getIncludedModelReady === true
  const bundledModelId = useBundledModelId()
  // Only for a model that is already on the computer. A download always waits
  // for the player to have seen its size and pressed Confirm.
  const [straightOn] = useState(() => pressed && bundledModelId != null)

  // The press is used up now. Left in the history entry, it would run the
  // setup again whenever Back came through here, even one just cancelled.
  useEffect(() => {
    if (pressed) navigate('.', { replace: true, state: null })
  }, [pressed, navigate])

  const flow = useSetupFlow('loading', undefined, straightOn ? 'set-me-up' : null)
  return <SetupFlowView flow={flow} mode="manager" />
}
