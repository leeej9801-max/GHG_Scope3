import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router'
import api from '@/api/client'
import CapitalInputs from '@/components/CapitalInputs'
import TransportInputs from '@/components/TransportInputs'
import TravelInputs from '@/components/TravelInputs'
import WasteInputs from '@/components/WasteInputs'
import { ErrorNotice, Icon, Modal, Notice, Tag } from '@/components/ui'
import { calcOf, num, tonnes } from '@/lib/format'
import { BASIS, CATEGORIES, METHODS, RULES, SOURCES, STATUS, term } from '@/lib/terms'

// 방법을 고른 과정. 정확한 자료부터 찾아 내려가며, 처음 찾은 방법을 쓴다 (서버 판정과 같은 순서)
function reasonSteps(line, method) {
  const link = line.supplier_link
  const blocked = link?.hybrid_blocked?.join(', ')
  const steps = [
    { id: 'supplier_specific', title: '협력사 제품 자료',
      no: link?.kind === 'company' ? '제품 단위 자료는 없고 회사 자료만 연결됨' : '연결된 제품 자료 없음',
      yes: '연결된 제품 자료로 계산' },
    { id: 'hybrid', title: '협력사 회사 자료',
      no: line.classification?.category === 'cat2' ? 'Cat.2 hybrid 미지원' : link?.kind === 'company' ? `연결됨 · ${blocked ?? '계산에 필요한 항목이 부족'}해서 쓰지 못함` : '연결된 회사 자료 없음',
      yes: '회사 자료와 투입 소재로 계산' },
    ...(line.classification?.category === 'cat4' || line.classification?.category === 'cat6' ? [{ id: 'distance_based', title: '거리 기반', no: '거리 기반 입력이 완전하지 않음', yes: '입력 활동량과 거리 기반 계수로 계산' }] : []),
    { id: 'average_data', title: line.travel?.input?.kind === 'hotel' ? '숙박 평균 계수' : '품목 평균 계수', no: '맞는 평균 계수를 정하지 못함', yes: '평균 계수로 계산' },
    { id: 'spend_based', title: '구매액 추정', no: '업종을 정하지 못함', yes: '구매액과 업종 계수로 계산' },
  ]
  const at = steps.findIndex((s) => s.id === method)
  return steps.slice(0, at < 0 ? steps.length : at + 1).map((s, i) => ({ ...s, ok: i === at }))
}

export default function RowModal(props) {
  return <RowBody key={props.lines[props.index].id} {...props} />
}

