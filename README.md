# CarePlus Hospital Management System (HMS)

A full-stack web application built with **HTML5, CSS3, JavaScript, Bootstrap 5, Python, Django, and SQLite**.

## Pages Included
1. **Home Page** (`/`) – Hospital overview, live statistics, featured departments & specialist doctors
2. **About Us** (`/about/`) – Mission, vision, facilities, and hospital snapshot
3. **Doctors** (`/doctors/`) – Doctor directory with search, department filter, qualifications, fees & schedule
4. **Departments** (`/departments/`) – Medical departments with floor, phone extension & specialist count
5. **Appointment Booking** (`/appointments/book/`) – Dynamic department-to-doctor filtering, fee preview & slot booking
6. **Patient Registration** (`/register/`) – Patient account & medical profile creation
7. **Login Page** (`/login/`) – Role-aware login for **Patient**, **Doctor**, and **Admin**
8. **Patient Dashboard** (`/dashboard/patient/`) – Profile, appointments (with cancel), prescriptions & bill payment records
9. **Doctor Dashboard** (`/dashboard/doctor/`) – Appointment queue, status updates, availability toggle & digital prescriptions
10. **Admin Dashboard** (`/dashboard/admin/`) – Manage Doctors, Patients, Departments, Appointments, Billing & Inquiries
11. **Contact Us** (`/contact/`) – Hospital contact info & inquiry submission form
12. **AI Health Journal** – Patient daily entries with weekly summaries shared with the doctor
13. **AI Medical Report Analyzer** – PDF report upload, simple Gujarati explanation, and normal/abnormal value guidance
14. **AI Follow-up Agent** – Post-appointment health, medicine, and re-booking follow-up with doctor escalation

## Running Locally

```powershell
# Install dependencies
$env:AUTOBAHN_USE_NVX = "0"
python -m pip install -r requirements.txt

# Apply migrations
python manage.py migrate

# Seed initial sample data (departments, doctors, patients, appointments, prescriptions, bills)
python manage.py seed_data

# Start development server
python manage.py runserver
```

Then open `http://127.0.0.1:8000/`.

## Google Login and Password Reset

The login page includes Google sign-in and a forgot-password link. Google sign-in requires OAuth credentials from Google Console. Add the callback URL `http://127.0.0.1:8000/accounts/google/login/callback/` for local development, then set these values before starting Django:

```powershell
$env:GOOGLE_CLIENT_ID = "your-google-client-id"
$env:GOOGLE_CLIENT_SECRET = "your-google-client-secret"
python manage.py runserver
```

Password reset emails use the console backend by default, so reset links appear in the terminal during local development. For real email delivery, configure SMTP values in the environment:

```powershell
$env:EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
$env:EMAIL_HOST = "smtp.gmail.com"
$env:EMAIL_PORT = "587"
$env:EMAIL_USE_TLS = "True"
$env:EMAIL_HOST_USER = "your-email@example.com"
$env:EMAIL_HOST_PASSWORD = "your-app-password"
$env:DEFAULT_FROM_EMAIL = "CarePlus Hospital <your-email@example.com>"
```

Never commit OAuth or email credentials to the repository.

## Real-time Patient-Doctor Chat

The patient and doctor must have an appointment with each other. Open the relevant appointment from the Patient Dashboard and choose **Chat Doctor**; the doctor uses **Chat Patient** from the Doctor Dashboard. Messages are stored in the database and delivered over WebSockets. To test live messaging, sign in as the patient and doctor in two separate browser sessions.

Local development uses an in-memory channel layer for one server process. For multi-process deployment, run Redis and set `REDIS_URL` (for example `redis://127.0.0.1:6379/0`) before starting the ASGI server.

## Website-aware AI Chatbot

The chatbot uses existing local handlers for appointments, bills, prescriptions, and emergencies. Other website questions can be answered by OpenAI using public department, doctor, and contact information. Patient database records are not included in the LLM prompt.

Set the API key in PowerShell before starting the server; do not commit or paste the key into source files:

```powershell
$env:OPENAI_API_KEY = "your-api-key"
$env:OPENAI_MODEL = "gpt-4o-mini"
python manage.py runserver
```

Without `OPENAI_API_KEY`, existing local chatbot actions continue to work, but LLM answers to other questions are unavailable.

## AI Health Journal, Report Analyzer & Follow-up

Patient Dashboard includes all three AI care tools:

- Daily typed or voice-mode health journal entries generate a weekly doctor summary.
- PDF medical reports are parsed locally, then summarized in simple Gujarati by OpenAI when configured.
- Completed appointments can use the follow-up agent; medicine problems, appointment requests, or urgent symptom wording are escalated to the assigned doctor.

Without `OPENAI_API_KEY`, weekly summaries, report explanations, and follow-up replies use local fallback summaries. The system always labels these as non-diagnostic guidance and recommends doctor review.

## Demo Login Credentials
- **Admin:** `admin` / `admin123`
- **Doctor:** `dr_mehta` / `doctor123` (or `dr_patel`, `dr_sharma`, `dr_desai`, `dr_joshi`, `dr_verma`)
- **Patient:** `patient_raj` / `patient123` (or `patient_ananya`)
