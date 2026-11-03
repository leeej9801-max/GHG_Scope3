import { useEffect, useState } from 'react'
import api from '@/api/client'
import { ErrorNotice, Icon, Modal, Notice } from '@/components/ui'
import { calcOf, num, tonnes } from '@/lib/format'

// [확정] 확인 창. 남은 일을 표로 보여 주고, 모두 0일 때만 확정할 수 있다
export default function ConfirmModal({ batch, lines, totalKg, user, onView, onDone, close }) {
  const [blockers, setBlockers] = useState(null)
  const [confirmation, setConfirmation] = useState(null)
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const [noticeShown, setNoticeShown] = useState(false)
  const [showNotice, setShowNotice] = useState(false)

  useEffect(() => {
    api.get(`/batches/${batch.id}/blockers`).then((r) => setBlockers(r.data)).catch(setError)
    api.get(`/batches/${batch.id}/confirmation`).then((r) => setConfirmation(r.data)).catch(() => {})
  }, [batch.id])

  const c = blockers?.counts ?? {}
  const rows = blockers && [
    { key: 'form', label: '확인 필요 (형태·업종)', n: (c.needs_form ?? 0) + (c.needs_naics ?? 0) },
    { key: 'review', label: '검토 대기', n: c.needs_review ?? 0 },
    { key: 'warn', label: '풀지 않은 경고', n: blockers.unresolved_errors?.length ?? 0 },
    { key: 'excluded', label: '단위 환산 못 한 행', n: c.excluded_error ?? 0 },
  ]
  const ready = rows && rows.every((r) => r.n === 0)
  const nameOk = user.trim() !== ''

  const undecided = blockers?.notices?.undecided ?? 0
  const missingPayer = blockers?.notices?.cost_payer_missing ?? 0
  const confirm = async () => {
    if (!noticeShown && (undecided || missingPayer)) {
      setNoticeShown(true); setShowNotice(true); return
    }
    setShowNotice(false)
    setBusy(true); setError(null)
    try { await api.post(`/batches/${batch.id}/confirm`, { user: user.trim() }); await onDone() } catch (e) { setError(e) } finally { setBusy(false) }
  }

  if (showNotice) return (
    <Modal title="분류 상태 안내" onClose={() => setShowNotice(false)} footer={<>
      <button type="button" className="btn ghost lg" onClick={() => setShowNotice(false)}>돌아가기</button>
      <button type="button" className="btn pri lg" disabled={busy} onClick={confirm}>그래도 확정</button>
    </>}>
      <Notice tone="warn">판단 불가 행이 {num(undecided)}건 있습니다.
        운송비 부담자 정보 필요 행은 {num(missingPayer)}건입니다.
        판단 불가 행은 배출량 집계에서 제외됩니다. 검증기관용 파일에서 빨간 배경으로 표시합니다.</Notice>
    </Modal>
  )

  return (
    <Modal title={ready ? '확정할 수 있습니다' : '확정하기 전에 남은 일'} sub={`구매 배치 Cat.1·2·4·5·6 · ${batch.report_year}년`} onClose={close}
      footer={<>
        <button type="button" className="btn ghost lg" onClick={close}>취소</button>
        <button type="button" className={`btn lg ${ready && nameOk ? 'pri' : 'off'}`} disabled={!ready || !nameOk || busy} onClick={confirm}><Icon name="lock" />{busy ? '확정하는 중…' : '확정'}</button>
      </>}>
      <ErrorNotice error={error} />
      <Notice>이 파일의 Cat.1·2·4·5·6 지원범위를 배치 전체로 확정합니다. 연간 전사 Scope3 또는 외부 검증 완료가 아닙니다.</Notice>
      {['cat1','cat2','cat4','cat5','cat6'].map(category => {
        const subset = lines.filter(l => l.classification?.category === category)
        return <div className="sm" key={category}>{category} · {subset.length}행 · {tonnes(subset.reduce((sum, l) => sum + Number(calcOf(l)?.kgco2e ?? 0), 0))} t CO2e · 계산 {subset.filter(l => l.calculation).length} · 검토 {subset.filter(l => l.status === 'reviewed').length} · 미결 {subset.filter(l => l.status !== 'reviewed').length}</div>
      })}
      {!blockers && !error && <div className="sm muted">남은 일을 확인하는 중입니다…</div>}
      {rows && (
        <table>
          <thead><tr><th>항목</th><th className="num">행 수</th><th /></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.key}>
                <td>{r.label}</td>
                <td className="num">{r.n === 0 ? <span className="row" style={{ justifyContent: 'flex-end', color: 'var(--primary)' }}><Icon name="check" size={14} />0</span> : <b>{num(r.n)}</b>}</td>
                <td style={{ textAlign: 'right' }}>{r.n > 0 && <button type="button" className="link sm" onClick={() => onView(r.key)}>행 보기<Icon name="arrow" size={12} /></button>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {ready && (
        <dl className="kv">
          <dt>확정 범위</dt><dd>구매 배치 Cat.1·2·4·5·6 · {batch.report_year}년 · {num(lines.filter((l) => l.status !== 'excluded_category').length)}행 · {tonnes(totalKg)} t CO2e</dd>
          <dt>확정하는 사람</dt><dd>{nameOk ? user : <span className="warn">왼쪽 아래에 담당자 이름을 입력하세요</span>}</dd>
        </dl>
      )}
      <Notice>
        {ready
          ? '확정 뒤 구매 내역이나 협력사 자료가 바뀌면 확정이 자동으로 풀립니다. 풀린 이유는 기록에 남습니다.'
          : <>남은 일이 모두 0이어야 확정할 수 있습니다. 각 줄의 <b>행 보기</b>를 누르면 검토 표가 그 조건으로 걸러집니다.</>}
      </Notice>
      {(undecided > 0 || missingPayer > 0) && <Notice tone="warn">
        판단 불가 {num(undecided)}행 · 운송비 부담자 정보 필요 {num(missingPayer)}행 (확정 안내 대상)
      </Notice>}
      {confirmation?.confirmed && <div className="sm muted">이 파일은 이미 확정되어 있습니다.</div>}
    </Modal>
  )
}