function RowBody({ lines, index, setIndex, batchId, reportYear, user, refresh, notify, close }) {
  const nav = useNavigate()
  const line = lines[index]
  const calc = calcOf(line)
  const method = calc?.method
  const cand = line.candidates?.[0]
  const link = line.supplier_link

  const [options, setOptions] = useState(null)
  const [formSel, setFormSel] = useState('')
  const [freeText, setFreeText] = useState('')
  const [query, setQuery] = useState('')
  const [naics, setNaics] = useState([])
  const [naicsSel, setNaicsSel] = useState('')
  const [reason, setReason] = useState('')
  const [category, setCategory] = useState(line.classification?.category ?? 'undecided')
  const [classificationReason, setClassificationReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)

  useEffect(() => {
    if (line.status !== 'needs_form') return
    api.get(`/lines/${line.id}/form-options`).then((r) => setOptions(r.data)).catch(setError)
  }, [line.id, line.status])

  useEffect(() => {
    if (line.status !== 'needs_naics' || !query.trim()) return undefined
    const t = setTimeout(() => api.get('/naics/search', { params: { q: query } }).then((r) => setNaics(r.data)).catch(setError), 300)
    return () => clearTimeout(t)
  }, [query, line.status])

  const act = async (fn, message) => {
    setBusy(true); setError(null)
    try { await fn(); await refresh(); notify(message) } catch (e) { setError(e) } finally { setBusy(false) }
  }
  const recalc = () => api.post(`/batches/${batchId}/run`)
  const needUser = () => { if (!user.trim()) { setError({ detail: '왼쪽 아래에 담당자 이름을 입력하세요.' }); return true } return false }

  const saveClassification = () => {
    if (needUser()) return
    act(async () => {
      await api.post(`/lines/${line.id}/classification`, { category, reason: classificationReason, user: user.trim() })
      await recalc()
    }, '분류 수정을 저장하고 다시 계산했습니다')
  }

  const saveForm = () => act(async () => {
    await api.post(`/lines/${line.id}/form`, formSel === 'other' ? { free_text: freeText } : { factor_id: Number(formSel) })
    await recalc()
  }, '저장했습니다. 다시 계산했습니다')
  const saveNaics = () => act(async () => { await api.post(`/lines/${line.id}/naics`, { naics_code: naicsSel }); await recalc() }, '저장했습니다. 다시 계산했습니다')
  const review = () => { if (!needUser()) act(() => api.post(`/lines/${line.id}/review`, { user: user.trim() }), '검토 완료로 표시했습니다') }
  const ack = (ruleId) => { if (!needUser()) act(() => api.post(`/lines/${line.id}/ack`, { rule_id: ruleId, reason, user: user.trim() }), '예외로 승인했습니다') }

  const errorFindings = (line.findings ?? []).filter((f) => f.severity === 'error')
  const variants = options?.options ?? []
  // 서버는 {min, max}, 예시 데이터는 [min, max]
  const pr = options?.price_range
  const range = Array.isArray(pr) ? pr : pr?.min != null ? [pr.min, pr.max] : null
  const needsForm = line.status === 'needs_form'
  const needsNaics = line.status === 'needs_naics'
  const canSave = needsForm ? (formSel === 'other' ? freeText.trim() : formSel) : needsNaics ? naicsSel : true
  const st = STATUS[line.status]

  const head = (
    <>
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <span className="sm muted">{index + 1}번 행{line.supplier ? ` · ${line.supplier}` : ''}</span>
        <span className="row">
          <button type="button" className="btn sm" disabled={index === 0} onClick={() => setIndex(index - 1)} aria-label="이전 행"><Icon name="chevL" size={14} /></button>
          <button type="button" className="btn sm" disabled={index >= lines.length - 1} onClick={() => setIndex(index + 1)} aria-label="다음 행"><Icon name="chevR" size={14} /></button>
          <button type="button" className="btn ghost sm" onClick={close} aria-label="닫기"><Icon name="x" /></button>
        </span>
      </div>
      <h2 className="h3" style={{ fontSize: 18, marginTop: 4, whiteSpace: 'normal' }}>{line.item_name}</h2>
    </>
  )

  return (
    <Modal head={head} compact onClose={close} width={640}
      footer={<>
        <button type="button" className="btn ghost" onClick={close}>취소</button>
        {needsForm || needsNaics
          ? <button type="button" className={`btn ${canSave ? 'pri' : 'off'}`} disabled={!canSave || busy} onClick={needsForm ? saveForm : saveNaics}>{busy ? '저장하는 중…' : '선택 저장'}</button>
          : <button type="button" className={`btn ${line.status === 'needs_review' ? 'pri' : 'off'}`} disabled={line.status !== 'needs_review' || busy} onClick={review}>{line.status === 'reviewed' ? '검토 완료됨' : '검토 완료'}</button>}
      </>}>
      <div className="mb gap24" style={{ padding: 0 }}>
        <ErrorNotice error={error} />
        {line.classification?.category === 'cat4' && <TransportInputs line={line} user={user} busy={busy}
          save={payload => act(async () => { await api.post(`/lines/${line.id}/transport-input`, payload); await recalc() }, '운송·보관 입력을 저장하고 다시 계산했습니다')} />}
        {line.classification?.category === 'cat5' && <WasteInputs line={line} user={user} busy={busy}
          save={payload => act(async () => { await api.post(`/lines/${line.id}/waste-input`, payload); await recalc() }, '폐기물 입력을 저장하고 다시 계산했습니다')} />}
        {line.classification?.category === 'cat6' && <TravelInputs line={line} user={user} busy={busy}
          save={payload => act(async () => { await api.post(`/lines/${line.id}/travel-input`, payload); await recalc() }, '출장 입력을 저장하고 다시 계산했습니다')} />}
        {line.classification?.category === 'cat2' && <CapitalInputs line={line} year={reportYear} user={user} busy={busy}
          save={payload => act(async () => { await api.post(`/lines/${line.id}/capital-input`, payload); await recalc() }, '자본재 확인을 저장하고 다시 계산했습니다')} />}
        {line.classification && <section><h3 className="h3">카테고리 분류</h3>
          <dl className="kv"><dt>분류 결과</dt><dd>{CATEGORIES[line.classification.category]}
            {line.status === 'excluded_category' && '로 분류됨, 계산 대상 아님'}</dd>
          <dt>근거</dt><dd>{line.classification.reason}</dd></dl>
          {(line.classification.warnings ?? []).map((w) => <Notice key={w} tone="warn">{w}</Notice>)}
          {line.classification.manual && <dl className="kv">
            <dt>수정 기록</dt><dd>{line.classification.manual.modified_by} · {line.classification.manual.modified_at}</dd>
            <dt>수정 사유</dt><dd>{line.classification.manual.reason}</dd>
            <dt>자동 분류</dt><dd>{CATEGORIES[line.classification.automatic?.category]} · {line.classification.automatic?.reason}</dd>
          </dl>}
          <Notice>키워드 규칙은 새 단어를 일반화하지 못합니다. 판단 불가 행은 분류에 필요한 입력을 확인하세요.</Notice>
        </section>}

        <section>
          <h3 className="h3">분류 직접 수정</h3>
          <label className="input"><select aria-label="카테고리 직접 선택" value={category} onChange={(e) => setCategory(e.target.value)}>
            {Object.entries(CATEGORIES).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select></label>
          <label className="input area"><textarea aria-label="분류 수정 사유" placeholder="수정 사유 (필수)"
            value={classificationReason} onChange={(e) => setClassificationReason(e.target.value)} /></label>
          <button type="button" className="btn" disabled={!classificationReason.trim() || !user.trim() || busy}
            onClick={saveClassification}>분류 수정 저장</button>
        </section>

        {needsForm && (
          <section>
            <div className="row" style={{ justifyContent: 'space-between', marginBottom: 8 }}><h3 className="h3">형태를 골라 주세요</h3><Tag tone="warn">확인 필요 · 형태</Tag></div>
            <div style={{ marginBottom: 12 }}><Notice>
              품목명만으로는 형태를 정할 수 없습니다. 후보 <b>{cand?.name ?? '—'}</b>.
              {range && <> 형태에 따라 계수가 <b>{num(range[0], 2)} ~ {num(range[1], 2)} kg CO2e/kg</b>로 차이 납니다.</>}
            </Notice></div>
            {!options && <div className="sm muted">형태 목록을 불러오는 중입니다…</div>}
            {variants.length > 0 && variants.length <= 4 && (
              <div className="seg" style={{ marginBottom: 8, flexWrap: 'wrap', height: 'auto' }}>
                {variants.map((v) => <button key={v.factor_id} type="button" className={String(formSel) === String(v.factor_id) ? 'on' : ''} onClick={() => setFormSel(String(v.factor_id))}>{v.factor_name}</button>)}
              </div>
            )}
            {variants.length > 0 && (
              <label className="input" style={{ width: '100%' }}>
                <select value={formSel} onChange={(e) => setFormSel(e.target.value)} aria-label="형태 고르기">
                  <option value="">{variants.length > 4 ? `형태 고르기 (${variants.length}개)` : '다른 형태 고르기'}</option>
                  {variants.map((v) => <option key={v.factor_id} value={v.factor_id}>{v.factor_name}</option>)}
                  <option value="other">기타 (직접 입력)</option>
                </select>
              </label>
            )}
            {formSel === 'other' && (
              <label className="input area" style={{ marginTop: 8 }}><textarea value={freeText} onChange={(e) => setFreeText(e.target.value)} placeholder="형태를 직접 적어 주세요. 구매액으로 추정합니다." aria-label="형태 직접 입력" /></label>
            )}
          </section>
        )}

        {needsNaics && (
          <section>
            <div className="row" style={{ justifyContent: 'space-between', marginBottom: 8 }}><h3 className="h3">업종을 골라 주세요</h3><Tag tone="warn">확인 필요 · 업종</Tag></div>
            <div style={{ marginBottom: 12 }}><Notice>맞는 배출계수가 없어 구매액으로 추정합니다. 이 품목을 만드는 업종을 고르세요.</Notice></div>
            <label className="input"><Icon name="search" /><input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="업종 이름이나 번호로 찾기" aria-label="업종 검색" /></label>
            <div style={{ marginTop: 8 }}>
              {(query.trim() ? naics : []).map((n) => (
                <div key={n.naics_code} className={`opt${naicsSel === n.naics_code ? ' on' : ''}`} onClick={() => setNaicsSel(n.naics_code)} role="radio" aria-checked={naicsSel === n.naics_code}>
                  <span className={`rd${naicsSel === n.naics_code ? ' on' : ''}`} /><div><b className="sm">{n.title}</b><div className="sm muted">{n.naics_code}</div></div>
                </div>
              ))}
            </div>
          </section>
        )}

        {(line.findings ?? []).length > 0 && (
          <section>
            <div className="row" style={{ justifyContent: 'space-between', marginBottom: 8 }}><h3 className="h3">경고 {line.findings.length}건</h3>{st && <Tag tone={st.tone}>{st.label}</Tag>}</div>
            <div className="stack" style={{ gap: 8 }}>
              {line.findings.map((f, i) => <Notice key={i} tone="warn"><b>{term(RULES, f.rule_id)}.</b> {f.message}</Notice>)}
            </div>
            {errorFindings.length > 0 && (
              <div style={{ marginTop: 16 }}>
                <h3 className="h3" style={{ marginBottom: 8 }}>예외로 승인</h3>
                <div className="sm muted" style={{ marginBottom: 8 }}>경고를 확인했고 값이 맞다면 사유를 남기고 승인합니다. 사유는 검증기관용 파일에 들어갑니다.</div>
                <label className="input area"><textarea value={reason} onChange={(e) => setReason(e.target.value)} placeholder="승인 사유" aria-label="예외 승인 사유" /></label>
                <div className="row" style={{ justifyContent: 'flex-end', marginTop: 8 }}>
                  <button type="button" className={`btn ${reason.trim() ? 'pri' : 'off'}`} disabled={!reason.trim() || busy} onClick={() => ack(errorFindings[0].rule_id)}>예외 승인</button>
                </div>
              </div>
            )}
          </section>
        )}

        <section>
          <h3 className="h3" style={{ marginBottom: 4 }}>계산 근거</h3>
          {calc ? (
            <dl className="kv">
              <dt>계산 방법</dt><dd>{method === 'average_data' && calc.assumptions?.inputs?.kind === 'hotel' ? '숙박 평균 계수' : METHODS[method]?.long ?? '—'}</dd>
              {cand && method !== 'supplier_specific' && method !== 'hybrid' && <><dt>계수</dt><dd>{cand.name} · {num(cand.kgco2e, 4)} kg CO2e/{cand.unit} · {term(SOURCES, cand.source)}</dd></>}
              {calc.assumptions?.inputs?.factor_name && <><dt>적용 계수</dt><dd>{calc.assumptions.inputs.factor_name} · {term(SOURCES, calc.assumptions.inputs.factor_source)}{calc.assumptions.inputs.rf_reason && ` · ${calc.assumptions.inputs.rf_reason}`}</dd></>}
              <dt>수량</dt><dd>{num(line.quantity)} {line.unit}</dd>
              <dt>계산식</dt><dd>{calc.assumptions?.formula ?? '—'}</dd>
              <dt>배출량</dt><dd>{tonnes(calc.kgco2e, 3)} t CO2e</dd>
              {calc.assumptions?.complete === false && <><dt>빠진 항목</dt><dd>{(calc.assumptions.missing ?? []).join(', ') || '일부 항목'} · 입력된 항목만 더한 값입니다</dd></>}
            </dl>
          ) : <div className="sm muted" style={{ padding: '8px 0' }}>{needsForm ? '형태를 고르면 계산됩니다.' : needsNaics ? '업종을 고르면 계산됩니다.' : '계산 결과가 없습니다.'}</div>}
        </section>

        {calc && (
          <section>
            <h3 className="h3" style={{ marginBottom: 4 }}>이 방법을 고른 이유</h3>
            <p className="sm muted" style={{ margin: '0 0 8px' }}>정확한 자료부터 찾고, 처음 찾은 방법을 씁니다.</p>
            <div className="rail">
              {reasonSteps(line, method).map((s) => (
                <div key={s.id} className={`rs ${s.ok ? 'done' : 'no'}`}>
                  <span className="dot"><Icon name={s.ok ? 'check' : 'x'} size={12} /></span>
                  <div><b className="sm">{s.title}</b> <span className="sm muted">{s.ok ? s.yes : `없음 · ${s.no}`}</span></div>
                </div>
              ))}
            </div>
          </section>
        )}

        <section>
          <div className="row" style={{ justifyContent: 'space-between', marginBottom: 4 }}>
            <h3 className="h3">연결된 협력사 자료</h3>
            <button type="button" className="btn sm" onClick={() => nav('/suppliers')}>협력사 자료 보기<Icon name="arrow" size={14} /></button>
          </div>
          {link ? (
            <dl className="kv" style={{ marginTop: 4 }}>
              <dt>연결된 자료</dt><dd>{line.supplier} · {link.kind === 'company' ? '회사 단위' : '제품 단위'} · {BASIS[link.basis] ?? link.basis}</dd>
              {link.hybrid_blocked && <><dt>쓰지 못한 이유</dt><dd>{link.hybrid_blocked.join(', ')}</dd></>}
              {link.missing_reason && <><dt>협력사가 적은 사유</dt><dd>{link.missing_reason}</dd></>}
            </dl>
          ) : <div className="sm muted" style={{ padding: '8px 0' }}>연결된 협력사 자료가 없습니다. 협력사 자료 화면에서 자료를 올리거나 연결할 수 있습니다.</div>}
        </section>
      </div>
    </Modal>
  )
}
