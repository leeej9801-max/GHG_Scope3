import { useMemo, useState } from 'react'
import { Link, useParams } from 'react-router'
import MockNotice from '@/components/MockNotice'
import LineModal from '@/components/LineModal'
import { ErrorLine, Heading } from '@/components/PageChrome'
import useBatchData from '@/lib/useBatchData'
import { asLines } from '@/lib/format'
import { RULES, SEVERITY, term } from '@/lib/terms'

export default function ChecksPage() {
  const { id } = useParams()
  const [selected, setSelected] = useState(null)
  const { data, batch, error, refresh } = useBatchData(id, 'checks')
  const lines = asLines(data)
  const groups = useMemo(() => groupFindings(lines), [lines])

  return (
    <>
      <Heading title="점검" batch={batch} confirmed={data?.confirmed}>
        <div className="head-actions">
          <Link className="btn" to={`/scope3/batches/${id}/review`}>검토로 이동</Link>
          <Link className="btn" to={`/scope3/batches/${id}/confirm`}>확정·내보내기</Link>
        </div>
      </Heading>
      <MockNotice path={`/batches/${id}/lines`} />
      <ErrorLine error={error} />
      <FindingsTable groups={groups} openLine={setSelected} />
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

function groupFindings(lines) {
  const groups = new Map()
  lines.forEach((line) => {
    const findings = line.findings || []
    findings.forEach((finding) => {
      const key = finding.rule_id || 'unknown'
      const group = groups.get(key) || {
        rule: key,
        severity: finding.severity,
        message: finding.message,
        rows: [],
      }
      group.rows.push(line)
      groups.set(key, group)
    })
  })
  return [...groups.values()]
}

function FindingsTable({ groups, openLine }) {
  return (
    <section className="u7-card table-scroll">
      <table className="data-table">
        <thead>
          <tr>
            <th>점검 항목</th>
            <th>수준</th>
            <th>설명</th>
            <th className="r">행 수</th>
            <th>해당 품목</th>
          </tr>
        </thead>
        <tbody>
          {groups.map((group) => (
            <tr key={group.rule}>
              <td>{term(RULES, group.rule)}</td>
              <td>
                <span className={`chip ${group.severity === 'error' ? 'bad' : 'wait'}`}>
                  {term(SEVERITY, group.severity)}
                </span>
              </td>
              <td>{group.message}</td>
              <td className="r num">{group.rows.length}</td>
              <td>
                {group.rows.map((line) => (
                  <button
                    key={line.id}
                    className="text-btn"
                    onClick={() => openLine(line)}
                  >
                    {line.item_name}
                  </button>
                ))}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  )
}
