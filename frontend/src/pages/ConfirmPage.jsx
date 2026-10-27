import { useState } from 'react'
import { useParams } from 'react-router'
import api from '@/api/client'
import MockNotice from '@/components/MockNotice'
import LineModal from '@/components/LineModal'
import { useProcessor } from '@/lib/processorContext'
import { ErrorLine, Heading } from '@/components/PageChrome'
import useBatchData from '@/lib/useBatchData'
import { asLines } from '@/lib/format'
import { labels } from '@/lib/status'
import { RULES, term } from '@/lib/terms'

// 받는 사람마다 필요한 내용이 달라 묶음을 나눈다 (공시 담당자 / 제3자 검증인 / 구매·공급사 관리)
const packages = [
  ['report', '공시 보고용', '카테고리 합계, 필수 보고 항목, 데이터 품질 등급표와 설명문 초안'],
  ['verifier', '검증 대응용', '행별 계산 내역, 계수 출처, 판단 이력, 점검 결과, 재계산용 입력값'],
  ['next', '공급사 데이터 요청용', '데이터를 요청할 공급사 목록, 아직 남은 행, 행별 개선 방법'],
]
const formats = [
  ['xlsx', 'Excel'],
  ['csv', 'CSV (zip)'],
  ['json', 'JSON'],
]

export default function ConfirmPage() {
  const { id } = useParams()
  const [selected, setSelected] = useState(null)
  const { user } = useProcessor()
  const {
    data,
    batch,
    blockers,
    confirmation,
    error,
    setError,
    refresh,
  } = useBatchData(id, 'confirm')
  const lines = asLines(data)
  const confirmed = data?.confirmed || confirmation?.confirmed
  const blocked = Object.values(blockers?.counts || {}).some(Boolean)
    || Boolean(blockers?.unresolved_errors?.length)
    || !user.trim()

  async function confirm() {
    try {
      await api.post(`/batches/${id}/confirm`, { user })
      await refresh()
    } catch (requestError) {
      setError(requestError)
    }
  }

  return (
    <>
      <Heading title="확정 · 내보내기" batch={batch} confirmed={confirmed} />
      <MockNotice path={`/batches/${id}/blockers`} />
      <ErrorLine error={error} />
      {blockers && (
        <>
          <BlockersCard
            blockers={blockers}
            lines={lines}
            blocked={blocked}
            confirmation={confirmation}
            onOpen={setSelected}
            onConfirm={confirm}
          />
          <ExportCard batchId={id} />
        </>
      )}
      {selected && (
        <LineModal
          line={selected}
          batchId={id}
          close={() => setSelected(null)}
          refresh={refresh}
        />
      )}
    </>
  )
}

function BlockersCard({ blockers, lines, blocked, confirmation, onOpen, onConfirm }) {
  return (
    <section className="u7-card pad">
      <h2>확정 전에 남은 일</h2>
      <div className="stat-row">
        {Object.entries(blockers.counts || {}).filter(([, count]) => count).map(([status, count]) => (
          <span key={status} className="chip wait">
            {labels[status] || status} <b className="num">{count}</b>
          </span>
        ))}
      </div>
      {blockers.unresolved_errors?.map((item) => (
        <BlockerRow
          key={`${item.line_id}-${item.rule_id}`}
          item={item}
          lines={lines}
          onOpen={onOpen}
        />
      ))}
      <button className="btn pri" disabled={blocked} onClick={onConfirm}>
        카테고리 확정
      </button>
      {blocked && <p className="hint">위 항목을 모두 처리하고 처리자 이름을 넣으면 확정할 수 있습니다.</p>}
      {confirmation?.confirmed && (
        <p className="chip ok">
          확정됨 · 변경된 행 {confirmation.changed_line_ids?.length || 0}
        </p>
      )}
    </section>
  )
}

function BlockerRow({ item, lines, onOpen }) {
  const line = lines.find((entry) => entry.id === item.line_id)
  return (
    <p>
      <button className="text-btn" onClick={() => line && onOpen(line)}>
        {line?.item_name ?? `행 ${item.line_id}`} · {term(RULES, item.rule_id)} (예외 승인 또는 수정 필요)
      </button>
    </p>
  )
}

function ExportCard({ batchId }) {
  const [name, setName] = useState(packages[0][0])
  const [format, setFormat] = useState(formats[0][0])
  const detail = packages.find(([key]) => key === name)[2]
  const href = `/api/batches/${batchId}/export?package=${name}&format=${format}`
  return (
    <section className="u7-card pad">
      <h2>내보내기</h2>
      <div className="export-row">
        <label className="lb">
          용도
          <select className="inp" value={name} onChange={(e) => setName(e.target.value)}>
            {packages.map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select>
        </label>
        <label className="lb">
          형식
          <select className="inp" value={format} onChange={(e) => setFormat(e.target.value)}>
            {formats.map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select>
        </label>
        <a className="btn pri" href={href} target="_blank" rel="noreferrer">내려받기</a>
      </div>
      <p className="hint">{detail}</p>
    </section>
  )
}
