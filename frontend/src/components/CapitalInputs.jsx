import { useEffect, useState } from 'react'
import api from '@/api/client'
import { Notice } from '@/components/ui'

export default function CapitalInputs({ line, year, user, save, busy }) {
  const record = line.capital?.input ?? {}
  const [method, setMethod] = useState(record.method ?? 'auto')
  const [acquired, setAcquired] = useState(record.acquisition_year ?? '')
  const [reason, setReason] = useState(record.period_reason ?? '')
  const [source, setSource] = useState(record.source ?? line.capital?.shared?.source ?? '')
  const [boundary, setBoundary] = useState(record.boundary ?? '')
  const [query, setQuery] = useState('')
  const [factors, setFactors] = useState([])
  const [factor, setFactor] = useState(record.factor_id ?? '')
  const [error, setError] = useState('')
  useEffect(() => {
    if (method !== 'average_data' || !query.trim()) return
    const timer = setTimeout(() => api.get('/factors/search', { params: { q: query } })
      .then(r => { setFactors(r.data); setError('') }).catch(() => setError('계수 목록을 불러오지 못했습니다')), 300)
    return () => clearTimeout(timer)
  }, [method, query])
  useEffect(() => {
    if (method !== 'average_data' || !factor) return
    let off = false
    api.get(`/lines/${line.id}/capital-factor-confirmation`, { params: { factor_id: Number(factor) } })
      .then(r => { if (!off && r.data) { setSource(r.data.source); setBoundary(r.data.boundary) } }).catch(() => {})
    return () => { off = true }
  }, [method, factor, line.id])
  return <section className="stack" style={{ gap: 8 }}>
    <h3 className="h3">자본재 계산 자료 확인</h3>
    <Notice>취득연도 생산 배출 전액을 반영하며 감가상각하지 않습니다. Hybrid는 이번 지원범위 밖입니다. 제품 PCF가 미확인이면 평균 제품·지출 기반 대안을 사용할 수 있습니다.</Notice>
    <div className="sm">원장 기간: {line.period || '정보 필요'} · 보고연도: {year} · 구매 단위: {line.unit || '정보 필요'}</div>
    <label>취득연도<input className="input" type="number" value={acquired} onChange={e => setAcquired(e.target.value)} /></label>
    <label>기간 불일치·확인불가 사유<input className="input" value={reason} onChange={e => setReason(e.target.value)} /></label>
    <label>계산 자료<select className="input" value={method} onChange={e => setMethod(e.target.value)}>
      <option value="auto">확인된 제품 PCF 우선, 없으면 지출 기반</option>
      <option value="supplier_specific">공급사 특정 · 연결된 제품 PCF 확인</option>
      <option value="average_data">평균 데이터 · 제품 평균 2차 자료 선택</option>
      <option value="spend_based">지출 기반 · 구매액 추정</option>
    </select></label>
    {method === 'supplier_specific' && <Notice>연결된 PCF: {line.capital?.pcf ? `${line.capital.pcf.kgco2e} kgCO2e/${line.capital.pcf.unit}` : '없음 — 협력사 자료 화면에서 제품 자료를 올리고 연결하세요'}{line.capital?.shared && ' · 동일 제품·자료 버전의 확인 기록 재사용 가능'}</Notice>}
    {method === 'average_data' && <>
      <label>평균 제품 계수 검색<input className="input" value={query} onChange={e => setQuery(e.target.value)} placeholder="제품명" /></label>
      {error && <Notice tone="warn">{error}</Notice>}
      <label>제품 계수<select className="input" value={factor} onChange={e => setFactor(e.target.value)}>
        <option value="">계수 선택</option>
        {record.factor_id && !factors.some(f => f.id === record.factor_id) && <option value={record.factor_id}>{record.material?.name} · 저장된 선택</option>}
        {factors.map(f => <option key={f.id} value={f.id}>{f.name} · {f.kgco2e} kgCO2e/{f.unit} · {f.source} · {f.version}</option>)}
      </select></label>
    </>}
    {['supplier_specific', 'average_data'].includes(method) && <>
      <label>적용 경계<select className="input" value={boundary} onChange={e => setBoundary(e.target.value)}>
        <option value="">경계 확인 필요</option><option value="cradle_to_gate">해당 제품 생산단계 cradle-to-gate 확인</option>
        <option value="full_lifecycle">전체 생애 (적용 불가)</option><option value="unknown">경계 미상 (적용 불가)</option>
      </select></label>
      <label>확인한 문서 출처·제품/모델·버전<input className="input" value={source} onChange={e => setSource(e.target.value)} /></label>
      <Notice>선택한 자료가 위 구매 제품과 단위에 적합한지 문서로 확인하세요. 다른 제품·변경 버전에는 확인을 전파하지 않습니다.</Notice>
    </>}
    {(line.calculation_errors ?? []).map((e, i) => <Notice tone="warn" key={i}>{e}</Notice>)}
    <button type="button" className="btn" disabled={busy || !user.trim() || !acquired}
      onClick={() => save({ method, acquisition_year: Number(acquired), period_reason: reason, source, boundary, factor_id: factor ? Number(factor) : null, user: user.trim() })}>확인 저장·재계산</button>
  </section>
}
