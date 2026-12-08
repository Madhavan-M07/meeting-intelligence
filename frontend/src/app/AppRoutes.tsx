import { Route, Routes } from 'react-router'

import { AppShell } from './AppShell'
import { AskPage } from './pages/AskPage'
import { DashboardPage } from './pages/DashboardPage'
import { MeetingPage } from './pages/MeetingPage'
import { MeetingsPage } from './pages/MeetingsPage'
import { MemoryPage } from './pages/MemoryPage'
import { NotFoundPage } from './pages/NotFoundPage'

/** Dashboard (one meeting at a time), Meetings (all), Ask AI (across meetings), Memory, and one
 * meeting's transcript page. */
export function AppRoutes() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<DashboardPage />} />
        <Route path="ask" element={<AskPage />} />
        <Route path="memory" element={<MemoryPage />} />
        <Route path="meetings" element={<MeetingsPage />} />
        <Route path="meetings/:meetingId" element={<MeetingPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  )
}
