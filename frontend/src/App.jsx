import { BrowserRouter, Navigate, Route, Routes } from 'react-router'
import Shell from '@/components/Shell'
import BatchListPage from '@/pages/BatchListPage'
import UploadPage from '@/pages/UploadPage'
import ReviewPage from '@/pages/ReviewPage'
import ChecksPage from '@/pages/ChecksPage'
import ConfirmPage from '@/pages/ConfirmPage'
import EvaluationPage from '@/pages/EvaluationPage'

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Navigate to="/scope3" replace />} />
        <Route path="/scope3" element={<Shell><BatchListPage /></Shell>} />
        <Route path="/scope3/upload" element={<Shell><UploadPage /></Shell>} />
        <Route path="/scope3/batches/:id/review" element={<Shell><ReviewPage /></Shell>} />
        <Route path="/scope3/batches/:id/checks" element={<Shell><ChecksPage /></Shell>} />
        <Route path="/scope3/batches/:id/confirm" element={<Shell><ConfirmPage /></Shell>} />
        <Route path="/scope3/evaluation" element={<Shell><EvaluationPage /></Shell>} />
        <Route path="*" element={<Navigate to="/scope3" replace />} />
      </Routes>
    </BrowserRouter>
  )
}
