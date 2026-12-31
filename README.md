# Smart Exam Proctoring System

The React frontend and Django REST backend support examination authoring, publication, assignment, candidate attempts and submission. Monitoring preferences are stored for future use. Proctoring, grading and result publication are inactive.

## Candidate examination setup

Apply migrations from the project root with the backend virtual environment active.

```powershell
python backend/manage.py migrate
python backend/manage.py expire_attempts
```

Schedule the second command every minute on the backend host, including when the web server is idle. In Windows Task Scheduler, set the working directory to the project root, the executable to the absolute path of `.venv\Scripts\python.exe`, and the arguments to `backend\manage.py expire_attempts`. Use a repeating trigger with indefinite duration, run missed tasks on restart and monitor nonzero exit codes. Use the same database and settings as the web process.

The command atomically closes overdue active attempts, prints the number changed and is safe to repeat. It records the authoritative deadline as submission time even when reconciliation runs later. Without the scheduler, dashboard and attempt requests still enforce expiry, but disconnected attempts may remain marked active in storage until a request or the next command run.

## Attempt rules

- One attempt per assigned candidate and published exam. The start is inclusive and the end exclusive. The server uses the earlier of the scheduled end and start plus duration. Keep the server clock synchronized.
- With automatic submission enabled, candidates are told that saved responses submit on expiry. With it disabled, candidates are prompted to submit manually during the final five minutes. Both modes finalize saved answers with reason `TIME_EXPIRED` at the deadline. Manual submissions use `MANUAL`. Review marks never exclude a saved response.
- Presentation rows snapshot candidate-visible content and order. Submitted responses reference opaque option IDs scoped to those rows. Published questions and keys remain protected by the existing publication locks. Future evidence and incident models can reference the attempt primary key.
- The page serializes saves and checks a server revision. A competing edit requires reloading the saved state. Temporary pending edits use tab session storage when available. Closing the tab can lose unsent edits. Only server-accepted responses count.
- The configured SQLite database uses immediate transactions to serialize writers. Load-test concurrent starts and autosave traffic before large sittings.
