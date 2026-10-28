import { BrowserRouter, Navigate, Route, Routes } from 'react-router'
import Shell from '@/components/Shell'
import { AppProvider } from '@/lib/AppContext'
import { useApp } from '@/lib/useApp'
import UploadPage from '@/pages/UploadPage'
import ReviewPage from '@/pages/ReviewPage'
import SupplierPage from '@/pages/SupplierPage'
import EvaluationPage from '@/pages/EvaluationPage'

function Home() {
  const { batch, loaded } = useApp()
  if (!loaded) return null
  return <Navigate to={batch ? '/review' : '/upload'} replace />
}

export default function App() {
  return (
    <AppProvider>
      <BrowserRouter>
        <Routes>
          <Route element={<Shell />}>
            <Route path="/" element={<Home />} />
            <Route path="/upload" element={<UploadPage />} />
            <Route path="/review" element={<ReviewPage />} />
            <Route path="/suppliers" element={<SupplierPage />} />
            <Route path="/evaluation" element={<EvaluationPage />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </AppProvider>
  )
}
