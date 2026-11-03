import { useEffect, useState } from 'react'
import api from '@/api/client'
import { Notice } from '@/components/ui'

// 한 행은 교통 또는 숙박 중 하나만 입력한다(한 행에서 합산하지 않는다).
export default function TravelInputs({ line, user, save, busy }) {
  const record = line.travel?.input ?? {}
  const [kind, setKind] = useState(record.kind ?? 'transport')
  const [method, setMethod] = useState(record.method ?? 'auto')
  const [distance, setDistance] = useState(record.distance_km ?? '')
  const [persons, setPersons] = useState(record.persons ?? 1)
  const [rf, setRf] = useState(Boolean(record.rf))
  const [nights, setNights] = useState(record.nights ?? '')
  const [rooms, setRooms] = useState(record.rooms ?? 1)
  const [factor, setFactor] = useState(record.factor_id ?? '')
  const [factors, setFactors] = useState([])
  const [error, setError] = useState('')
  const activity = method !== 'spend_based'
  useEffect(() => {
    if (!activity) return
    let active = true
    api.get('/factors/search', { params: { q: '', scope: kind === 'hotel' ? 'hotel' : 'travel' } })
      .then(r => { if (active) { setFactors(r.data); setError('') } })
      .catch(() => { if (active) setError('계수 목록을 불러오지 못했습니다') })
    return () => { active = false }
  }, [activity, kind])
  const ready = !activity || (factor && (kind === 'hotel' ? Number(nights) > 0 && Number(rooms) > 0 : Number(distance) > 0 && Number(persons) > 0))
  const body = () => ({
    kind, method: method === 'spend_based' ? 'spend_based' : method === 'auto' ? 'auto' : kind === 'hotel' ? 'average_data' : 'distance_based',
    factor_id: activity && factor ? Number(factor) : null, user: user.trim(),
    ...(kind === 'hotel'
      ? { nights: activity && nights !== '' ? Number(nights) : null, rooms: Number(rooms) || 1 }
      : { distance_km: activity && distance !== '' ? Number(distance) : null, persons: Number(persons) || 1, rf }),
  })
  return <section className="stack" style={{ gap: 8 }}>
    <h3 className="h3">출장 계산 자료</h3>
    <Notice>한 행에는 교통 또는 숙박 중 하나만 입력합니다. 입력이 없으면 지출 기반(업종 NAICS 직접 선택)으로 추정합니다. 계수는 영국 DESNZ 값이라 지리 품질이 낮게 표시됩니다.</Notice>
    <label>입력 유형<select className="input" value={kind} onChange={e => { setKind(e.target.value); setFactor(''); setFactors([]); setError('') }}>
      <option value="transport">교통 (거리 × 인원 × 계수)</option>
      <option value="hotel">숙박 (객실 × 박 × 국가 계수)</option>
    </select></label>
    <label>계산 방법<select className="input" value={method} onChange={e => setMethod(e.target.value)}>
      <option value="auto">입력이 완전하면 활동량 기반, 아니면 지출 기반</option>
      <option value="activity">활동량 기반</option>
      <option value="spend_based">지출 기반 · 구매액 추정</option>
    </select></label>
    {activity && <>
      {error && <Notice tone="warn">{error}</Notice>}
      <label>{kind === 'hotel' ? '숙박 국가 계수 (객실·박)' : '교통 계수 (인·km)'}<select className="input" value={factor} onChange={e => setFactor(e.target.value)}>
        <option value="">계수 선택</option>
        {factors.map(f => <option key={f.id} value={f.id}>{f.name} · {f.kgco2e} kgCO2e/{f.unit} · {f.source} · {f.version}</option>)}
      </select></label>
      {kind === 'hotel' ? <>
        <label>숙박 수 (박)<input className="input" type="number" min="0" value={nights} onChange={e => setNights(e.target.value)} /></label>
        <label>객실 수<input className="input" type="number" min="0" value={rooms} onChange={e => setRooms(e.target.value)} /></label>
      </> : <>
        <label>거리 (km)<input className="input" type="number" min="0" value={distance} onChange={e => setDistance(e.target.value)} /></label>
        <label>인원<input className="input" type="number" min="0" value={persons} onChange={e => setPersons(e.target.value)} /></label>
        <label><input type="checkbox" checked={rf} onChange={e => setRf(e.target.checked)} /> 항공 RF(복사강제력) 포함 계수 적용 (항공 계수에서만 적용, 그 외에는 무시)</label>
      </>}
    </>}
    {(line.calculation_errors ?? []).map((e, i) => <Notice tone="warn" key={i}>{e}</Notice>)}
    <button type="button" className="btn" disabled={busy || !user.trim() || !ready} onClick={() => save(body())}>확인 저장·재계산</button>
  </section>
}
