import { useEffect, useState } from 'react'
import api from '@/api/client'
import { Notice } from '@/components/ui'

export default function TransportInputs({ line, user, save, busy }) {
  const record = line.transport?.input ?? {}
  const storage = Boolean(line.transport?.storage)
  const [method, setMethod] = useState(record.method ?? 'auto')
  const [mass, setMass] = useState(record.mass_t ?? '')
  const [distance, setDistance] = useState(record.distance_km ?? '')
  const [factor, setFactor] = useState(record.factor_id ?? '')
  const [factors, setFactors] = useState([])
  const [error, setError] = useState('')
  const distanceMode = !storage && method !== 'spend_based'
  useEffect(() => {
    if (!distanceMode) return
    api.get('/factors/search', { params: { q: '', scope: 'transport' } })
      .then(r => { setFactors(r.data); setError('') }).catch(() => setError('운송수단 계수 목록을 불러오지 못했습니다'))
  }, [distanceMode])
  const ready = !distanceMode || (Number(mass) > 0 && Number(distance) > 0 && factor)
  return <section className="stack" style={{ gap: 8 }}>
    <h3 className="h3">상류 운송·보관 계산 자료</h3>
    <Notice>거리 기반(질량 t × 거리 km × 운송수단 계수)과 지출 기반만 지원합니다. 연료 기반·하이브리드·공급사 특정은 미지원이며, 지출 기반은 업종(NAICS)을 직접 선택해야 하고 정확도가 낮은 추정입니다.{storage && ' 보관 행은 지출 기반만 사용합니다.'}</Notice>
    <label>계산 방법<select className="input" value={storage ? 'spend_based' : method} disabled={storage} onChange={e => setMethod(e.target.value)}>
      <option value="auto">거리 입력이 완전하면 거리 기반, 아니면 지출 기반</option>
      <option value="distance_based">거리 기반 · 질량·거리·운송수단 계수</option>
      <option value="spend_based">지출 기반 · 구매액 추정</option>
    </select></label>
    {distanceMode && <>
      <label>화물 질량 (t)<input className="input" type="number" min="0" value={mass} onChange={e => setMass(e.target.value)} /></label>
      <label>운송 거리 (km)<input className="input" type="number" min="0" value={distance} onChange={e => setDistance(e.target.value)} /></label>
      {error && <Notice tone="warn">{error}</Notice>}
      <label>운송수단 계수 (t·km)<select className="input" value={factor} onChange={e => setFactor(e.target.value)}>
        <option value="">계수 선택</option>
        {factors.map(f => <option key={f.id} value={f.id}>{f.name} · {f.kgco2e} kgCO2e/{f.unit} · {f.source} · {f.version}</option>)}
      </select></label>
    </>}
    {(line.calculation_errors ?? []).map((e, i) => <Notice tone="warn" key={i}>{e}</Notice>)}
    <button type="button" className="btn" disabled={busy || !user.trim() || !ready}
      onClick={() => save({ method: storage ? 'spend_based' : method, mass_t: distanceMode && mass !== '' ? Number(mass) : null, distance_km: distanceMode && distance !== '' ? Number(distance) : null, factor_id: distanceMode && factor ? Number(factor) : null, user: user.trim() })}>확인 저장·재계산</button>
  </section>
}
