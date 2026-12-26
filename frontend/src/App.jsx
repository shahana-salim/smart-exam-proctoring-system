
import { useEffect, useState } from 'react';

import Login from './pages/Login';
import Register from './pages/Register';

import AdminDashboard from './pages/dashboards/AdminDashboard';
import ExaminerDashboard from './pages/dashboards/ExaminerDashboard';
import CandidateDashboard from './pages/dashboards/CandidateDashboard';

import './App.css';

function App() {
  const [page, setPage] = useState('login');
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);

  const loadProfile = async () => {
    const token = localStorage.getItem('access');

    if (!token) {
      setLoading(false);
      return;
    }

    try {
      const response = await fetch(
        'http://127.0.0.1:8000/api/auth/profile/',
        {
          headers: {
            Authorization: `Bearer ${token}`,
          },
        }
      );

      if (!response.ok) {
        throw new Error('Authentication failed');
      }

      const data = await response.json();
      setUser(data);
      setPage('dashboard');
    } catch {
      localStorage.removeItem('access');
      localStorage.removeItem('refresh');
      setUser(null);
      setPage('login');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadProfile();
  }, []);

  const handleLoginSuccess = async () => {
    setLoading(true);
    await loadProfile();
  };

  const handleLogout = () => {
    localStorage.removeItem('access');
    localStorage.removeItem('refresh');
    setUser(null);
    setPage('login');
  };

  if (loading) {
    return <div className="dashboard">Loading...</div>;
  }

  if (page === 'register') {
    return <Register onLoginClick={() => setPage('login')} />;
  }

  if (user && page === 'dashboard') {
    switch (user.role) {
      case 'ADMIN':
        return <AdminDashboard user={user} onLogout={handleLogout} />;

      case 'EXAMINER':
        return <ExaminerDashboard user={user} onLogout={handleLogout} />;

      case 'CANDIDATE':
        return <CandidateDashboard user={user} onLogout={handleLogout} />;

      default:
        return <div>Invalid user role.</div>;
    }
  }

  return (
    <Login
      onRegisterClick={() => setPage('register')}
      onLoginSuccess={handleLoginSuccess}
    />
  );
}

export default App;
