import { NavLink, Outlet } from 'react-router'
import { Icon } from '@/components/ui'
import { isMock } from '@/api/client'
import { useApp } from '@/lib/useApp'

const NAV = [
  { to: '/upload', icon: 'upload', label: '구매 내역', group: '작업' },
  { to: '/review', icon: 'table', label: '검토', badge: true },
  { to: '/suppliers', icon: 'building', label: '협력사 자료' },
  { to: '/evaluation', icon: 'flask', label: '실험 결과', group: '확인' },
]

export default function Shell() {
  const { batch, user, setUser, toast } = useApp()
  const todo = batch ? (batch.status_counts?.needs_form ?? 0) + (batch.status_counts?.needs_naics ?? 0) : 0
  return (
    <div className="app">
      <aside className="side">
        <div className="brand"><span className="mark"><Icon name="check" size={14} /></span>탄소 산정</div>
        {NAV.map((n) => (
          <div key={n.to} style={{ display: 'contents' }}>
            {n.group && <div className="grp">{n.group}</div>}
            <NavLink to={n.to} className={({ isActive }) => `nav${isActive ? ' on' : ''}`}>
              <Icon name={n.icon} size={20} />{n.label}
              {n.badge && todo > 0 && <span className="n">{todo}</span>}
            </NavLink>
          </div>
        ))}
        <div className="foot">
          {batch ? <><b>{batch.report_year}년 · {batch.source_name}</b><span>구매 배치 · Cat.1·2·4·5·6 지원</span></> : <b>구매 내역을 올려 주세요</b>}
          <label className="input">
            <input value={user} onChange={(e) => setUser(e.target.value)} placeholder="담당자 이름" aria-label="담당자 이름" />
          </label>
        </div>
      </aside>
      <main className="main">
        {isMock('/batches') && <div className="mock"><Icon name="warn" size={14} />예시 데이터입니다. 서버에 연결되어 있지 않습니다.</div>}
        <Outlet />
      </main>
      {toast && <div className="toast" role="status">{toast}</div>}
    </div>
  )
}

export function Toolbar({ title, sub, children }) {
  return (
    <div className="tb">
      <h1>{title}</h1>
      {sub && <span className="sub">{sub}</span>}
      <div className="act">{children}</div>
    </div>
  )
}
