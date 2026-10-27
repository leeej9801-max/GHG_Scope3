import { BrowserRouter, Routes, Route, Navigate } from 'react-router'

const App = () => (
  <BrowserRouter>
    <Routes>
      <Route path="/" element={<Navigate to="/scope3" replace />} />
      <Route path="/scope3" element={<main className="main"><h1>GHG Scope 3</h1></main>} />
    </Routes>
  </BrowserRouter>
)

export default App
