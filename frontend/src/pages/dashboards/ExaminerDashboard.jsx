import Dashboard from './Dashboard';
import QuestionBank from './QuestionBank';
import Examinations from './Examinations';
import StudyMaterials from './StudyMaterials';

const sections = [
  ['calendar', 'Examinations'],
  ['book', 'Question Bank'],
  ['document', 'AI Question Generator'],
];

export default function ExaminerDashboard(props) {
  return <Dashboard {...props} title="Examiner" sections={sections}
    workspaces={{ Examinations, 'Question Bank': QuestionBank, 'AI Question Generator': StudyMaterials }}
    checklist="Exam planning"
    tasks={['Choose a date and duration', 'Prepare questions and marks', 'Confirm the candidate list', 'Draft exam instructions']} />;
}
