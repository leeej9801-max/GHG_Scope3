import { useEffect, useState } from 'react'
import api from '@/api/client'
import { Notice } from '@/components/ui'

// 한 행은 폐기물 한 종류 × 처리 방법 하나만 입력한다(섞인 행은 지출 기반).
export default function WasteInputs({ line, user, save, busy }) {
  const record = line.waste?.input ?? {}
  const [method, setMethod] = useState(record.method ?? 'auto')
  const [quantity, setQuantity] = useState(record.quantity ?? '')
  const [unit, setUnit] = useState(record.unit ?? 'kg')
  const [factor, setFactor] = useState(record.factor_id ?? '')
  const [factors, setFactors] = useState([])
  const [error, setError] = useState('')
  const activity = method !== 'spend_based'
  useEffect(() => {
    if (!activity) return
    api.get('/factors/search', { params: { q: '', scope: 'waste' } })
      .then(r => { setFactors(r.data); setError('') }).catch(() => setError('계수 목록을 불러오지 못했습니다'))
  }, [activity])
  const picked = factors.find(f => String(f.id) === String(factor))
  const mismatch = picked && (unit === 'm3') !== (picked.unit === 'm3')
  const ready = !activity || (factor && Number(quantity) > 0 && !mismatch)
  const note = picked?.treatment === '재활용' ? 'LCA 기반 계수, GHG Protocol 컷오프 기준보다 보수적일 수 있음'
    : picked?.treatment === '소각' ? '에너지 회수 여부 미구분, 연소 배출 포함(보수적)' : ''
  const body = () => ({
    method: method === 'spend_based' ? 'spend_based' : method === 'auto' ? 'auto' : 'average_data',
    factor_id: activity && factor ? Number(factor) : null, user: user.trim(),
    quantity: activity && quantity !== '' ? Number(quantity) : null, unit: activity ? unit : null,
  })
  return <section className="stack" style={{ gap: 8 }}>
    <h3 className="h3">폐기물 계산 자료</h3>
    <Notice>한 행에는 폐기물 한 종류와 처리 방법 하나만 입력합니다. 입력이 없으면 지출 기반(업종 NAICS 직접 선택)으로 추정합니다. 단위는 kg·ton·m3이고, kg과 ton만 서로 환산합니다.</Notice>
    <label>계산 방법<select className="input" value={method} onChange={e => setMethod(e.target.value)}>
      <option value="auto">입력이 완전하면 활동량 기반, 아니면 지출 기반</option>
      <option value="activity">활동량 기반</option>
      <option value="spend_based">지출 기반 · 구매액 추정</option>
    </select></label>
    {activity && <>
      {error && <Notice tone="warn">{error}</Notice>}
      <label>폐기물 종류·처리 계수<select className="input" value={factor} onChange={e => setFactor(e.target.value)}>
        <option value="">계수 선택</option>
        {factors.map(f => <option key={f.id} value={f.id}>{f.name}{f.treatment ? ` (${f.treatment})` : ''} · {f.kgco2e} kgCO2e/{f.unit} · {f.source} · {f.version}</option>)}
      </select></label>
      <label>처리량<input className="input" type="number" min="0" value={quantity} onChange={e => setQuantity(e.target.value)} /></label>
      <label>단위<select className="input" value={unit} onChange={e => setUnit(e.target.value)}>
        <option value="kg">kg</option><option value="ton">ton</option><option value="m3">m3</option>
      </select></label>
      {mismatch && <Notice tone="warn">활동량 단위와 계수 단위({picked.unit})가 맞지 않습니다. m3는 kg·ton으로 환산하지 않습니다.</Notice>}
      {note && <Notice>{note}</Notice>}
    </>}
    {(line.calculation_errors ?? []).map((e, i) => <Notice tone="warn" key={i}>{e}</Notice>)}
    <button type="button" className="btn" disabled={busy || !user.trim() || !ready} onClick={() => save(body())}>확인 저장·재계산</button>
  </section>
}
