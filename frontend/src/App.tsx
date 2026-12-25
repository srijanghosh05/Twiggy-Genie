import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { AuthProvider } from './auth/AuthContext'
import { RequireAuth } from './auth/RequireAuth'
import { ToastProvider } from './components/ui/Toast'
import { paths, patterns } from './lib/routes'
import { GeniePage } from './pages/GeniePage'
import { LoginPage } from './pages/LoginPage'
import { OrderDetailPage } from './pages/OrderDetailPage'
import { OrdersPage } from './pages/OrdersPage'
import { ProfilePage } from './pages/ProfilePage'
import { SignupPage } from './pages/SignupPage'

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/signup" element={<SignupPage />} />
      {/* One element for both paths, so starting a chat (/ -> /c/:id) doesn't remount it mid-stream. */}
      <Route element={<RequireAuth><GeniePage /></RequireAuth>}>
        <Route path="/" element={null} />
        <Route path={patterns.chat} element={null} />
      </Route>
      {/* Not /orders: that prefix belongs to the API (see lib/routes.ts). */}
      <Route path={paths.orders} element={<RequireAuth><OrdersPage /></RequireAuth>} />
      <Route path={patterns.order} element={<RequireAuth><OrderDetailPage /></RequireAuth>} />
      <Route path="/profile" element={<RequireAuth><ProfilePage /></RequireAuth>} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}

export default function App() {
  return (
    <BrowserRouter>
      <ToastProvider>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </ToastProvider>
    </BrowserRouter>
  )
}
