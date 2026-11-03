import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, Navigate } from 'react-router'
import api from '@/api/client'
import ConfirmModal from '@/components/ConfirmModal'
import ExportMenu from '@/components/ExportMenu'
import RowModal from '@/components/RowModal'
import { Toolbar } from '@/components/Shell'
import { Cb, Empty, ErrorNotice, Icon, Panel, Seg, Tag } from '@/components/ui'
import { useApp } from '@/lib/useApp'
import { asLines, calcOf, num, tonnes } from '@/lib/format'
import { CATEGORIES, METHODS, METHOD_ORDER, STATUS, RULES, term } from '@/lib/terms'

const PAGE = 50
const hasWarning = (line) => (line.findings ?? []).length > 0 || (line.classification?.warnings ?? []).length > 0
const FILTER_STATUS = { form: ['needs_form', 'needs_naics'], review: ['needs_review'], done: ['reviewed'], excluded: ['excluded_error'] }

function Level({ level }) {
  return <span className="lv" aria-hidden="true">{[1, 2, 3, 4].map((i) => <i key={i} className={i <= level ? 'f' : ''} />)}</span>
}

export default function ReviewPage() {
  const { batch, loaded } = useApp()
  if (loaded && !batch) return <Navigate to="/upload" replace />
  if (!batch) return null
  return <ReviewBody key={batch.id} batch={batch} />
}

