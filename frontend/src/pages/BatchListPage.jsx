import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import api from '@/api/client'
import MockNotice from '@/components/MockNotice'
import { ErrorLine, Heading } from '@/components/PageChrome'
import { labels } from '@/lib/status'

export default function BatchListPage() {
  const [batches, setBatches] = useState([])
  const [error, setError] = useState(null)

  useEffect(() => {
    api.get('/batches').then((response) => setBatches(response.data)).catch(setError)
  }, [])

  return (
    <>
      <Heading title="배치 목록">
        <Link className="btn pri" to="/scope3/upload">파일 업로드</Link>
      </Heading>
      <ErrorLine error={error} />
      <MockNotice path="/batches" />
      <section className="u7-card table-scroll">
        <table className="data-table">
          <thead>
            <tr>
              <th>배치</th>
              <th>원본 파일</th>
              <th>보고 연도</th>
              <th>행 수</th>
              <th>상태별 행 수</th>
              <th>확정</th>
            </tr>
          </thead>
          <tbody>
            {batches.map((batch) => (
              <tr key={batch.id}>
                <td>
                  <Link to={`/scope3/batches/${batch.id}/review`}>
                    #{batch.id} · {batch.category}
                  </Link>
                </td>
                <td>{batch.source_name}</td>
                <td className="num">{batch.report_year}</td>
                <td className="num">{batch.line_count}</td>
                <td>{statusSummary(batch.status_counts)}</td>
                <td>{batch.confirmed ? '확정' : '미확정'}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {!batches.length && !error && <p className="empty">등록된 배치가 없습니다.</p>}
      </section>
    </>
  )
}

function statusSummary(counts = {}) {
  return Object.entries(counts)
    .map(([status, count]) => `${labels[status] || status} ${count}`)
    .join(' · ')
}
