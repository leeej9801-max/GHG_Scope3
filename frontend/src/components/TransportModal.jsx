import { useEffect, useState } from 'react'
import api from '@/api/client'
import { Cb, ErrorNotice, Modal, Notice, Panel } from '@/components/ui'

export default function TransportModal({ batchId, onDone, close }) {
  const [rows, setRows] = useState(null)
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    let off = false
    api.get(`/batches/${batchId}/supplier-transport`)
      .then((r) => { if (!off) setRows(r.data) }).catch((e) => { if (!off) setError(e) })
    return () => { off = true }
  }, [batchId])
  const change = (sid, key, value) => setRows((old) => old.map((r) => r.supplier_id === sid ? { ...r, [key]: value } : r))
  const save = async () => {
    setBusy(true); setError(null)
    try {
      const { data } = await api.post(`/batches/${batchId}/supplier-transport`, { suppliers: rows })
      for (const id of new Set([batchId, ...data.batch_ids])) await api.post(`/batches/${id}/run`)
      await onDone()
    } catch (e) { setError(e) } finally { setBusy(false) }
  }
  return (
    <Modal title="협력사 운송 정보 확인" sub="저장 후 카테고리를 분류하고 Cat.1·2·4·5·6 배출량을 계산합니다."
      onClose={() => { if (!busy) close() }} footer={<>
        <button type="button" className="btn ghost" disabled={busy} onClick={close}>닫기</button>
        <button type="button" className="btn pri" disabled={!rows || busy} onClick={save}>{busy ? '분류·계산 중…' : '저장하고 분류·계산'}</button>
      </>}>
      <ErrorNotice error={error} />
      <Notice>모르는 값은 비워 두세요. 고정자산 여부는 구매 파일의 Y/N 열을 사용합니다.
        키워드 규칙은 새 단어를 일반화하지 못합니다. 분류 결과와 근거를 확인하세요.
        운송비 부담자는 선택 입력입니다. 비워 두면 기존 규칙으로 분류하고 경고를 표시합니다.</Notice>
      <Panel title="협력사별 운송 입력">
        <div className="scroll"><table><thead><tr><th>협력사</th><th>운송 주체</th><th>운송비 부담자</th></tr></thead>
          <tbody>{(rows ?? []).map((r) => <tr key={r.supplier_id}>
            <td>{r.supplier_id}</td><td><div className="row">
              {[['own', '자사 차량'], ['third', '제3자']].map(([value, label]) => <label key={value} className="row sm"
                onClick={() => change(r.supplier_id, 'transport_party', r.transport_party === value ? '' : value)}>
                <Cb on={r.transport_party === value} label={`${r.supplier_id} 운송 주체 ${label}`}
                  onClick={() => change(r.supplier_id, 'transport_party', r.transport_party === value ? '' : value)} />{label}
              </label>)}
            </div></td><td><div className="row">
              {[['self', '자사'], ['third', '제3자']].map(([value, label]) => <label key={value} className="row sm"
                onClick={() => change(r.supplier_id, 'cost_payer', r.cost_payer === value ? '' : value)}>
                <Cb on={r.cost_payer === value} label={`${r.supplier_id} 운송비 부담자 ${label}`}
                  onClick={() => change(r.supplier_id, 'cost_payer', r.cost_payer === value ? '' : value)} />{label}
              </label>)}
            </div></td>
          </tr>)}</tbody></table></div>
        {rows?.length === 0 && <div className="empty">협력사 번호가 있는 구매 행이 없습니다.</div>}
      </Panel>
    </Modal>
  )
}
