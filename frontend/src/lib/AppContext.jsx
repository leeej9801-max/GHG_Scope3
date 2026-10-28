import { useCallback, useEffect, useMemo, useState } from 'react'
import api from '@/api/client'
import { Ctx } from '@/lib/useApp'

const read = (key, fallback) => {
  try { return localStorage.getItem(key) ?? fallback } catch { return fallback }
}
const write = (key, value) => {
  try { localStorage.setItem(key, value) } catch { /* 저장소를 못 쓰는 환경 */ }
}

export function AppProvider({ children }) {
  const [batches, setBatches] = useState([])
  const [loaded, setLoaded] = useState(false)
  const [batchId, setBatchIdState] = useState(() => Number(read('batchId', '')) || null)
  const [user, setUserState] = useState(() => read('user', ''))
  const [toast, setToast] = useState(null)

  const reload = useCallback(() => api.get('/batches')
    .then((r) => setBatches(r.data))
    .catch(() => setBatches([]))
    .finally(() => setLoaded(true)), [])
  useEffect(() => { reload() }, [reload])

  const setBatchId = (id) => { setBatchIdState(id); write('batchId', String(id ?? '')) }
  const setUser = (name) => { setUserState(name); write('user', name) }
  const notify = useCallback((message) => {
    setToast(message)
    setTimeout(() => setToast((t) => (t === message ? null : t)), 2600)
  }, [])

  const batch = useMemo(
    () => batches.find((b) => b.id === batchId) ?? (loaded ? batches[0] ?? null : null),
    [batches, batchId, loaded],
  )
  const value = { batches, batch, loaded, reload, setBatchId, user, setUser, notify, toast }
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}
