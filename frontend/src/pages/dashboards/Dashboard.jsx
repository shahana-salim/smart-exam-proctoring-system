import { useState } from 'react';
import './Dashboard.css';

const paths = {
  document: 'M5 2h9l5 5v15H5z M14 2v6h5 M9 12h6 M9 16h6',
  grid: 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  calendar: 'M3 5h18v16H3z M7 3v5m10-5v5M3 11h18M8 16h3',
  clock: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l4 2',
  chart: 'M4 4v16h17M9 15v-4m5 4V5m5 10V8',
  book: 'M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14',
  shield: 'M12 2l9 4v6q0 6-9 10-9-4-9-10V6z M8 12l3 3 5-6',
  users: 'M15 8a3 3 0 1 1-6 0 3 3 0 1 1 6 0M6 20a6 6 0 0 1 12 0M4 7v5m-2-2h4m12 0h4m-2-3v5',
  exit: 'M10 4H4v16h6m-1-8h12m-5-5 5 5-5 5',
};

function Icon({ name }) {
  return <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor"
    strokeWidth="1.8" strokeLinejoin="round" strokeLinecap="round" aria-hidden="true">
    <path d={paths[name]} />
  </svg>;
}

export default function Dashboard({ user, onLogout, title, sections, checklist, tasks, workspaces, profile }) {
  const [active, setActive] = useState('Overview');
  const [done, setDone] = useState([]);
  const overview = active === 'Overview';
  const current = sections.find(([, label]) => label === active) || sections[0];
  const [icon, label, status, description] = current;
  const Workspace = workspaces?.[label]
  const date = new Date().toLocaleDateString(undefined, { dateStyle: 'full' });

  return (
    <div className="portal">
      <header>
        <strong><Icon name="shield" />Smart Exam Proctoring</strong>
        <button onClick={onLogout}><Icon name="exit" />Logout</button>
      </header>
      <div className="portal-layout">
        <nav aria-label={title + ' navigation'}>
          {[['grid', 'Overview'], ...sections, ['users', 'My profile']].map(([name, item]) => (
            <button key={item} aria-current={active === item ? 'page' : undefined}
              onClick={() => setActive(item)}><Icon name={name} />{item}</button>
          ))}
        </nav>
        <main>
          <div className="portal-banner">
            <small>{date}</small>
            <h1>{overview ? title + ' Dashboard' : active}</h1>
            <p>Welcome, {user.username}</p>
          </div>
          {active === 'My profile' ? (
            <section>
              <h2>Account details</h2>
              <dl>
                <dt>Username</dt><dd>{user.username}</dd>
                <dt>Email</dt><dd>{user.email || 'No email provided'}</dd>
                <dt>Institution</dt><dd>{user.institution}</dd><dt>Role</dt><dd>{title}</dd>
              </dl>
              {profile}
            </section>
          ) : (
            <div className={overview ? 'portal-columns' : undefined}>
              {Workspace ? (
                <Workspace key={active} overview={overview} institution={user.institution}
                  onManage={() => setActive(label)} />
              ) : <section aria-live="polite">
                <h2>{label}</h2>
                {overview && profile}
                <div className="portal-empty">
                  <Icon name={icon} />
                  <strong>{status}</strong>
                  <p>{description}</p>
                </div>
              </section>}
              {overview && <section>
                <h2>{checklist}</h2>
                <progress aria-label={checklist} value={done.length} max={tasks.length} />
                <small>{done.length} of {tasks.length} complete</small>
                {tasks.map(task => (
                  <label key={task}>
                    <input type="checkbox" checked={done.includes(task)}
                      onChange={() => setDone(prev => prev.includes(task)
                        ? prev.filter(item => item !== task) : [...prev, task])} />
                    {task}
                  </label>
                ))}
                <small>Resets on reload or logout.</small>
              </section>}
            </div>
          )}
        </main>
      </div>
    </div>
  );
}
