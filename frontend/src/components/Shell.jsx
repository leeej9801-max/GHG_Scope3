import { useState } from 'react'
import { Link, useLocation, useParams } from 'react-router'
import { ProcessorContext } from '@/lib/processorContext'

export default function Shell({ children }) {
  const { pathname } = useLocation()
  const { id: routeId } = useParams()
  const id = routeId || pathname.match(/\/batches\/(\d+)/)?.[1]
  const [user, setUser] = useState(() => {
    try {
      return localStorage.getItem('scope3-user') || ''
    } catch {
      return ''
    }
  })
  const links = [
    ['목록', '/scope3'],
    ['업로드', '/scope3/upload'],
    ['검토', id ? `/scope3/batches/${id}/review` : null],
    ['점검', id ? `/scope3/batches/${id}/checks` : null],
    ['확정·내보내기', id ? `/scope3/batches/${id}/confirm` : null],
    ['성능', '/scope3/evaluation'],
  ]

  function setName(value) {
    setUser(value)
    try {
      localStorage.setItem('scope3-user', value)
    } catch {
      // Storage can be disabled by the browser.
    }
  }

  return (
    <ProcessorContext.Provider value={{ user, setName }}>
      <header className="topbar">
        <div className="topbar-in">
          <Link className="logo" to="/scope3">Scope 3</Link>
          <nav className="topnav">
            {links.map(([name, href]) => (
              href ? (
                <Link key={name} className={pathname === href ? 'active' : ''} to={href}>
                  {name}
                </Link>
              ) : (
                <span key={name} aria-disabled="true" title="배치를 먼저 선택하세요">
                  {name}
                </span>
              )
            ))}
          </nav>
          <label className="processor">
            처리자 이름
            <input
              aria-label="처리자 이름"
              value={user}
              onChange={(event) => setName(event.target.value)}
              placeholder="이름"
            />
          </label>
        </div>
      </header>
      <main className="main">{children}</main>
    </ProcessorContext.Provider>
  )
}
