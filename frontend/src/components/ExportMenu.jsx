import { useState } from 'react'
import api from '@/api/client'
import { ErrorNotice, Icon, Seg } from '@/components/ui'
import { saveBlob } from '@/lib/format'
import { PACKAGES } from '@/lib/terms'

// 검토 화면 [내보내기 ▾]에서 여는 작은 창. 꾸러미 3종 × 형식 3종
export default function ExportMenu({ batchId, close }) {
  const [pkg, setPkg] = useState('report')
  const [format, setFormat] = useState('xlsx')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)

  const run = async () => {
    setBusy(true); setError(null)
    try {
      const { data } = await api.get(`/batches/${batchId}/export`, { params: { package: pkg, format }, responseType: 'blob' })
      saveBlob(data, `${pkg}.${format === 'csv' ? 'zip' : format}`)
      close()
    } catch (e) { setError(e) } finally { setBusy(false) }
  }

  return (
    <>
      <div className="dim" style={{ background: 'transparent' }} onClick={close} />
      <div className="pop" style={{ top: 56, right: 104 }} role="dialog" aria-label="내보내기">
        <div style={{ padding: '12px 16px 8px', fontSize: 12, fontWeight: 600, color: 'var(--muted)' }}>꾸러미</div>
        {PACKAGES.map((p) => (
          <div key={p.key} className={`opt${pkg === p.key ? ' on' : ''}`} onClick={() => setPkg(p.key)} role="radio" aria-checked={pkg === p.key}>
            <span className={`rd${pkg === p.key ? ' on' : ''}`} />
            <div><b className="sm">{p.label}</b><div className="sm muted">{p.note}</div></div>
          </div>
        ))}
        <div style={{ padding: '12px 16px' }}>
          <div style={{ fontSize: 12, fontWeight: 600, color: 'var(--muted)', marginBottom: 8 }}>형식</div>
          <Seg items={[{ key: 'xlsx', label: '엑셀 (.xlsx)' }, { key: 'csv', label: 'CSV (.zip)' }, { key: 'json', label: 'JSON' }]} value={format} onChange={setFormat} />
        </div>
        {error && <div style={{ padding: '0 16px 12px' }}><ErrorNotice error={error} /></div>}
        <div className="pf" style={{ justifyContent: 'flex-end', gap: 8 }}>
          <button type="button" className="btn ghost sm" onClick={close}>취소</button>
          <button type="button" className="btn pri sm" disabled={busy} onClick={run}><Icon name="download" size={14} />{busy ? '만드는 중…' : '내보내기'}</button>
        </div>
      </div>
    </>
  )
}
