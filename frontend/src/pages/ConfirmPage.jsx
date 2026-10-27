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

const packages = [
  ['report', '보고용'],
  ['verifier', '검증기관용'],
  ['next', '다음 공정용'],
]
const formats = [
  ['xlsx', 'Excel'],
  ['csv', 'CSV'],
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
      <h2>확정 차단 항목</h2>
      <div className="stat-row">
        {Object.entries(blockers.counts || {}).map(([status, count]) => (
          <span key={status}>
            {labels[status] || status}: <b className="num">{count}</b>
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
        행 {item.line_id} · {item.rule_id} 미해결 오류
      </button>
    </p>
  )
}

function ExportCard({ batchId }) {
  return (
    <section className="u7-card pad">
      <h2>내보내기</h2>
      <div className="export-grid">
        {packages.flatMap(([name, label]) => formats.map(([format, formatLabel]) => (
          <ExportLink
            key={`${name}-${format}`}
            batchId={batchId}
            name={name}
            label={label}
            format={format}
            formatLabel={formatLabel}
          />
        )))}
      </div>
    </section>
  )
}

function ExportLink({ batchId, name, label, format, formatLabel }) {
  const href = `/api/batches/${batchId}/export?package=${name}&format=${format}`
  return (
    <a className="btn" href={href} target="_blank" rel="noreferrer">
      {label} · {formatLabel}
    </a>
  )
}
