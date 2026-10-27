import { useCallback, useEffect, useState } from 'react'
import api from '@/api/client'

export default function useBatchData(id, mode) {
  const [data, setData] = useState(null)
  const [batch, setBatch] = useState(null)
  const [blockers, setBlockers] = useState(null)
  const [confirmation, setConfirmation] = useState(null)
  const [error, setError] = useState(null)

  const refresh = useCallback(async () => {
    try {
      const [lineResponse, batchResponse] = await Promise.all([
        api.get(`/batches/${id}/lines`),
        api.get('/batches'),
      ])
      setData(lineResponse.data)
      setBatch(findBatch(batchResponse.data, id))
      if (mode === 'confirm') await refreshConfirmation(id, setBlockers, setConfirmation)
    } catch (requestError) {
      setError(requestError)
    }
  }, [id, mode])

  useEffect(() => {
    Promise.resolve().then(refresh)
  }, [refresh])

  return { data, batch, blockers, confirmation, error, setError, refresh }
}

function findBatch(batches, id) {
  return batches.find((batch) => String(batch.id) === String(id)) || { id, category: 'cat1' }
}

async function refreshConfirmation(id, setBlockers, setConfirmation) {
  const blockerResponse = await api.get(`/batches/${id}/blockers`)
  const confirmationResponse = await api.get(`/batches/${id}/confirmation`)
  setBlockers(blockerResponse.data)
  setConfirmation(confirmationResponse.data)
}
