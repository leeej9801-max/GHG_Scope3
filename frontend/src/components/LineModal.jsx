import { useEffect, useState } from 'react'
import api from '@/api/client'
import { useProcessor } from '@/lib/processorContext'
import { ErrorLine } from '@/components/PageChrome'
import { calcOf, kg } from '@/lib/format'
import { METHODS, RULES, SEVERITY, SOURCES, term } from '@/lib/terms'

export default function LineModal({ line, batchId, close, refresh }) {
  const [options, setOptions] = useState(null)
  const [naics, setNaics] = useState([])
  const [query, setQuery] = useState('')
  const [selectedNaics, setSelectedNaics] = useState('')
  const [form, setForm] = useState('')
  const [freeText, setFreeText] = useState('')
  const [reason, setReason] = useState('')
  const [supplierKind, setSupplierKind] = useState('pcf')
  const [supplierValue, setSupplierValue] = useState('')
  // 공급사 제품 배출량은 "제품 1단위당"이라 단위는 구매 단위(kg 등)가 기본
  const [supplierUnit, setSupplierUnit] = useState(line.unit || '')
  const [hybrid, setHybrid] = useState({
    scope12_allocated_kgco2e: '',
    materials: '',
    other_upstream: '',
  })
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const { user } = useProcessor()
  const candidate = line.candidates?.[0]
  const blockedReview = ['needs_form', 'needs_naics'].includes(line.status)

  useEffect(() => {
    if (line.status !== 'needs_form') return
    api.get(`/lines/${line.id}/form-options`)
      .then((response) => setOptions(response.data))
      .catch(setError)
  }, [line.id, line.status])

  useEffect(() => {
    if (!query.trim()) return undefined
    const timer = setTimeout(() => searchNaics(query, setNaics, setError), 300)
    return () => clearTimeout(timer)
  }, [query])

  async function act(action) {
    setBusy(true)
    setError(null)
    try {
      await action()
      await refresh()
      close()
    } catch (requestError) {
      setError(requestError)
    } finally {
      setBusy(false)
    }
  }

  async function recalculate() {
    await api.post(`/batches/${batchId}/run`)
    await refresh()
  }

  function chooseForm() {
    const body = form === 'other'
      ? { free_text: freeText }
      : { factor_id: Number(form) }
    return act(async () => {
      await api.post(`/lines/${line.id}/form`, body)
      await recalculate()
    })
  }

  function chooseNaics() {
    return act(async () => {
      await api.post(`/lines/${line.id}/naics`, { naics_code: selectedNaics })
      await recalculate()
    })
  }

  function saveSupplier() {
    return act(async () => {
      const payload = supplierPayload(supplierKind, supplierValue, supplierUnit, hybrid)
      await api.post(`/lines/${line.id}/supplier-input`, { kind: supplierKind, payload })
      await recalculate()
    })
  }

  return (
    <div
      className="modal-backdrop"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) close()
      }}
      onKeyDown={(event) => {
        if (event.key === 'Escape') close()
      }}
    >
      <section
        className="review-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="modal-title"
      >
        <ModalHeader line={line} close={close} />
        <div className="modal-body">
          <MatchSection
            candidate={candidate}
            line={line}
            options={options}
            form={form}
            setForm={setForm}
            freeText={freeText}
            setFreeText={setFreeText}
            query={query}
            setQuery={setQuery}
            naics={naics}
            selectedNaics={selectedNaics}
            setSelectedNaics={setSelectedNaics}
          />
          <FindingsSection
            line={line}
            reason={reason}
            setReason={setReason}
            busy={busy}
            user={user}
            act={act}
          />
          <CalculationAndSupplier
            line={line}
            supplierKind={supplierKind}
            setSupplierKind={setSupplierKind}
            supplierValue={supplierValue}
            setSupplierValue={setSupplierValue}
            supplierUnit={supplierUnit}
            setSupplierUnit={setSupplierUnit}
            hybrid={hybrid}
            setHybrid={setHybrid}
            busy={busy}
            saveSupplier={saveSupplier}
          />
        </div>
        <ModalFooter
          line={line}
          user={user}
          blockedReview={blockedReview}
          form={form}
          freeText={freeText}
          selectedNaics={selectedNaics}
          busy={busy}
          close={close}
          chooseForm={chooseForm}
          chooseNaics={chooseNaics}
          act={act}
        />
        <ErrorLine error={error} />
      </section>
    </div>
  )
}

function searchNaics(query, setNaics, setError) {
  api.get('/naics/search', { params: { q: query } })
    .then((response) => setNaics(response.data))
    .catch(setError)
}

