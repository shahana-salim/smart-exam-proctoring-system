
function AdminDashboard({ user, onLogout }) {
  return (
    <div className="dashboard">
      <h1>Administrator Dashboard</h1>
      <p>Welcome, {user.username}</p>

      <div className="dashboard-grid">
        <div className="dashboard-card">
          <h3>User Management</h3>
          <p>Manage candidates and examiners.</p>
        </div>

        <div className="dashboard-card">
          <h3>Examination Overview</h3>
          <p>Monitor examinations across the system.</p>
        </div>

        <div className="dashboard-card">
          <h3>System Reports</h3>
          <p>Review examination and proctoring reports.</p>
        </div>
      </div>

      <button onClick={onLogout}>Logout</button>
    </div>
  );
}

export default AdminDashboard;
