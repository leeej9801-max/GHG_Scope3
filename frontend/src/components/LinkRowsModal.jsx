import { useEffect, useState } from 'react'
import api from '@/api/client'
import { Cb, ErrorNotice, Modal, Notice, Panel } from '@/components/ui'
import { asLines, calcOf, num } from '@/lib/format'
import { METHODS } from '@/lib/terms'

// 연결 안 된 자료를 구매 행에 직접 연결한다. 같은 협력사의 행만 보인다
export default function LinkRowsModal({ item, batchId, user, onDone, close }) {
  const [rows, setRows] = useState(null)
  const [selected, setSelected] = useState(() => new Set())
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)

  useEffect(() => {
    api.get(`/batches/${batchId}/lines`).then((r) => setRows(asLines(r.data).filter((l) => l.supplier === item.supplier_id))).catch(setError)
  }, [batchId, item.supplier_id])

  const toggle = (id) => setSelected((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n })
  const link = async () => {
    if (!user.trim()) { setError({ detail: '왼쪽 아래에 담당자 이름을 입력하세요.' }); return }
    setBusy(true); setError(null)
    try {
      await api.post(`/supplier-data/${item.id}/link`, { line_ids: [...selected], user: user.trim() })
      await api.post(`/batches/${batchId}/run`)
      await onDone(selected.size)
    } catch (e) { setError(e) } finally { setBusy(false) }
  }

  return (
    <Modal title="구매 행 고르기" sub="이 자료를 연결할 구매 행을 고르세요" onClose={close}
      footer={<>
        <button type="button" className="btn ghost lg" onClick={close}>취소</button>
        <button type="button" className={`btn lg ${selected.size && !busy ? 'pri' : 'off'}`} disabled={!selected.size || busy} onClick={link}>{busy ? '연결하고 다시 계산하는 중…' : `${selected.size}행에 연결`}</button>
      </>}>
      <ErrorNotice error={error} />
      <Notice><b>{item.file}</b> · {item.kind === 'company' ? '회사 단위 자료' : '제품 단위 배출량'}{item.part_no && ` · 품번 ${item.part_no}`}
        <div className="muted">맞지 않은 이유: {item.reason}</div></Notice>
      <Panel title={`${item.supplier_id}의 구매 행`} meta={<span className="sm muted">{rows ? `${rows.length}행` : ''} · 같은 협력사 행만 보입니다</span>}
        footer={<><span>{selected.size}행 선택됨</span><span>{rows ? `1–${rows.length} / ${rows.length}행` : ''}</span></>}>
        <div className="scroll" style={{ maxHeight: 280 }}>
          <table className="rv">
            <thead><tr><th style={{ width: 44 }} /><th>품목명</th><th className="num" style={{ width: 104 }}>수량</th><th className="num" style={{ width: 132 }}>금액</th><th style={{ width: 120 }}>지금 계산 방법</th></tr></thead>
            <tbody>
              {(rows ?? []).map((l) => (
                <tr key={l.id} className={`click${selected.has(l.id) ? ' sel' : ''}`} onClick={() => toggle(l.id)}>
                  <td><Cb on={selected.has(l.id)} onClick={() => toggle(l.id)} label={`${l.item_name} 선택`} /></td>
                  <td className="ell" style={{ maxWidth: 'none' }}>{l.item_name}</td>
                  <td className="num">{num(l.quantity)} {l.unit}</td><td className="num">{num(l.amount)}</td>
                  <td>{METHODS[calcOf(l)?.method]?.label ?? '계산 전'}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {rows?.length === 0 && <div className="empty">이 협력사의 구매 행이 없습니다.</div>}
        </div>
      </Panel>
    </Modal>
  )
}