function supplierPayload(kind, value, unit, hybrid) {
  if (kind === 'pcf') return { kgco2e: Number(value), unit }
  return {
    scope12_allocated_kgco2e: Number(hybrid.scope12_allocated_kgco2e),
    materials: JSON.parse(hybrid.materials),
    other_upstream: Number(hybrid.other_upstream),
  }
}

function ModalHeader({ line, close }) {
  return (
    <header className="modal-head">
      <div>
        <h2 id="modal-title">{line.item_name}</h2>
        <p>
          행 {line.line_ref} · 공급사 {line.supplier || '—'} · {line.quantity} {line.unit}
        </p>
      </div>
      <button className="sq" onClick={close} aria-label="닫기">×</button>
    </header>
  )
}

function MatchSection(props) {
  const { candidate, line, options, form, setForm, freeText, setFreeText } = props
  return (
    <section className="modal-section">
      <h3>매칭 · 형태 · 업종</h3>
      {candidate ? <Candidate candidate={candidate} /> : <p>국내 계수 없음</p>}
      {line.status === 'needs_form' && (
        <FormSelector
          options={options}
          candidate={candidate}
          form={form}
          setForm={setForm}
          freeText={freeText}
          setFreeText={setFreeText}
        />
      )}
      {line.status === 'needs_naics' && <NaicsSelector {...props} />}
    </section>
  )
}

function Candidate({ candidate }) {
  return (
    <>
      <p>
        {candidate.name}
        {candidate.price_range && (
          <span className="range">
            {candidate.price_range.min} ~ {candidate.price_range.max} kgCO2e/kg
          </span>
        )}
      </p>
      <p className="hint">
        {term(SOURCES, candidate.source)} · {candidate.kgco2e} kgCO2e/{candidate.unit}
      </p>
    </>
  )
}

function FormSelector({ options, candidate, form, setForm, freeText, setFreeText }) {
  const variants = options?.options || candidate?.variants || []
  return (
    <>
      <label className="lb">
        형태 선택
        <select className="inp" value={form} onChange={(event) => setForm(event.target.value)}>
          <option value="">선택하세요</option>
          {variants.map((variant) => (
            <option
              key={variant.factor_id ?? variant.factor_name}
              value={variant.factor_id ?? ''}
            >
              {variant.factor_name || variant.name}
            </option>
          ))}
          <option value="other">기타 (직접 입력)</option>
        </select>
      </label>
      {form === 'other' && (
        <input
          className="inp"
          placeholder="기타 형태 입력"
          value={freeText}
          onChange={(event) => setFreeText(event.target.value)}
        />
      )}
    </>
  )
}

function NaicsSelector({ query, setQuery, naics, selectedNaics, setSelectedNaics }) {
  return (
    <>
      <label className="lb">
        업종 검색
        <input
          className="inp"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="업종명 또는 NAICS 코드"
        />
      </label>
      <select
        className="inp"
        value={selectedNaics}
        onChange={(event) => setSelectedNaics(event.target.value)}
      >
        <option value="">업종을 선택하세요</option>
        {naics.map((item) => (
          <option key={item.naics_code} value={item.naics_code}>
            {item.naics_code} · {item.title}
          </option>
        ))}
      </select>
    </>
  )
}

function FindingsSection({ line, reason, setReason, busy, user, act }) {
  const findings = line.findings || []
  return (
    <section className="modal-section">
      <h3>점검 발견</h3>
      {findings.length ? (
        findings.map((finding, index) => (
          <Finding
            key={`${finding.rule_id}-${index}`}
            lineId={line.id}
            finding={finding}
            reason={reason}
            setReason={setReason}
            busy={busy}
            user={user}
            act={act}
          />
        ))
      ) : (
        <p className="hint">발견 없음</p>
      )}
    </section>
  )
}

function Finding({ lineId, finding, reason, setReason, busy, user, act }) {
  return (
    <div className="finding">
      <span className={`chip ${finding.severity === 'error' ? 'bad' : 'wait'}`}>
        {term(SEVERITY, finding.severity)}
      </span>{' '}
      <b>{term(RULES, finding.rule_id)}</b> · {finding.message}
      {finding.severity === 'error' && (
        <div className="inline-form">
          <input
            className="inp"
            placeholder="예외 승인 사유 (필수)"
            value={reason}
            onChange={(event) => setReason(event.target.value)}
          />
          <button
            className="btn"
            disabled={!reason.trim() || !user.trim() || busy}
            onClick={() => acknowledge(lineId, finding, reason, user, act)}
          >
            예외 승인
          </button>
        </div>
      )}
    </div>
  )
}

