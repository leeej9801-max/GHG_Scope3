import { useCallback, useEffect, useMemo, useState } from 'react'
import { Navigate } from 'react-router'
import api from '@/api/client'
import LinkRowsModal from '@/components/LinkRowsModal'
import { Toolbar } from '@/components/Shell'
import SupplierUploadModal from '@/components/SupplierUploadModal'
import TransportModal from '@/components/TransportModal'
import { Empty, ErrorNotice, Hint, Icon, Modal, Notice, Panel, Seg, Tag } from '@/components/ui'
import { useApp } from '@/lib/useApp'
import { asLines, num, saveBlob } from '@/lib/format'

const dateOnly = (iso) => String(iso ?? '').slice(0, 10)

// 요청 우선도 읽는 법. 서버 가정값(priority.py)을 옮겨 적은 것이라 서버 값이 바뀌면 같이 고친다
const PRIORITY_ROWS = [['구매액 추정', 1, '1.0'], ['평균 계수', 2, '0.5'], ['회사 자료', 3, '0.2'], ['협력사 실측', 4, '0']]
function PriorityKey() {
  return (
    <div className="pkey">
      <div className="pkey-head">클수록 먼저 요청 <span>(배출량이 아닙니다)</span></div>
      <div className="pkey-eq"><b>추정 배출량</b><i>×</i><b>1.0 ~ 0</b><i>=</i><b className="on">요청 우선도</b></div>
      {PRIORITY_ROWS.map(([label, level, weight]) => (
        <div key={label} className="pkey-row">
          <span className="lv" aria-hidden="true">{[1, 2, 3, 4].map((n) => <i key={n} className={n <= level ? 'f' : ''} />)}</span>
          <span>{label}</span><b>×{weight}</b>
        </div>
      ))}
      <div className="pkey-note">가스·특수 소재는 한 번 더 ×2</div>
    </div>
  )
}

export default function SupplierPage() {
  const { batch, loaded } = useApp()
  if (loaded && !batch) return <Navigate to="/upload" replace />
  if (!batch) return null
  return <SupplierBody key={batch.id} batch={batch} />
}

