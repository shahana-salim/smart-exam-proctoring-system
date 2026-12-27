import Dashboard from './Dashboard';

const sections = [
  ['calendar', 'Examinations', 'Exam management is not available yet.', 'This section will contain your drafts and scheduled examinations.'],
  ['book', 'Question bank', 'Question management is not available yet.', 'This section will let you organise questions by examination.'],
  ['users', 'Candidates', 'Candidate assignments are not available yet.', 'Class lists and exam enrolments will appear here.'],
  ['shield', 'Proctoring reviews', 'Incident review is not available yet.', 'Examiners will review flagged events in context before recording a decision.'],
  ['chart', 'Reports', 'Reports are not available yet.', 'Exam results and session summaries will appear here.'],
];

export default function ExaminerDashboard(props) {
  return <Dashboard {...props} title="Examiner" sections={sections}
    checklist="Exam planning"
    tasks={['Choose a date and duration', 'Prepare questions and marks', 'Confirm the candidate list', 'Draft exam instructions']} />;
}
