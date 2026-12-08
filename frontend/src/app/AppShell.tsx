import { type FormEvent, useEffect, useState } from 'react'
import {
  Link,
  NavLink,
  Outlet,
  useLocation,
  useMatch,
  useNavigate,
  useSearchParams,
} from 'react-router'

import { Button } from '../components/Button'
import { ErrorBoundary } from '../components/ErrorBoundary'
import { Icon, type IconName } from '../components/Icon'
import { StatusBadge } from '../features/meetings/StatusBadge'
import { useRecentMeetings } from '../features/meetings/queries'
import { BackendStatus } from './BackendStatus'
import { ThemeToggle } from './ThemeToggle'
import './AppShell.css'

const SIDEBAR_STORAGE_KEY = 'sidebar'
const RECENT_MEETINGS = 5

const NAV: { to: string; label: string; icon: IconName }[] = [
  { to: '/', label: 'Dashboard', icon: 'dashboard' },
  { to: '/meetings', label: 'Meetings', icon: 'meetings' },
  { to: '/ask', label: 'Ask AI', icon: 'chat' },
  { to: '/memory', label: 'Memory', icon: 'memory' },
]

function readCollapsed(): boolean {
  try {
    return localStorage.getItem(SIDEBAR_STORAGE_KEY) === 'collapsed'
  } catch {
    return false
  }
}

/** Sidebar + top bar around every page. The sidebar collapses on desktop and slides in on mobile. */
export function AppShell() {
  const [collapsed, setCollapsed] = useState(readCollapsed)
  const [mobileOpen, setMobileOpen] = useState(false)
  const location = useLocation()

  useEffect(() => {
    if (!mobileOpen) return
    const onKey = (event: KeyboardEvent) => event.key === 'Escape' && setMobileOpen(false)
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [mobileOpen])

  function toggleCollapsed() {
    const next = !collapsed
    setCollapsed(next)
    try {
      localStorage.setItem(SIDEBAR_STORAGE_KEY, next ? 'collapsed' : 'expanded')
    } catch {
      // Storage can be unavailable (private mode); the choice then lasts for this visit.
    }
  }

  const classes = ['shell', collapsed && 'shell--collapsed', mobileOpen && 'shell--drawer-open']
    .filter(Boolean)
    .join(' ')

  return (
    <div className={classes}>
      {/* Following any link in the drawer closes it (mobile). */}
      <aside
        className="sidebar"
        id="sidebar"
        aria-label="Sidebar"
        onClick={(event) => {
          if ((event.target as Element).closest('a')) setMobileOpen(false)
        }}
      >
        <div className="sidebar__top">
          <Link to="/" className="sidebar__brand" title="Meeting Intelligence">
            <span className="sidebar__logo">
              <Icon name="logo" size={18} />
            </span>
            <span className="sidebar__label">Meeting Intelligence</span>
          </Link>
          <Button
            variant="ghost"
            iconOnly
            icon="close"
            className="sidebar__close"
            aria-label="Close menu"
            onClick={() => setMobileOpen(false)}
          />
        </div>

        <nav aria-label="Main" className="sidebar__nav">
          {NAV.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              // Meetings stays highlighted on a meeting's own page.
              end={item.to !== '/meetings'}
              className="sidebar__link"
              title={collapsed ? item.label : undefined}
            >
              <Icon name={item.icon} />
              <span className="sidebar__label">{item.label}</span>
            </NavLink>
          ))}
        </nav>

        <RecentMeetings />

        <div className="sidebar__footer">
          <div className="sidebar__status">
            <BackendStatus />
          </div>
          <button
            type="button"
            className="sidebar__collapse"
            onClick={toggleCollapsed}
            aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            aria-expanded={!collapsed}
            aria-controls="sidebar"
            title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          >
            <Icon name={collapsed ? 'expand' : 'collapse'} />
            <span className="sidebar__label">Collapse</span>
          </button>
        </div>
      </aside>

      <div className="shell__scrim" aria-hidden="true" onClick={() => setMobileOpen(false)} />

      <div className="shell__main">
        <header className="topbar">
          <Button
            variant="ghost"
            iconOnly
            icon="menu"
            className="topbar__menu"
            aria-label="Open menu"
            aria-expanded={mobileOpen}
            aria-controls="sidebar"
            onClick={() => setMobileOpen(true)}
          />
          <BackLink />
          <MeetingSearch />
          <ThemeToggle />
        </header>
        <main className="shell__content">
          <ErrorBoundary key={location.pathname}>
            <Outlet />
          </ErrorBoundary>
        </main>
      </div>
    </div>
  )
}

function RecentMeetings() {
  const recent = useRecentMeetings(RECENT_MEETINGS)
  if (!recent.data?.length) return null
  return (
    <div className="sidebar__recent">
      <p className="sidebar__section">Recent meetings</p>
      <ul>
        {recent.data.map((meeting) => (
          <li key={meeting.id}>
            <Link
              to={`/?m=${meeting.id}`}
              className="sidebar__meeting"
              title={`Chat about ${meeting.title} on the dashboard`}
            >
              <span className="sidebar__meeting-title">{meeting.title}</span>
              {meeting.status !== 'ready' && <StatusBadge status={meeting.status} />}
            </Link>
          </li>
        ))}
      </ul>
    </div>
  )
}

function BackLink() {
  const onMeetingPage = useMatch('/meetings/:meetingId')
  if (!onMeetingPage) {
    return <span className="topbar__spacer" />
  }
  return (
    <Link to="/meetings" className="topbar__back">
      <Icon name="back" />
      <span>Back to meetings</span>
    </Link>
  )
}

/** Searches meeting titles on the Meetings page (`/meetings?q=...`), so it survives reloads. */
function MeetingSearch() {
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const [query, setQuery] = useState(params.get('q') ?? '')

  function submit(event: FormEvent) {
    event.preventDefault()
    const trimmed = query.trim()
    navigate(trimmed ? `/meetings?q=${encodeURIComponent(trimmed)}` : '/meetings')
  }

  return (
    <form role="search" className="topbar__search" onSubmit={submit}>
      <Icon name="search" />
      <label htmlFor="meeting-search" className="visually-hidden">
        Search meetings
      </label>
      <input
        id="meeting-search"
        type="search"
        placeholder="Search meetings…"
        value={query}
        onChange={(event) => setQuery(event.target.value)}
      />
    </form>
  )
}