function SupplierBody({ batch }) {
  const { user, notify, reload } = useApp()
  const [data, setData] = useState([])
  const [unlinked, setUnlinked] = useState([])
  const [missing, setMissing] = useState([])
  const [scores, setScores] = useState({})
  const [order, setOrder] = useState('tool')
  const [error, setError] = useState(null)
  const [upload, setUpload] = useState(false)
  const [linking, setLinking] = useState(null)
  const [reasonFor, setReasonFor] = useState(null)
  const [reasonText, setReasonText] = useState('')
  const [lines, setLines] = useState([])
  const [bulk, setBulk] = useState(false)
  const [busy, setBusy] = useState(false)
  const [transport, setTransport] = useState(false)

  const year = batch.report_year
  const batchId = batch.id
  const [tick, setTick] = useState(0)
  const refresh = useCallback(() => setTick((t) => t + 1), [])
  useEffect(() => {
    let off = false
    Promise.all([
      api.get('/supplier-data', { params: { report_year: year } }),
      api.get('/supplier-data/unlinked', { params: { report_year: year } }),
      api.get(`/batches/${batchId}/suppliers-without-data`),
    ]).then(([d, u, m]) => { if (!off) { setData(d.data); setUnlinked(u.data); setMissing(m.data); setError(null) } })
      .catch((e) => { if (!off) setError(e) })
    api.get(`/batches/${batchId}/lines`).then((r) => { if (!off) setLines(asLines(r.data)) }).catch(() => {})
    // 요청 우선도는 협력사 요청용 꾸러미에서 읽는다. 못 읽어도 화면은 쓸 수 있다
    api.get(`/batches/${batchId}/export`, { params: { package: 'next', format: 'json' } })
      .then((r) => {
        const sheet = Object.values(r.data).find((rows) => Array.isArray(rows) && rows.some((x) => x['공급사'] != null)) ?? []
        if (!off) setScores(Object.fromEntries(sheet.filter((x) => x['공급사'] != null).map((x) => [String(x['공급사']), x['점수']])))
      }).catch(() => { if (!off) setScores({}) })
    return () => { off = true }
  }, [batchId, year, tick])

  const fileOf = useMemo(() => Object.fromEntries(data.map((d) => [d.id, d.source_file])), [data])
  const suppliers = useMemo(() => {
    const by = new Map()
    missing.forEach((m) => {
      const s = by.get(m.supplier_id) ?? { supplier_id: m.supplier_id, status: m.status, reasons: [], amounts: [], missing_reason: m.missing_reason }
      s.amounts.push(`${num(m.amount_sum)}${m.currency ? ` ${m.currency}` : ''}`)
      s.reasons.push(...(m.blocked_reasons ?? []))
      if (m.status === 'blocked') s.status = 'blocked'
      by.set(m.supplier_id, s)
    })
    const list = [...by.values()].map((s) => ({ ...s, reasons: [...new Set(s.reasons)], score: scores[s.supplier_id] ?? null }))
    // 구매액 큰 순은 서버가 이미 금액 순으로 준 순서(첫 등장 순)를 쓴다
    return order === 'tool' && Object.keys(scores).length ? [...list].sort((a, b) => (b.score ?? -1) - (a.score ?? -1)) : list
  }, [missing, scores, order])

  // 미제출 사유를 적은 협력사의 검토 대기 행. 형태·업종이 남은 행은 서버가 건너뛴다
  const reasoned = useMemo(() => new Set(suppliers.filter((s) => s.missing_reason).map((s) => s.supplier_id)), [suppliers])
  const targets = useMemo(() => lines.filter((l) => l.status === 'needs_review' && reasoned.has(l.supplier)), [lines, reasoned])
  const bulkReview = async () => {
    if (!user.trim()) { notify('왼쪽 아래에 담당자 이름을 입력하세요'); return }
    setBusy(true)
    try {
      const { data: r } = await api.post('/lines/review-bulk', { line_ids: targets.map((l) => l.id), user: user.trim() })
      notify(`${r.reviewed.length}행을 검토 완료로 표시했습니다${r.skipped.length ? ` · ${r.skipped.length}행은 건너뜀` : ''}`)
      setBulk(false); reload(); refresh()
    } catch (e) { setError(e); setBulk(false) } finally { setBusy(false) }
  }

  const linkedRows = data.reduce((n, d) => n + (d.linked_lines ?? 0), 0)
  const unlinkedRows = unlinked.map((u) => ({ ...u, file: fileOf[u.id] ?? '—', supplier_id: u.supplier_id }))
  const exportNext = async () => {
    try { saveBlob((await api.get(`/batches/${batchId}/export`, { params: { package: 'next', format: 'xlsx' }, responseType: 'blob' })).data, 'next.xlsx') } catch (e) { setError(e) }
  }
  const saveReason = async () => {
    if (!user.trim()) { notify('왼쪽 아래에 담당자 이름을 입력하세요'); return }
    try {
      await api.post(`/suppliers/${encodeURIComponent(reasonFor)}/missing-reason`, { report_year: year, reason: reasonText, user: user.trim() })
      notify('사유를 저장했습니다. 검증기관용 파일에 들어갑니다'); setReasonFor(null); setReasonText(''); refresh()
    } catch (e) { setError(e) }
  }

  return (
    <>
      <Toolbar title="협력사 자료" sub={`구매한 원자재·서비스 · ${year}년 · 받은 자료 ${num(data.length)}건 · 구매 행 ${num(linkedRows)}개 연결`}>
        <button type="button" className="btn" onClick={() => setTransport(true)}>운송 정보·카테고리 분류</button>
        <button type="button" className="btn" onClick={() => setUpload(true)}><Icon name="upload" />자료 올리기</button>
        <button type="button" className="btn" onClick={exportNext}><Icon name="download" />협력사 요청 파일 내보내기</button>
      </Toolbar>
      <div className="body">
        <ErrorNotice error={error} />
        <Panel title="연결 안 된 자료" meta={<><Tag tone={unlinked.length ? 'warn' : 'neu'}>{unlinked.length}건</Tag><span className="sm muted" style={{ marginLeft: 4 }}>자동 연결 기준(품번, 품목명, 회사)에 맞지 않았습니다</span></>}>
          {unlinked.length === 0 ? <Empty title="연결 안 된 자료가 없습니다">자료를 올리면 자동 연결되지 않은 파일이 여기에 나옵니다.</Empty> : (
            <div className="scroll" style={{ maxHeight: 220 }}>
              <table className="fx"><colgroup><col style={{ width: '26%' }} /><col style={{ width: '12%' }} /><col style={{ width: '16%' }} /><col style={{ width: '30%' }} /><col style={{ width: '16%' }} /></colgroup>
                <thead><tr><th>파일</th><th>협력사</th><th>자료 종류</th><th>맞지 않은 이유</th><th /></tr></thead>
                <tbody>{unlinkedRows.map((u, i) => (
                  <tr key={u.id}><td>{u.file}</td><td>{u.supplier_id}</td><td>{u.kind === 'company' ? '회사 단위 자료' : '제품 단위 배출량'}</td><td>{u.reason}</td>
                    <td style={{ textAlign: 'right' }}><button type="button" className={`btn sm${i === 0 ? ' pri' : ''}`} onClick={() => setLinking(u)}>구매 행 고르기</button></td></tr>))}</tbody></table>
            </div>
          )}
        </Panel>
        <div className="cols" style={{ gridTemplateColumns: '1fr 1fr', flex: 1 }}>
          <Panel title="받은 자료" meta={<span className="sm muted">{num(data.length)}건</span>} grow>
            {data.length === 0 ? (
              <Empty title="아직 받은 협력사 자료가 없습니다">지금은 모든 행을 평균 계수나 구매액으로 계산했습니다.
                <span className="row" style={{ marginTop: 8 }}><button type="button" className="btn pri" onClick={() => setUpload(true)}><Icon name="upload" size={14} />자료 올리기</button></span></Empty>
            ) : (
              <div className="scroll"><table className="fx"><colgroup><col style={{ width: '34%' }} /><col style={{ width: '24%' }} /><col style={{ width: '18%' }} /><col style={{ width: '24%' }} /></colgroup>
                <thead><tr><th>협력사</th><th>자료 종류</th><th className="num">연결된 행</th><th className="num">받은 날</th></tr></thead>
                <tbody>{data.map((d) => <tr key={d.id}><td>{d.supplier_name || d.supplier_id}</td><td>{d.kind === 'company' ? '회사 단위' : '제품 단위'}</td><td className="num">{num(d.linked_lines)}</td><td className="num muted">{dateOnly(d.uploaded_at)}</td></tr>)}</tbody></table></div>
            )}
          </Panel>
          <Panel title="자료 없는 협력사 · 데이터 요청 우선" grow actions={<Seg small value={order} onChange={setOrder} items={[{ key: 'tool', label: '이 도구 순서' }, { key: 'spend', label: '구매액 큰 순' }]} />}
            footer={<>
              <span>협력사 자료로 계산되는 행이 없는 곳입니다</span>
              <button type="button" className={`btn sm ${targets.length ? 'pri' : 'off'}`} disabled={!targets.length} onClick={() => setBulk(true)}
                title="미제출 사유를 적은 협력사의 검토 대기 행을 한 번에 검토 완료로 표시합니다">
                <Icon name="check" size={14} />사유 적은 협력사 {targets.length}행 검토 완료
              </button>
            </>}>
            {suppliers.length === 0 ? <Empty title="모든 협력사의 자료가 쓰이고 있습니다" /> : (
              <div className="scroll" style={{ position: 'relative' }}><table className="fx">
                <colgroup><col style={{ width: '9%' }} /><col style={{ width: '14%' }} /><col style={{ width: '26%' }} /><col style={{ width: '21%' }} /><col style={{ width: '30%' }} /></colgroup>
                <thead><tr><th className="num">순위</th><th>협력사</th><th>상태</th>
                  <th className="num hl" style={{ overflow: 'visible' }}>{order === 'tool' ? <>요청 우선도<Hint><PriorityKey /></Hint></> : '구매액'}</th><th className="num">미제출 사유</th></tr></thead>
                <tbody>{suppliers.map((s, i) => (
                  <tr key={s.supplier_id}>
                    <td className="num muted">{i + 1}</td><td>{s.supplier_id}</td>
                    <td><Tag tone={s.status === 'blocked' ? 'warn' : 'neu'}>{s.status === 'blocked' ? '받았지만 계산에 못 씀' : '자료 없음'}</Tag></td>
                    <td className="num hl"><b>{order === 'tool' ? (s.score == null ? '—' : num(s.score, 1)) : s.amounts.join(', ')}</b></td>
                    <td className="num ell" title={s.reasons.join(', ')}>{s.missing_reason
                      ? <span className="sm">{s.missing_reason}</span>
                      : <button type="button" className="link sm" onClick={() => { setReasonFor(s.supplier_id); setReasonText('') }}><Icon name="download" size={12} />사유 적기</button>}
                      {s.status === 'blocked' && s.reasons.length > 0 && <div className="cap12 muted">{s.reasons[0]}</div>}</td>
                  </tr>))}</tbody></table>
                {reasonFor && (
                  <div className="pop" style={{ top: 120, right: 16, width: 340 }}>
                    <div className="row" style={{ padding: '12px 16px 0', justifyContent: 'space-between' }}><b className="sm">{reasonFor} · 미제출 사유</b>
                      <button type="button" className="btn ghost sm" onClick={() => setReasonFor(null)} aria-label="닫기"><Icon name="x" size={14} /></button></div>
                    <div style={{ padding: '8px 16px 12px' }}>
                      <label className="input area" style={{ minHeight: 72 }}><textarea autoFocus value={reasonText} onChange={(e) => setReasonText(e.target.value)} placeholder="자료를 받지 못한 이유" aria-label="미제출 사유" /></label>
                      <div className="sm muted" style={{ marginTop: 6 }}>적은 사유는 검증기관용 파일에 들어갑니다.</div>
                    </div>
                    <div className="pf" style={{ justifyContent: 'flex-end', gap: 8 }}>
                      <button type="button" className="btn ghost sm" onClick={() => setReasonFor(null)}>취소</button>
                      <button type="button" className={`btn sm ${reasonText.trim() ? 'pri' : 'off'}`} disabled={!reasonText.trim()} onClick={saveReason}>저장</button>
                    </div>
                  </div>
                )}
              </div>
            )}
          </Panel>
        </div>
      </div>
      {bulk && (
        <Modal title="사유 적은 협력사 행을 검토 완료로 표시" sub={`${num(reasoned.size)}개 협력사 · 검토 대기 ${num(targets.length)}행`} onClose={() => setBulk(false)}
          footer={<>
            <button type="button" className="btn ghost lg" onClick={() => setBulk(false)}>취소</button>
            <button type="button" className={`btn lg ${busy ? 'off' : 'pri'}`} disabled={busy} onClick={bulkReview}><Icon name="check" />{busy ? '표시하는 중…' : '검토 완료로 표시'}</button>
          </>}>
          <Notice>
            협력사가 자료를 못 낸 이유를 적었고, 현재 계산(평균 계수·구매액 추정)을 그대로 받아들이는 행만 표시하세요.
            형태·업종을 아직 고르지 않은 행은 건너뜁니다.
          </Notice>
          <table className="fx"><colgroup><col style={{ width: '30%' }} /><col style={{ width: '70%' }} /></colgroup>
            <thead><tr><th>협력사</th><th>미제출 사유</th></tr></thead>
            <tbody>{suppliers.filter((s) => s.missing_reason).map((s) => <tr key={s.supplier_id}><td>{s.supplier_id}</td><td className="ell" style={{ maxWidth: 'none' }}>{s.missing_reason}</td></tr>)}</tbody></table>
        </Modal>
      )}
      {upload && <SupplierUploadModal reportYear={year} onDone={() => { refresh(); reload() }} close={() => setUpload(false)} />}
      {transport && <TransportModal batchId={batchId} close={() => setTransport(false)}
        onDone={async () => { setTransport(false); refresh(); await reload(); notify('카테고리 분류와 계산을 마쳤습니다') }} />}
      {linking && <LinkRowsModal item={linking} batchId={batchId} user={user} close={() => setLinking(null)}
        onDone={(n) => { setLinking(null); notify(`${n}행에 연결했습니다. 다시 계산했습니다`); refresh() }} />}
    </>
  )
}
