
function CandidateDashboard({ user, onLogout }) {
  return (
    <div className="dashboard">
      <h1>Candidate Dashboard</h1>
      <p>Welcome, {user.username}</p>

      <div className="dashboard-grid">
        <div className="dashboard-card">
          <h3>Available Examinations</h3>
          <p>View examinations assigned to you.</p>
        </div>

        <div className="dashboard-card">
          <h3>My Examinations</h3>
          <p>View your examination history.</p>
        </div>

        <div className="dashboard-card">
          <h3>My Results</h3>
          <p>View your examination results.</p>
        </div>
      </div>

      <button onClick={onLogout}>Logout</button>
    </div>
  );
}

export default CandidateDashboard;
