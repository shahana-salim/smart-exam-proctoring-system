import Dashboard from './Dashboard';

const sections = [
  ['calendar', 'Available exams', 'Exam assignments are not available yet.', 'Assigned exams will appear here with their start time and duration.'],
  ['clock', 'Exam history', 'Exam history is not available yet.', 'This section will list your submitted attempts.'],
  ['chart', 'My results', 'Results are not available yet.', 'Published scores will appear here once result reporting is connected.'],
];

export default function CandidateDashboard(props) {
  return <Dashboard {...props} title="Candidate" sections={sections}
    checklist="Before your exam"
    tasks={['Charge your laptop', 'Check your internet connection', 'Find a quiet, well-lit space', 'Close unrelated tabs']} />;
}
