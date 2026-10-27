import { useMemo, useState } from 'react'
import { Link, useParams } from 'react-router'
import MockNotice from '@/components/MockNotice'
import LineModal from '@/components/LineModal'
import { ErrorLine, Heading } from '@/components/PageChrome'
import useBatchData from '@/lib/useBatchData'
import { asLines, calcOf, kg, tonnes } from '@/lib/format'
import { labels, statuses } from '@/lib/status'

export default function ReviewPage() {
  const { id } = useParams()
  const [filter, setFilter] = useState('all')
  const [selected, setSelected] = useState(null)
  const { data, batch, error, refresh } = useBatchData(id, 'review')
  const lines = asLines(data)
  const counts = useMemo(() => countLines(lines), [lines])
  const filtered = filter === 'all' ? lines : lines.filter((line) => line.status === filter)

  return (
    <>
      <Heading title="검토" batch={batch} confirmed={data?.confirmed}>
        <ReviewLinks id={id} />
      </Heading>
      <MockNotice path={`/batches/${id}/lines`} />
      <ErrorLine error={error} />
      <StatusFilters filter={filter} setFilter={setFilter} counts={counts} total={lines.length} />
      <ReviewTable lines={filtered} openLine={setSelected} />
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

function countLines(lines) {
  return Object.fromEntries(
    statuses.slice(1).map(([status]) => [
      status,
      lines.filter((line) => line.status === status).length,
    ]),
  )
}

function ReviewLinks({ id }) {
  return (
    <div className="head-actions">
      <Link className="btn" to={`/scope3/batches/${id}/checks`}>점검 보기</Link>
      <Link className="btn" to={`/scope3/batches/${id}/confirm`}>확정·내보내기</Link>
    </div>
  )
}

function StatusFilters({ filter, setFilter, counts, total }) {
  return (
    <div className="filters" role="group" aria-label="상태 필터">
      {statuses.map(([status, label]) => (
        <button
          key={status}
          aria-pressed={filter === status}
          onClick={() => setFilter(status)}
        >
          {label}<b>{status === 'all' ? total : counts[status]}</b>
        </button>
      ))}
    </div>
  )
}

function ReviewTable({ lines, openLine }) {
  return (
    <section className="u7-card table-scroll">
      <table className="data-table">
        <thead>
          <tr>
            <th>행</th>
            <th>품목</th>
            <th>공급사</th>
            <th>상태</th>
            <th className="r">수량</th>
            <th className="r">kgCO2e / tCO2e</th>
          </tr>
        </thead>
        <tbody>
          {lines.map((line) => (
            <ReviewRow key={line.id} line={line} onOpen={openLine} />
          ))}
        </tbody>
      </table>
    </section>
  )
}

function ReviewRow({ line, onOpen }) {
  const calculation = calcOf(line)
  return (
    <tr
      tabIndex="0"
      onClick={() => onOpen(line)}
      onKeyDown={(event) => {
        if (event.key === 'Enter') onOpen(line)
      }}
    >
      <td>{line.line_ref}</td>
      <td>{line.item_name}</td>
      <td>{line.supplier || '—'}</td>
      <td><StatusChip status={line.status} /></td>
      <td className="r num">{kg(line.quantity)} {line.unit}</td>
      <td className="r num">
        {kg(calculation?.kgco2e)} / {tonnes(calculation?.kgco2e)}
      </td>
    </tr>
  )
}

function StatusChip({ status }) {
  const className = status === 'reviewed'
    ? 'ok'
    : status === 'excluded_error' ? 'bad' : 'wait'
  return <span className={`chip ${className}`}>{labels[status] || status}</span>
}
