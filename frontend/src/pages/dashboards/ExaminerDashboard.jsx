import Dashboard from './Dashboard';
import QuestionBank from './QuestionBank';
import Examinations from './Examinations';
import StudyMaterials from './StudyMaterials';
import MyAcademics from './MyAcademics';

const sections = [
  ['calendar', 'Examinations'],
  ['book', 'Question Bank'],
  ['document', 'AI Question Generator'],
  ['users', 'My Allocations'],
];

export default function ExaminerDashboard(props) {
  return <Dashboard {...props} title="Examiner" sections={sections}
    workspaces={{ Examinations, 'Question Bank': QuestionBank, 'AI Question Generator': StudyMaterials, 'My Allocations': MyAcademics }}
    checklist="Exam planning"
    tasks={['Choose a date and duration', 'Prepare questions and marks', 'Confirm the candidate list', 'Draft exam instructions']} />;
}
