import Dashboard from './Dashboard';
import Examinations from './Examinations';

const sections = [
  ['calendar', 'Examinations'],
];

export default function ExaminerDashboard(props) {
  return <Dashboard {...props} title="Examiner" sections={sections} Workspace={Examinations}
    checklist="Exam planning"
    tasks={['Choose a date and duration', 'Prepare questions and marks', 'Confirm the candidate list', 'Draft exam instructions']} />;
}
