
function ExaminerDashboard({ user, onLogout }) {
  return (
    <div className="dashboard">
      <h1>Examiner Dashboard</h1>
      <p>Welcome, {user.username}</p>

      <div className="dashboard-grid">
        <div className="dashboard-card">
          <h3>Manage Examinations</h3>
          <p>Create and manage examinations.</p>
        </div>

        <div className="dashboard-card">
          <h3>Manage Questions</h3>
          <p>Add and organise examination questions.</p>
        </div>

        <div className="dashboard-card">
          <h3>Proctoring Reviews</h3>
          <p>Review suspicious activities during examinations.</p>
        </div>

        <div className="dashboard-card">
          <h3>Reports</h3>
          <p>View examination and candidate reports.</p>
        </div>
      </div>

      <button onClick={onLogout}>Logout</button>
    </div>
  );
}

export default ExaminerDashboard;
