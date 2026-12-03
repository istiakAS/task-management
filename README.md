# TaskMaster — Role-Based SaaS Task & Project Management System

[![Live Demo](https://img.shields.io/badge/Live%20Demo-Render-0EA5E9?style=for-the-badge&logo=render&logoColor=white)](https://task-management-1-c5j9.onrender.com)
[![Django](https://img.shields.io/badge/Django-6.0-092E20?style=for-the-badge&logo=django&logoColor=white)](https://www.djangoproject.com/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Neon-4169E1?style=for-the-badge&logo=postgresql&logoColor=white)](https://neon.tech/)
[![Tailwind CSS](https://img.shields.io/badge/Tailwind%20CSS-3.4-06B6D4?style=for-the-badge&logo=tailwindcss&logoColor=white)](https://tailwindcss.com/)

TaskMaster is a full-stack, dark-mode SaaS Task and Project Management platform built with **Django 6**, **PostgreSQL (Neon)**, and **Tailwind CSS**. Designed around strict Role-Based Access Control (RBAC), real-time sprint telemetry, and zero-N+1 ORM performance, it streamlines project orchestration for engineering and operations teams.

### Live Demo & Instant Role Access

- **Live App:** https://task-management-1-c5j9.onrender.com
- **Sign In / 1-Click Demo:** https://task-management-1-c5j9.onrender.com/users/sign_in/

On `/users/sign_in/`, recruiters and visitors can test every workspace immediately using the **1-Click Demo Login** buttons without registering manually:

| Button | Role | Workspace Preview |
| --- | --- | --- |
| **Demo Admin** | `Admin` | Organization metrics, role/group management, system-wide task queue, team workload |
| **Demo Manager** | `Manager` | Project CRUD, task assignments with workload badges, overdue escalations, bottleneck alerts |
| **Demo Employee** | `Employee` | Assigned task focus queue, live `HH:MM:SS` work timer, expandable subtask checklists |

> **Note:** TaskMaster is hosted on **Render's free tier** backed by **Neon PostgreSQL**. The first request after 15 minutes of inactivity may take ~50 seconds while the server wakes up.

---

## Key Features

### 1. Strict 5-Role Access Control (RBAC)
- **Admin:** Full system administration across users, Django Groups/permissions, projects, tasks, and organization-wide metrics.
- **Manager:** Full project lifecycle management, task assignment, team workload oversight, and deliverable deletion within managed projects.
- **Team Lead:** Operational dashboard access, task creation/editing, sprint tracking, and blocker resolution within assigned projects.
- **Employee:** Personal focus workspace with "Due Today" priorities, live focus timer controls, subtask execution, and task status/comment updates.
- **Client / Observer:** Read-only milestone tracker for monitoring assigned project progress and task deliverables without write access.

### 2. Interactive Bento Dashboards & KPI Filtering
- Role-specific Bento dashboards featuring **single-query conditional SQL aggregations** (`Total`, `Completed`, `In Progress`, `Pending`, `Overdue`) and project progress bars.
- **Instant Client-Side & URL-Synchronized Filtering:** Clicking any KPI summary card or status breakdown bar highlights the active filter and filters the task queue without page reload (with `?type=...` query fallback).

### 3. Smart Team Workload & Bottleneck Alerts
- Database-annotated active workload counts (`Pending`, `In Progress`, `Overdue`) across team members on Admin and Manager command centers.
- Automatically flags overloaded team members (`>5` active tasks or `>=2` overdue tasks) with **Bottleneck Alert** badges and surfaces capacity badges directly inside the Task Assignees searchable multi-select dropdown.

### 4. Built-In Focus / Work Timer & Time Logger
- Live real-time JavaScript `HH:MM:SS` focus stopwatch with **Start Work / Pause** AJAX persistence (`POST /tasks/<id>/toggle-timer/`) directly backed by PostgreSQL (`total_time_spent`, `timer_started_at`).

### 5. Subtasks & Interactive Progress Checklists
- Inline and Task Detail checklists (`SubTask` model) supporting live AJAX creation (`POST /tasks/<id>/subtasks/add/`) and checkbox toggling (`POST /tasks/subtask/<id>/toggle/`).
- Animated subtask completion progress bars (`X/Y Subtasks - Z%`) with expandable checklists on dashboard task rows.

### 6. Automated Overdue Escalation & Audit Trail
- **Audit Trail (`TaskActivityLog`):** Automatically records task creation, status changes, deadline edits, assignee updates, subtask progress, focus sessions, and escalations in a vertical timeline on Task Detail and the dashboard **Recent Activity** feed.
- **Automated Escalation Command:** `python manage.py check_overdue_tasks` idempotently flags overdue tasks and records daily escalation alerts, paired with a pulsing **Overdue Escalations** banner on Manager/Admin dashboards.

### 7. Security Hardening & Performance
- **Object-Level Access Control (IDOR Prevention):** Every detail, edit, delete, timer, and subtask endpoint enforces role and queryset membership scoping (`403 Forbidden`).
- **Brute-Force Protection & Open-Redirect Safety:** Session-based rate limiting blocks login for 5 minutes (`429`) after 5 consecutive failed attempts; `?next=` redirects validate allowed hosts/schemes; strong password validators enforced on registration.
- **Validated File Uploads:** Task asset uploads restrict extensions (`.pdf`, `.png`, `.jpg`, `.jpeg`, `.docx`, `.xlsx`, `.zip`) and enforce a 5 MB size limit at both model and form layers.
- **Zero-N+1 ORM Performance:** Request-scoped group caching (`UserRoleCacheMiddleware`) plus `select_related` / `prefetch_related` keeps dashboards at ~10–11 SQL queries with 0 duplicates.

### 8. Recruiter-Ready 1-Click Demo Access
- Three 1-click demo buttons on `/users/sign_in/` (**Demo Admin**, **Demo Manager**, **Demo Employee** via `POST /users/demo-login/<role>/`) let evaluators test all dashboard workflows immediately.

---

## Tech Stack

| Layer | Technologies |
| --- | --- |
| **Backend** | Python 3, Django 6.0, Django Auth & Groups RBAC |
| **Database** | PostgreSQL / Neon (`psycopg`, `psycopg2-binary`, `dj-database-url`) |
| **Frontend** | HTML5, Tailwind CSS (`3.4`), Vanilla JavaScript (Fetch API / Live Timers) |
| **Static & Serving** | WhiteNoise (`CompressedManifestStaticFilesStorage`), Gunicorn |
| **Deployment** | Render + Neon PostgreSQL (`build.sh`, environment-driven `settings.py`) |

---

## Screenshots

> Add your deployed or local screenshots in `docs/screenshots/` and link them below:

| View | Preview |
| --- | --- |
| **Landing & Roles Overview** | `![Landing Page](docs/screenshots/home.png)` |
| **Manager Command Center & Workload Alerts** | `![Manager Dashboard](docs/screenshots/manager-dashboard.png)` |
| **Employee Focus Timer Workspace** | `![Employee Dashboard](docs/screenshots/employee-dashboard.png)` |
| **Task Detail, Subtasks & Audit Timeline** | `![Task Detail](docs/screenshots/task-detail.png)` |

---

## Local Setup & Installation

### 1. Clone the Repository
```bash
git clone https://github.com/istiakAS/task-management.git
cd task-management
```

### 2. Create & Activate a Virtual Environment
```bash
# Windows (PowerShell)
python -m venv myenv
.\myenv\Scripts\Activate.ps1

# macOS / Linux
python3 -m venv myenv
source myenv/bin/activate
```

### 3. Install Python & Frontend Dependencies
```bash
pip install -r requirements.txt
npm install
npm run build:tailwind
```

### 4. Configure Environment Variables
Copy `.env.example` to `.env` and fill in your local PostgreSQL and email settings:
```bash
cp .env.example .env
```
Example local `.env` values:
```env
SECRET_KEY=your-django-secret-key
DEBUG=True
ALLOWED_HOSTS=127.0.0.1,localhost
DB_NAME=taskmaster_db
DB_USER=postgres
DB_PASSWORD=your_postgres_password
DB_HOST=localhost
DB_PORT=5432
```

### 5. Run Migrations & Seed Demo Data
```bash
python manage.py migrate
python manage.py seed_demo_data
python manage.py check_overdue_tasks
```

### 6. Start the Development Server & Run Tests
```bash
python manage.py runserver
```
Run the test suite:
```bash
python manage.py check
python manage.py test tasks users -v 2
```

---

## Deployment Guide (Render)

1. Provision a **PostgreSQL** database and a **Web Service** on Render.
2. Set **Build Command**:
   ```bash
   ./build.sh
   ```
   (`build.sh` runs `pip install -r requirements.txt`, builds Tailwind CSS, runs `python manage.py collectstatic --no-input`, and applies `python manage.py migrate`.)
3. Set **Start Command**:
   ```bash
   gunicorn task_management.wsgi:application
   ```
4. Configure Environment Variables on Render:
   - `SECRET_KEY` — Strong production secret key
   - `DEBUG=False`
   - `ALLOWED_HOSTS=your-app.onrender.com`
   - `CSRF_TRUSTED_ORIGINS=https://your-app.onrender.com`
   - `FRONTEND_URL=https://your-app.onrender.com`
   - `DATABASE_URL` — PostgreSQL connection string (Neon or Render Managed PostgreSQL)
   - `EMAIL_HOST`, `EMAIL_USE_TLS`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` *(optional; defaults safely to Django's console email backend when omitted)*

---

## Author

**Md. Istiak Ahmmed**  
GitHub: [@istiakAS](https://github.com/istiakAS)  
Repository: [istiakAS/task-management](https://github.com/istiakAS/task-management)
