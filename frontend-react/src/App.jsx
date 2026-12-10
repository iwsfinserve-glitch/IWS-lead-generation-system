import { useState } from 'react';
import { BrowserRouter, Routes, Route, Navigate, Outlet, useLocation } from 'react-router-dom';
import { Toaster } from 'react-hot-toast';
import { AuthProvider } from './context/AuthContext';
import ProtectedRoute from './components/layout/ProtectedRoute';
import Sidebar from './components/layout/Sidebar';
import Navbar from './components/layout/Navbar';

import LoginPage        from './pages/LoginPage';
import DashboardPage    from './pages/DashboardPage';
import AllLeadsPage     from './pages/AllLeadsPage';
import LeadDetailsPage  from './pages/LeadDetailsPage';
import AppointmentsPage from './pages/AppointmentsPage';
import TasksPage        from './pages/TasksPage';
import EmailLeadsPage   from './pages/EmailLeadsPage';
import ReportsPage      from './pages/ReportsPage';
import UserDetailsPage  from './pages/UserDetailsPage';
import UsersPage        from './pages/UsersPage';
import MyTeamPage       from './pages/MyTeamPage';
import TeamMemberPage   from './pages/TeamMemberPage';
import LeaveCoverPage   from './pages/LeaveCoverPage';
import LeadUpdateRequestsPage from './pages/LeadUpdateRequestsPage';
import WhatsAppInbox from './pages/WhatsAppInbox';
import WhatsAppWidget from './components/chat/WhatsAppWidget';

// Layout wrapper for authenticated pages
function AppLayout() {
  const [sidebarOpen, setSidebarOpen] = useState(false);  // mobile: is sidebar drawer open
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false); // desktop: icon-only rail
  const location = useLocation();

  const closeSidebar = () => setSidebarOpen(false);
  const toggleSidebar = () => setSidebarOpen((prev) => !prev);
  const toggleCollapse = () => setSidebarCollapsed((prev) => !prev);

  // On desktop: sidebar is always present (either full or collapsed rail).
  // "sidebar-open" class pushes content by full width when not collapsed.
  // When collapsed, content is pushed by just the rail width (handled by default .main-content margin).
  const layoutClass = `app-layout ${!sidebarCollapsed ? 'sidebar-open' : ''}`;

  return (
    <div className={layoutClass}>
      {/* Mobile backdrop — only visible on mobile via CSS */}
      <div
        className={`sidebar-backdrop ${sidebarOpen ? 'open' : ''}`}
        onClick={closeSidebar}
        aria-hidden="true"
      />

      <Sidebar
        isOpen={sidebarOpen}
        onClose={closeSidebar}
        isCollapsed={sidebarCollapsed}
        onToggleCollapse={toggleCollapse}
      />

      <div className="main-content">
        <Outlet context={{ toggleSidebar }} />
      </div>
      {location.pathname !== '/chats' && <WhatsAppWidget />}
    </div>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <Toaster
          position="top-right"
          toastOptions={{
            style: {
              background: 'var(--bg-card-solid)',
              color: 'var(--text-primary)',
              border: '1px solid var(--border)',
              borderRadius: '10px',
              fontSize: '0.875rem',
              fontFamily: 'var(--font-sans)',
            },
            success: { iconTheme: { primary: 'var(--success)', secondary: '#fff' } },
            error:   { iconTheme: { primary: 'var(--danger)',  secondary: '#fff' } },
          }}
        />

        <Routes>
          {/* Public */}
          <Route path="/login" element={<LoginPage />} />

          {/* Protected layout */}
          <Route element={
            <ProtectedRoute>
              <AppLayout />
            </ProtectedRoute>
          }>
            <Route path="/dashboard"        element={<DashboardPage />} />
            <Route path="/leads"            element={<AllLeadsPage />} />
            <Route path="/leads/:id"        element={<LeadDetailsPage />} />
            <Route path="/appointments"     element={<AppointmentsPage />} />
            <Route path="/tasks"            element={<TasksPage />} />
            <Route path="/leave-cover"      element={<LeaveCoverPage />} />
            <Route path="/emails"           element={<EmailLeadsPage />} />
            <Route path="/chats"            element={<WhatsAppInbox />} />
            <Route path="/reports"          element={<ReportsPage />} />
            <Route path="/users"            element={
              <ProtectedRoute roles={['admin', 'manager', 'back_office']}>
                <UsersPage />
              </ProtectedRoute>
            } />
            <Route path="/users/:id"        element={<UserDetailsPage />} />
            <Route path="/my-team"          element={
              <ProtectedRoute roles={['manager', 'admin', 'back_office']}>
                <MyTeamPage />
              </ProtectedRoute>
            } />
            <Route path="/my-team/:id"      element={
              <ProtectedRoute roles={['manager', 'admin', 'back_office']}>
                <TeamMemberPage />
              </ProtectedRoute>
            } />
            <Route path="/lead-update-requests" element={
              <ProtectedRoute roles={['admin', 'manager', 'back_office']}>
                <LeadUpdateRequestsPage />
              </ProtectedRoute>
            } />
          </Route>

          {/* Default redirect */}
          <Route path="/" element={<Navigate to="/dashboard" replace />} />
          <Route path="*" element={<Navigate to="/dashboard" replace />} />
        </Routes>
      </AuthProvider>
    </BrowserRouter>
  );
}
