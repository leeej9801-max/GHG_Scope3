import { useRef, useState } from 'react'
import api from '@/api/client'
import { ErrorNotice, Icon, Modal, Notice, Panel } from '@/components/ui'
import { errText, num, saveBlob } from '@/lib/format'

const DATA_CHIPS = [['협력사 번호', true], ['협력사명'], ['협력사 품번'], ['품목명'], ['제품 배출량 (kg CO2e)'], ['제품 배출량 단위'],
  ['직접 배출량 (t CO2e)'], ['간접 배출량 (t CO2e)'], ['매출'], ['매출 통화'], ['자료 연도'], ['못 채운 칸의 사유']]
const MATERIAL_CHIPS = [['협력사 번호', true], ['협력사 품번 또는 품목명', true], ['구분'], ['소재·항목명'], ['제품 1단위당 투입량'],
  ['투입량 단위'], ['제품 단위'], ['소재 배출계수'], ['계수 단위'], ['계수 출처']]

// 협력사 자료 올리기. 미리보기 없이 양식 받기와 처리 현황만 둔다
export default function SupplierUploadModal({ reportYear, onDone, close }) {
  const [file, setFile] = useState(null)
  const [stage, setStage] = useState('idle') // idle | busy | done | error
  const [result, setResult] = useState(null)
  const [error, setError] = useState(null)
  const [over, setOver] = useState(false)
  const input = useRef(null)

  const upload = async () => {
    setStage('busy'); setError(null)
    try {
      const form = new FormData()
      form.append('file', file); form.append('report_year', String(reportYear))
      const { data } = await api.post('/supplier-data/upload', form)
      setResult(data)
      for (const batchId of data.batch_ids) await api.post(`/batches/${batchId}/run`)
      await onDone(); setStage('done')
    } catch (e) { setError(e); setStage('error') }
  }
  const template = async () => {
    try { saveBlob((await api.get('/supplier-data/template', { params: { format: 'xlsx' }, responseType: 'blob' })).data, 'supplier-template.xlsx') } catch (e) { setError(e) }
  }

  const added = result?.added
  const errs = result?.errors ?? []
  const rowsRead = added ? added.product + added.company : 0
  const steps = [
    { title: '파일 읽기', done: !!file, text: file ? file.name : '파일을 고르세요' },
    { title: '칸 확인', done: stage === 'done', bad: errs.length > 0 || stage === 'error',
      text: stage === 'error' ? errText(error) : added ? (errs.length ? `${errs.length}행 오류 · 나머지는 저장됨` : '모두 통과') : '대기' },
    { title: '자동 연결', done: stage === 'done', text: added ? `자료 ${num(rowsRead)}건 · 투입 소재 ${num(added.material)}행 · 연결이 바뀐 구매 행 ${num(result.changed_line_ids.length)}개` : '대기' },
  ]
  const done = steps.filter((s) => s.done).length

  return (
    <Modal title="협력사 자료 올리기" sub="낼 수 있는 칸만 채우고, 못 채운 칸은 사유를 적어 주세요." onClose={close}
      footer={<>
        <button type="button" className="btn ghost lg" onClick={close}>닫기</button>
        {stage === 'done'
          ? <button type="button" className="btn lg pri" onClick={close}>확인</button>
          : <button type="button" className={`btn lg ${file && stage !== 'busy' ? 'pri' : 'off'}`} disabled={!file || stage === 'busy'} onClick={upload}><Icon name="upload" />{stage === 'busy' ? '올리는 중…' : '올리기'}</button>}
      </>}>
      {errs.length > 0 && (
        <Notice tone="dan"><b>{errs.slice(0, 3).map((e) => `${e.sheet} ${e.row}번째 행: ${e.reason}`).join(' / ')}</b>{errs.length > 3 && ` 외 ${errs.length - 3}건`} 나머지 행은 저장되었습니다.</Notice>
      )}
      <div className={`drop${over ? ' over' : ''}`} onDragOver={(e) => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); setFile(e.dataTransfer.files[0] ?? null); setStage('idle'); setResult(null) }}>
        {file ? (
          <div className="row" style={{ padding: '12px 16px', background: 'var(--surface)' }}>
            <Icon name="file" size={20} /><div style={{ flex: 1, minWidth: 0 }}><b>{file.name}</b><div className="sm muted">{(file.size / 1024).toFixed(0)}KB</div></div>
            <button type="button" className="btn sm" onClick={() => input.current?.click()}><Icon name="upload" size={14} />다른 파일로 바꾸기</button>
          </div>
        ) : (
          <div className="drop-empty" style={{ padding: 20 }}><span className="sm">엑셀·CSV 파일을 끌어 놓으세요 · xlsx · csv · 최대 5MB</span>
            <button type="button" className="btn" onClick={() => input.current?.click()}>파일 고르기</button></div>
        )}
        <input ref={input} type="file" accept=".csv,.xlsx" hidden onChange={(e) => { setFile(e.target.files[0] ?? null); setStage('idle'); setResult(null); e.target.value = '' }} />
      </div>
      <div className="row" style={{ flexWrap: 'wrap', gap: 6 }}>
        <div className="sm" style={{ width: '100%', fontWeight: 600 }}>'자료' 시트 <span className="muted" style={{ fontWeight: 400 }}>· {DATA_CHIPS.length}칸 · CSV는 이 시트만 받습니다</span></div>
        {DATA_CHIPS.map(([n, req]) => <span key={n} className="chip">{n}{req && <em>필수</em>}</span>)}
        <div className="sm" style={{ width: '100%', fontWeight: 600, marginTop: 6 }}>'투입 소재' 시트 <span className="muted" style={{ fontWeight: 400 }}>· {MATERIAL_CHIPS.length}칸 · 제품 1단위를 만드는 데 들어간 소재와 기타 상류</span></div>
        {MATERIAL_CHIPS.map(([n, req]) => <span key={n} className="chip">{n}{req && <em>필수</em>}</span>)}
      </div>
      <div className="row" style={{ gap: 16, alignItems: 'stretch' }}>
        <Panel title="양식 내려받기">
          <div style={{ padding: '0 16px' }}>
            <div className="dl">
              <span className="ic"><Icon name="file" size={18} /></span>
              <div style={{ flex: 1 }}><b className="sm">빈 양식</b><div className="cap12 muted">시트 2장 · 자료, 투입 소재</div></div>
              <button type="button" className="btn sm" onClick={template}><Icon name="download" size={14} />받기</button>
            </div>
          </div>
          <div className="pf"><span>양식 한 파일에 시트 2장</span></div>
        </Panel>
        <Panel title="처리 현황" meta={<span className="sm muted" style={{ marginLeft: 'auto' }}>{stage === 'done' ? '완료' : `${Math.round((done / steps.length) * 100)}%`}</span>}>
          <div className="pb" style={{ gap: 12 }}>
            <div className="prog"><i style={{ width: `${(done / steps.length) * 100}%`, background: errs.length ? 'var(--danger)' : undefined }} /></div>
            <div className="rail">{steps.map((s) => (
              <div key={s.title} className={`rs${s.bad ? ' bad' : s.done ? ' done' : ''}`}>
                <span className="dot">{s.bad ? <Icon name="x" size={12} /> : s.done && <Icon name="check" size={12} />}</span>
                <div><b className="sm">{s.title}</b><div className="sm muted">{s.text}</div></div>
              </div>))}</div>
          </div>
        </Panel>
      </div>
      <ErrorNotice error={stage === 'error' ? null : error} />
    </Modal>
  )
}