function acknowledge(lineId, finding, reason, user, act) {
  return act(() => api.post(`/lines/${lineId}/ack`, {
    rule_id: finding.rule_id,
    reason,
    user,
  }))
}

function CalculationAndSupplier(props) {
  return (
    <div className="modal-pair">
      <CalculationSection line={props.line} />
      <SupplierSection {...props} />
    </div>
  )
}

function CalculationSection({ line }) {
  const calculation = calcOf(line)
  return (
    <section className="modal-section">
      <h3>계산 · 증빙</h3>
      {calculation ? (
        <>
          <p><b>{kg(calculation.kgco2e)} kgCO2e</b> · {term(METHODS, calculation.method)}</p>
          <p className="hint">{calculation.assumptions?.formula || '계산식 정보 없음'}</p>
          {(calculation.assumptions?.assumptions || []).map((text) => (
            <p key={text} className="hint">가정: {text}</p>
          ))}
        </>
      ) : (
        <p className="hint">형태·업종을 정하면 계산됩니다.</p>
      )}
    </section>
  )
}

function SupplierSection(props) {
  const { supplierKind, setSupplierKind, busy, saveSupplier } = props
  const disabled = busy || !supplierReady(props)
  return (
    <section className="modal-section">
      <h3>공급사 입력</h3>
      <select
        className="inp"
        value={supplierKind}
        onChange={(event) => setSupplierKind(event.target.value)}
      >
        <option value="pcf">공급사가 준 제품 배출량</option>
        <option value="hybrid">공급사가 준 공정 데이터</option>
      </select>
      {supplierKind === 'pcf' ? <PcfFields {...props} /> : <HybridFields {...props} />}
      <button className="btn sm" disabled={disabled} onClick={saveSupplier}>
        입력하고 다시 계산
      </button>
    </section>
  )
}

function supplierReady({ supplierKind, supplierValue, supplierUnit, hybrid }) {
  if (supplierKind === 'pcf') return Boolean(supplierValue && supplierUnit)
  return Object.values(hybrid).every((value) => value.trim())
}

function PcfFields({ supplierValue, setSupplierValue, supplierUnit, setSupplierUnit }) {
  return (
    <>
      <input
        className="inp"
        type="number"
        value={supplierValue}
        onChange={(event) => setSupplierValue(event.target.value)}
        placeholder="제품 1단위당 배출량 (kgCO2e)"
        aria-label="제품 1단위당 배출량"
      />
      <input
        className="inp"
        value={supplierUnit}
        onChange={(event) => setSupplierUnit(event.target.value)}
        aria-label="제품 단위"
        placeholder="제품 단위 (예: kg)"
      />
    </>
  )
}

const HYBRID_LABELS = {
  scope12_allocated_kgco2e: '공급사 직접·전력 배출 중 이 품목 몫 (kgCO2e)',
  materials: '투입 소재 목록',
  other_upstream: '그 밖의 상류 배출 (kgCO2e)',
}

function HybridFields({ hybrid, setHybrid }) {
  return Object.keys(hybrid).map((key) => (
    <label className="lb" key={key}>
      {HYBRID_LABELS[key]}
      <input
        className="inp"
        value={hybrid[key]}
        onChange={(event) => setHybrid({ ...hybrid, [key]: event.target.value })}
        placeholder={key === 'materials' ? '소재별 입력 (JSON)' : 'kgCO2e'}
      />
    </label>
  ))
}

function ModalFooter(props) {
  const { line, user, blockedReview, busy, chooseForm, chooseNaics, act } = props
  const hint = blockedReview
    ? '형태·업종을 정해야 검토 완료로 갈 수 있습니다.'
    : !user.trim() ? '처리자 이름을 입력하세요.' : ''
  return (
    <footer className="modal-foot">
      <span className="hint">{hint}</span>
      <div className="inline-form">
        {line.status === 'needs_form' && <ChooseFormButton {...props} onClick={chooseForm} />}
        {line.status === 'needs_naics' && (
          <button
            className="btn"
            disabled={!props.selectedNaics || busy}
            onClick={chooseNaics}
          >
            업종 선택
          </button>
        )}
        <button
          className="btn pri"
          disabled={blockedReview || !user.trim() || busy}
          onClick={() => act(() => api.post(`/lines/${line.id}/review`, { user }))}
        >
          {line.status === 'reviewed' ? '검토 완료됨' : '검토 완료'}
        </button>
      </div>
    </footer>
  )
}

function ChooseFormButton({ form, freeText, busy, onClick }) {
  const disabled = !form || (form === 'other' && !freeText.trim()) || busy
  return <button className="btn" disabled={disabled} onClick={onClick}>형태 선택</button>
}
