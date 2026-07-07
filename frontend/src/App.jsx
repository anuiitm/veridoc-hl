import { useState, useEffect } from 'react';
import { Routes, Route, Navigate, useNavigate } from 'react-router-dom';
import Login from './Login';
import AdminPortal from './AdminPortal';
import UserPortal from './UserPortal';

export default function App() {
  const [user, setUser] = useState(() => {
    const saved = localStorage.getItem('hl_user');
    return saved ? JSON.parse(saved) : null;
  });

  const navigate = useNavigate();

  const getDefaultRoute = (role) => {
    if (role === 'super_admin' || role === 'admin') return '/admin/superuser';
    if (role === 'maker') return '/admin/maker';
    if (role === 'approver') return '/admin/approver';
    if (role === 'applier') return '/admin/applier';
    return '/user';
  };

  const handleLogin = (userData) => {
    setUser(userData);
    navigate(getDefaultRoute(userData.role));
  };

  const handleLogout = () => {
    localStorage.removeItem('hl_token');
    localStorage.removeItem('hl_user');
    setUser(null);
    navigate('/');
  };

  const isAdmin = user && ['admin', 'super_admin', 'maker', 'approver', 'applier'].includes(user.role);

  return (
    <Routes>
      <Route 
        path="/" 
        element={
          user ? (
            <Navigate to={getDefaultRoute(user.role)} replace />
          ) : (
            <Login onLogin={handleLogin} />
          )
        } 
      />
      <Route 
        path="/admin/*" 
        element={
          isAdmin ? (
            <AdminPortal user={user} onLogout={handleLogout} />
          ) : (
            <Navigate to="/" replace />
          )
        } 
      />
      <Route 
        path="/user/*" 
        element={
          user && !isAdmin ? (
            <UserPortal user={user} onLogout={handleLogout} />
          ) : (
            <Navigate to="/" replace />
          )
        } 
      />
    </Routes>
  );
}