function ReviewBody({ batch }) {
  const { user, reload, notify } = useApp()
  const [lines, setLines] = useState(null)
  const [confirmed, setConfirmed] = useState(false)
  const [error, setError] = useState(null)
  const [filter, setFilter] = useState('all')
  const [warnOnly, setWarnOnly] = useState(false)
  const [method, setMethod] = useState('all')
  const [q, setQ] = useState('')
  const [page, setPage] = useState(0)
  const [selected, setSelected] = useState(() => new Set())
  const [open, setOpen] = useState(null) // 행 상세로 연 행의 목록 위치
  const [confirm, setConfirm] = useState(false)
  const [exporting, setExporting] = useState(false)
  const [tipX, setTipX] = useState(null)

  const batchId = batch.id
  const [tick, setTick] = useState(0)
  const refresh = useCallback(() => { setConfirmed(false); setTick((t) => t + 1); reload() }, [reload])
  useEffect(() => {
    let off = false
    api.get(`/batches/${batchId}/lines`)
      .then((r) => { if (!off) { setLines(asLines(r.data)); setConfirmed(r.data.confirmed === true); setError(null) } })
      .catch((e) => { if (!off) { setConfirmed(false); setError(e) } })
    return () => { off = true }
  }, [batchId, tick])

  const all = useMemo(() => lines ?? [], [lines])
  const stat = useMemo(() => {
    const byStatus = (list) => all.filter((l) => list.includes(l.status)).length
    return { form: byStatus(FILTER_STATUS.form), review: byStatus(FILTER_STATUS.review), done: byStatus(FILTER_STATUS.done),
      warn: all.filter(hasWarning).length }
  }, [all])
  const share = useMemo(() => {
    const kg = Object.fromEntries(METHOD_ORDER.map((m) => [m, 0]))
    let total = 0
    all.forEach((l) => { const c = calcOf(l); if (c && kg[c.method] != null) { kg[c.method] += Number(c.kgco2e) || 0; total += Number(c.kgco2e) || 0 } })
    return { kg, total }
  }, [all])
  const spendSuppliers = useMemo(() => new Set(all.filter((l) => calcOf(l)?.method === 'spend_based' && l.supplier).map((l) => l.supplier)).size, [all])

  const view = useMemo(() => all.filter((l) => {
    if (filter !== 'all' && !FILTER_STATUS[filter].includes(l.status)) return false
    if (warnOnly && !hasWarning(l)) return false
    if (method !== 'all' && calcOf(l)?.method !== method) return false
    if (q.trim() && !`${l.item_name} ${l.supplier ?? ''}`.toLowerCase().includes(q.trim().toLowerCase())) return false
    return true
  }), [all, filter, warnOnly, method, q])
  const pages = Math.max(1, Math.ceil(view.length / PAGE))
  const pg = Math.min(page, pages - 1)
  const rows = view.slice(pg * PAGE, pg * PAGE + PAGE)

  const toggle = (id) => setSelected((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n })
  const allOn = rows.length > 0 && rows.every((l) => selected.has(l.id))
  const toggleAll = () => setSelected((s) => { const n = new Set(s); rows.forEach((l) => (allOn ? n.delete(l.id) : n.add(l.id))); return n })

  const bulkReview = async () => {
    if (!user.trim()) { notify('왼쪽 아래에 담당자 이름을 입력하세요'); return }
    try {
      const { data } = await api.post('/lines/review-bulk', { line_ids: [...selected], user: user.trim() })
      notify(`${data.reviewed.length}행을 검토 완료로 표시했습니다${data.skipped.length ? ` · ${data.skipped.length}행은 건너뜀(형태·업종 먼저)` : ''}`)
      setSelected(new Set()); refresh()
    } catch (e) { setError(e) }
  }
  const setFilterKey = (key) => { setFilter(key); setPage(0) }
  const view_from_confirm = (key) => {
    setConfirm(false)
    if (key === 'warn') { setFilter('all'); setWarnOnly(true) } else { setWarnOnly(false); setFilter(key) }
    setPage(0)
  }

  const spendShare = share.total ? share.kg.spend_based / share.total : 0
  const segItems = [{ key: 'all', label: '전체', count: all.length }, { key: 'form', label: '확인 필요', count: stat.form },
    { key: 'review', label: '검토 대기', count: stat.review }, { key: 'done', label: '검토 완료', count: stat.done }]

  return (
    <>
      <Toolbar title="검토" sub={`구매 배치 Cat.1·2·4·5·6 · ${batch.report_year}년`} />
      <div className="body" style={{ gap: 0 }}>
        <ErrorNotice error={error} />
        <div className="row" style={{ gap: 24, marginBottom: 16 }}>{['cat1','cat2','cat4','cat5','cat6'].map(category => {
          const subset = all.filter(l => l.classification?.category === category)
          return <span key={category} className="sm">{CATEGORIES[category]} · {subset.length}행 · {tonnes(subset.reduce((sum, l) => sum + Number(calcOf(l)?.kgco2e ?? 0), 0))} t CO2e · 계산 {subset.filter(l => calcOf(l)).length} · 검토 {subset.filter(l => l.status === 'reviewed').length} · 미결 {subset.filter(l => l.status !== 'reviewed').length}</span>
        })}</div>
        <div className="row" style={{ gap: 32, margin: '0 0 16px', alignItems: 'center' }}>
          <div style={{ whiteSpace: 'nowrap', display: 'flex', flexDirection: 'column', justifyContent: 'center' }}><div className="sm muted">Cat.1·2·4·5·6 지원범위 배출량</div><div><span className="big">{tonnes(share.total)}</span> <span className="muted">t CO2e</span></div></div>
          <div className="barwrap" tabIndex={0} aria-label="계산 방법별 배출량 구성"
            onMouseMove={(e) => {
              // 설명 상자는 마우스 위치를 따라가고, 상자 위로 옮기면 멈춰서 링크를 누를 수 있다
              if (e.target.closest('.tip')) return
              const box = e.currentTarget.getBoundingClientRect()
              setTipX(Math.min(Math.max(e.clientX - box.left, 150), box.width - 150))
            }}>
            {spendShare > 0 && (
              <div className="tip" role="tooltip" style={tipX == null ? undefined : { left: tipX, right: 'auto', transform: 'translateX(-50%)' }}>
                <b>구매액 추정이 총량의 {Math.round(spendShare * 100)}%입니다.</b>{' '}
                협력사 {num(spendSuppliers)}곳 자료를 받으면 이 몫이 줄어듭니다.{' '}
                <Link to="/suppliers" className="link">요청 순서 보기<Icon name="arrow" size={12} /></Link>
              </div>
            )}
            <div className="bar big">{METHOD_ORDER.map((m) => <i key={m} style={{ width: `${share.total ? (share.kg[m] / share.total) * 100 : 0}%`, background: METHODS[m].color }} />)}</div>
            <div className="lg" style={{ marginTop: 8, gap: 24 }}>{METHOD_ORDER.map((m) => <span key={m}><i style={{ background: METHODS[m].color }} />{METHODS[m].long} {share.total ? Math.round((share.kg[m] / share.total) * 100) : 0}%</span>)}</div>
          </div>
          <div className="row" style={{ flex: 'none', alignItems: 'stretch', height: 48 }}>
            <button type="button" className="btn lg" style={{ padding: '0 20px', fontSize: 15, height: 'auto' }} onClick={() => setExporting((v) => !v)} aria-haspopup="dialog"><Icon name="download" size={18} />내보내기<Icon name="chevD" size={14} /></button>
            <button type="button" className="btn lg pri" style={{ padding: '0 28px', fontSize: 15, height: 'auto' }} onClick={() => setConfirm(true)}><Icon name="lock" size={18} />{confirmed ? '확정 완료' : '확정'}</button>
          </div>
        </div>
        <Panel grow tall
          footer={<>
            <span className="row" style={{ gap: 6 }}><Level level={4} />제품 자료 <span className="subtle">→</span> <Level level={1} />구매액 추정 · 계산·검토·확정과 데이터 품질은 별개입니다</span>
            <span className="row"><span>{view.length ? `${pg * PAGE + 1}–${Math.min(view.length, pg * PAGE + PAGE)}` : 0} / {num(view.length)}행</span>
              <button type="button" className="btn sm" disabled={pg === 0} onClick={() => setPage(pg - 1)} aria-label="이전 쪽"><Icon name="chevL" size={14} /></button>
              <span>{pg + 1} / {pages}</span>
              <button type="button" className="btn sm" disabled={pg >= pages - 1} onClick={() => setPage(pg + 1)} aria-label="다음 쪽"><Icon name="chevR" size={14} /></button></span>
          </>}>
          <div className="ph tall" style={{ gap: 12 }}>
            <Seg items={segItems} value={filter} onChange={setFilterKey} />
            <button type="button" className="btn" style={warnOnly ? { background: 'var(--warn-soft)', borderColor: 'var(--warn-soft)', color: 'var(--warn)' } : undefined}
              onClick={() => { setWarnOnly(!warnOnly); setPage(0) }} aria-pressed={warnOnly}><Icon name="warn" />경고 있는 행<span className="c" style={{ color: 'inherit' }}>{stat.warn}</span></button>
            <label className="input" style={{ width: 240, marginLeft: 'auto' }}><Icon name="search" /><input value={q} onChange={(e) => { setQ(e.target.value); setPage(0) }} placeholder="품목명·협력사 검색" aria-label="검색" /></label>
            <label className="input"><select value={method} onChange={(e) => { setMethod(e.target.value); setPage(0) }} aria-label="계산 방법">
              <option value="all">계산 방법: 전체</option>{METHOD_ORDER.map((m) => <option key={m} value={m}>{METHODS[m].long}</option>)}
            </select></label>
          </div>
          {selected.size > 0 && (
            <div className="selbar">
              <Cb on label="선택" /><b>{selected.size}행 선택됨</b>
              <button type="button" className="btn pri sm" onClick={bulkReview}><Icon name="check" size={14} />검토 완료</button>
              <button type="button" className="btn ghost sm" onClick={() => setSelected(new Set())}>선택 해제</button>
              <span className="sm muted" style={{ marginLeft: 'auto' }}>선택한 행은 검토 대기 → 검토 완료로 바뀝니다</span>
            </div>
          )}
          {lines && view.length === 0 ? (
            <Empty title="조건에 맞는 행이 없습니다">{warnOnly || filter !== 'all' || q || method !== 'all' ? '걸어 둔 필터를 줄여 보세요.' : '이 파일에는 행이 없습니다.'}
              <button type="button" className="btn" style={{ marginTop: 8 }} onClick={() => { setFilter('all'); setWarnOnly(false); setMethod('all'); setQ('') }}>필터 해제</button></Empty>
          ) : (
            <div className="scroll">
              <table className="rv">
                <colgroup>{(warnOnly ? [4, 4, 18, 10, 11, 14, 11, 14, 14] : [4, 4, 19, 11, 12, 19, 12, 15, 4]).map((w, i) => <col key={i} style={{ width: `${w}%` }} />)}</colgroup>
                <thead><tr>
                  <th><Cb on={allOn} onClick={toggleAll} label="전체 선택" /></th>
                  <th className="num">#</th><th>품목명</th><th>협력사</th>
                  <th className="num">금액</th><th>계산 방법</th>
                  <th className="num" style={{ paddingRight: 24 }}>배출량 (t CO2e)</th><th style={{ textAlign: 'center' }}>상태</th>
                  {warnOnly ? <th>경고</th> : <th />}
                </tr></thead>
                <tbody>
                  {rows.map((l, i) => {
                    const c = calcOf(l); const m = METHODS[c?.method]; const st = STATUS[l.status]
                    return (
                      <tr key={l.id} className={`click${selected.has(l.id) ? ' sel' : ''}`} onClick={() => setOpen(view.indexOf(l))}>
                        <td><Cb on={selected.has(l.id)} onClick={() => toggle(l.id)} label={`${l.item_name} 선택`} /></td>
                        <td className="num muted">{pg * PAGE + i + 1}</td>
                        <td className="ell" title={l.classification?.reason ?? l.item_name}>{l.item_name}
                          {l.classification && <div className="cap12 muted">{CATEGORIES[l.classification.category]}{l.status === 'excluded_category' ? '로 분류됨, 계산 대상 아님' : ''}</div>}
                          {(l.classification?.warnings ?? []).map((w) => <div key={w} className="cap12 warn">{w}</div>)}</td>
                        <td>{l.supplier ?? '—'}</td>
                        <td className="num">{num(l.amount)}{l.currency && l.currency !== 'KRW' ? <span className="subtle"> {l.currency}</span> : null}</td>
                        <td>{m ? <><Level level={m.level} />{m.label}</> : <span className="subtle">계산 전</span>}</td>
                        <td className="num" style={{ paddingRight: 24 }}>{c ? tonnes(c.kgco2e) : <span className="subtle">{l.status === 'needs_form' ? '형태 고른 뒤' : l.status === 'needs_naics' ? '업종 고른 뒤' : '—'}</span>}</td>
                        <td style={{ textAlign: 'center' }}>{st && <Tag tone={st.tone}>{l.status === 'reviewed' && <Icon name="check" size={12} />}{st.label}</Tag>}</td>
                        {warnOnly ? <td className="ell"><span className="warn">{l.classification?.warnings?.[0] || term(RULES, l.findings?.[0]?.rule_id) || '—'}</span></td> : <td />}
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}
          {!lines && !error && <div className="empty">불러오는 중입니다…</div>}
        </Panel>
      </div>
      {open != null && view[open] && <RowModal lines={view} index={open} setIndex={setOpen} batchId={batch.id} reportYear={batch.report_year} user={user} refresh={refresh} notify={notify} close={() => setOpen(null)} />}
      {confirm && <ConfirmModal batch={batch} lines={all} totalKg={share.total} user={user} onView={view_from_confirm}
        onDone={() => { setConfirm(false); notify('확정했습니다'); refresh() }} close={() => setConfirm(false)} />}
      {exporting && <ExportMenu batchId={batch.id} close={() => setExporting(false)} />}
    </>
  )
}
