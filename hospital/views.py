import csv
from datetime import timedelta
from hashlib import sha256
import json
from decimal import Decimal
from functools import wraps

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from .assistant import (
    LLMNotConfiguredError,
    LLMProviderError,
    analyze_medical_report,
    generate_follow_up_response,
    handle_assistant_query,
    summarize_health_entries,
)

from django.contrib import messages
from django.core.cache import cache
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Avg, Count, Q, Sum
from django.db.models.functions import TruncMonth
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify

from .forms import (
    AnalyticsFilterForm,
    AppointmentBookingForm,
    BedForm,
    BillForm,
    ContactForm,
    DepartmentForm,
    DoctorReviewForm,
    DoctorAdminForm,
    EmergencyRegistrationForm,
    FollowUpForm,
    HealthJournalEntryForm,
    MedicalReportUploadForm,
    MedicineReminderForm,
    LoginForm,
    PatientAdminForm,
    PatientRegistrationForm,
    PrescriptionForm,
)
from .models import (
    AdminPatientConversation,
    Appointment,
    Bill,
    Bed,
    ContactMessage,
    Department,
    DoctorReview,
    Doctor,
    EmergencyRegistration,
    FollowUpResponse,
    HealthJournalEntry,
    LabTestOrder,
    MedicalReport,
    MedicineReminder,
    Notification,
    Patient,
    PatientDoctorConversation,
    Prescription,
    PrescriptionItem,
    User,
    WeeklyHealthSummary,
)


def _create_notification(user, message, url=''):
    if user and user.is_authenticated:
        Notification.objects.create(user=user, message=message, url=url)


def role_required(*allowed_roles):
    """Restrict view access to users matching one of the allowed hospital roles."""
    def decorator(view_func):
        @wraps(view_func)
        @login_required
        def _wrapped(request, *args, **kwargs):
            user = request.user
            actual_role = User.ROLE_ADMIN if user.is_admin_role else user.role
            if actual_role not in allowed_roles:
                messages.error(request, 'You do not have permission to access that page.')
                return redirect('dashboard_redirect')
            return view_func(request, *args, **kwargs)
        return _wrapped
    return decorator


# ---------------------------------------------------------------------------
# Public Pages
# ---------------------------------------------------------------------------

def home(request):
    departments = Department.objects.annotate(doctor_count=Count('doctors')).all()[:6]
    doctors = Doctor.objects.filter(is_available=True).select_related('user', 'department')[:4]
    stats = {
        'departments_count': Department.objects.count(),
        'doctors_count': Doctor.objects.count(),
        'patients_count': Patient.objects.count(),
        'appointments_count': Appointment.objects.count(),
        'available_beds': Bed.objects.filter(status=Bed.STATUS_AVAILABLE).count(),
    }
    return render(request, 'hospital/home.html', {
        'departments': departments,
        'doctors': doctors,
        'stats': stats,
    })


def about(request):
    stats = {
        'departments_count': Department.objects.count(),
        'doctors_count': Doctor.objects.count(),
        'patients_count': Patient.objects.count(),
        'completed_appointments': Appointment.objects.filter(status=Appointment.STATUS_COMPLETED).count(),
    }
    return render(request, 'hospital/about.html', {'stats': stats})


@login_required
def departments_list(request):
    departments = Department.objects.annotate(doctor_count=Count('doctors')).all()
    return render(request, 'hospital/departments.html', {'departments': departments})


@login_required
def doctors_list(request):
    departments = Department.objects.all()
    selected_dept = request.GET.get('department', '').strip()
    query = request.GET.get('q', '').strip()

    doctors = Doctor.objects.select_related('user', 'department').annotate(
        review_average=Avg('reviews__rating'),
        review_count=Count('reviews'),
    ).prefetch_related('reviews__patient__user')
    doctors = doctors.all()
    if selected_dept:
        doctors = doctors.filter(department_id=selected_dept)
    if query:
        doctors = doctors.filter(
            Q(user__first_name__icontains=query)
            | Q(user__last_name__icontains=query)
            | Q(specialization__icontains=query)
            | Q(department__name__icontains=query)
        )

    return render(request, 'hospital/doctors.html', {
        'doctors': doctors,
        'departments': departments,
        'selected_dept': selected_dept,
        'query': query,
    })


def contact(request):
    if request.method == 'POST':
        form = ContactForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'Thank you for contacting us! Our hospital desk will get back to you shortly.')
            return redirect('contact')
    else:
        form = ContactForm()
    return render(request, 'hospital/contact.html', {'form': form})


# ---------------------------------------------------------------------------
# Authentication & Patient Registration
# ---------------------------------------------------------------------------

def patient_register(request):
    if request.user.is_authenticated:
        return redirect('dashboard_redirect')

    if request.method == 'POST':
        form = PatientRegistrationForm(request.POST)
        if form.is_valid():
            cd = form.cleaned_data
            with transaction.atomic():
                user = User.objects.create_user(
                    username=cd['username'],
                    email=cd['email'],
                    password=cd['password'],
                    first_name=cd['first_name'],
                    last_name=cd['last_name'],
                    role=User.ROLE_PATIENT,
                    phone=cd['phone'],
                    address=cd.get('address', ''),
                )
                Patient.objects.create(
                    user=user,
                    date_of_birth=cd.get('date_of_birth'),
                    gender=cd['gender'],
                    blood_group=cd['blood_group'],
                    emergency_contact=cd.get('emergency_contact', ''),
                    medical_history=cd.get('medical_history', ''),
                )
            login(request, user, backend='django.contrib.auth.backends.ModelBackend')
            messages.success(request, f'Welcome, {user.get_display_name()}! Your patient account has been registered.')
            next_url = request.GET.get('next')
            return redirect(next_url or 'patient_dashboard')
    else:
        form = PatientRegistrationForm()

    return render(request, 'hospital/register.html', {'form': form})


def login_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard_redirect')

    initial_role = request.GET.get('role', 'patient')
    if initial_role not in ('patient', 'doctor', 'admin'):
        initial_role = 'patient'

    if request.method == 'POST':
        form = LoginForm(request.POST)
        if form.is_valid():
            user = form.user_cache
            login(request, user)
            messages.success(request, f'Logged in as {user.get_display_name()}.')
            next_url = request.GET.get('next') or request.POST.get('next')
            if next_url:
                return redirect(next_url)
            if user.is_admin_role:
                return redirect('admin_dashboard')
            if user.is_doctor_role:
                return redirect('doctor_dashboard')
            return redirect('patient_dashboard')
        selected_role = request.POST.get('role', initial_role)
    else:
        form = LoginForm(initial={'role': initial_role})
        selected_role = initial_role

    return render(request, 'hospital/login.html', {
        'form': form,
        'selected_role': selected_role,
        'next': request.GET.get('next', ''),
    })


def logout_view(request):
    logout(request)
    messages.info(request, 'You have been logged out safely.')
    return redirect('home')


@login_required
def dashboard_redirect(request):
    user = request.user
    if user.is_admin_role:
        return redirect('admin_dashboard')
    if user.is_doctor_role:
        return redirect('doctor_dashboard')
    return redirect('patient_dashboard')


# ---------------------------------------------------------------------------
# Appointment Booking & API
# ---------------------------------------------------------------------------

@login_required
def api_doctors_by_department(request):
    department_id = request.GET.get('department_id')
    qs = Doctor.objects.filter(is_available=True).select_related('user', 'department')
    if department_id:
        qs = qs.filter(department_id=department_id)

    data = [
        {
            'id': doc.id,
            'name': f"Dr. {doc.user.get_display_name()}",
            'specialization': doc.specialization,
            'department_id': doc.department_id,
            'department_name': doc.department.name if doc.department else '',
            'fee': str(doc.consultation_fee),
            'available_days': doc.available_days,
            'available_time': doc.available_time,
        }
        for doc in qs
    ]
    return JsonResponse({'doctors': data})


@login_required
def book_appointment(request):
    initial = {}
    doctor_id = request.GET.get('doctor')
    department_id = request.GET.get('department')

    if doctor_id:
        doc = Doctor.objects.filter(pk=doctor_id).first()
        if doc:
            initial['doctor'] = doc.pk
            initial['department'] = doc.department_id
    elif department_id:
        initial['department'] = department_id

    patients_list = Patient.objects.select_related('user').all() if (
        request.user.is_authenticated and request.user.is_admin_role
    ) else None

    if request.method == 'POST':
        if not request.user.is_authenticated:
            messages.warning(request, 'Please login or register as a patient to confirm your appointment.')
            return redirect(f"/login/?next={request.path}")

        if request.user.is_doctor_role:
            messages.error(request, 'Doctors cannot book appointments for themselves. Please use a Patient account.')
            return redirect('doctor_dashboard')

        form = AppointmentBookingForm(request.POST)
        if form.is_valid():
            appointment = form.save(commit=False)
            if request.user.is_admin_role:
                patient_id = request.POST.get('patient_id')
                if not patient_id:
                    messages.error(request, 'Please select a patient.')
                    return render(request, 'hospital/book_appointment.html', {
                        'form': form,
                        'patients_list': patients_list,
                        'doctors_meta': Doctor.objects.filter(is_available=True).select_related('user', 'department'),
                    })
                appointment.patient = get_object_or_404(Patient, pk=patient_id)
            else:
                patient_profile = getattr(request.user, 'patient_profile', None)
                if not patient_profile:
                    messages.error(request, 'Patient profile not found for this account.')
                    return redirect('patient_dashboard')
                appointment.patient = patient_profile

            appointment.department = appointment.doctor.department
            appointment.save()
            _create_notification(
                appointment.patient.user,
                f'Appointment {appointment.appointment_number} booked for {appointment.appointment_date}.',
                reverse('patient_dashboard'),
            )
            messages.success(
                request,
                f'Appointment {appointment.appointment_number} booked with Dr. {appointment.doctor.user.get_display_name()} for {appointment.appointment_date} at {appointment.appointment_time}.',
            )
            if request.user.is_admin_role:
                return redirect('admin_dashboard')
            return redirect('patient_dashboard')
    else:
        form = AppointmentBookingForm(initial=initial)

    doctors_meta = Doctor.objects.filter(is_available=True).select_related('user', 'department')
    return render(request, 'hospital/book_appointment.html', {
        'form': form,
        'patients_list': patients_list,
        'doctors_meta': doctors_meta,
    })


# ---------------------------------------------------------------------------
# Patient Dashboard & Actions
# ---------------------------------------------------------------------------

@role_required(User.ROLE_PATIENT)
def patient_dashboard(request):
    patient = getattr(request.user, 'patient_profile', None)
    if not patient:
        patient = Patient.objects.create(user=request.user)

    appointments = patient.appointments.select_related('doctor__user', 'department').all()
    prescriptions = patient.prescriptions.select_related('doctor__user', 'appointment').prefetch_related('items').all()
    bills = patient.bills.select_related('appointment').all()
    reminders = patient.medicine_reminders.filter(is_active=True).filter(
        Q(end_date__isnull=True) | Q(end_date__gte=timezone.localdate())
    )
    lab_orders = patient.lab_orders.select_related('ordered_by__user').all()
    notifications = request.user.notifications.all()[:10]
    weekly_summaries = patient.weekly_summaries.all()
    medical_reports = patient.medical_reports.all()
    follow_up_responses = patient.follow_up_responses.select_related(
        'doctor__user',
        'appointment__doctor__user',
    ).all()

    two_dp = Decimal('0.01')
    total_billed = (bills.aggregate(total=Sum('total_amount'))['total'] or Decimal('0.00')).quantize(two_dp)
    total_paid = (bills.filter(status=Bill.STATUS_PAID).aggregate(total=Sum('total_amount'))['total'] or Decimal('0.00')).quantize(two_dp)
    total_due = (bills.filter(status=Bill.STATUS_UNPAID).aggregate(total=Sum('total_amount'))['total'] or Decimal('0.00')).quantize(two_dp)
    upcoming_count = appointments.filter(status__in=[Appointment.STATUS_PENDING, Appointment.STATUS_CONFIRMED]).count()

    return render(request, 'hospital/patient_dashboard.html', {
        'patient': patient,
        'appointments': appointments,
        'prescriptions': prescriptions,
        'bills': bills,
        'total_billed': total_billed,
        'total_paid': total_paid,
        'total_due': total_due,
        'upcoming_count': upcoming_count,
        'reminders': reminders,
        'lab_orders': lab_orders,
        'notifications': notifications,
        'health_entry_form': HealthJournalEntryForm(),
        'report_upload_form': MedicalReportUploadForm(),
        'follow_up_form': FollowUpForm(patient=patient),
        'weekly_summaries': weekly_summaries,
        'medical_reports': medical_reports,
        'follow_up_responses': follow_up_responses,
    })


@role_required(User.ROLE_PATIENT)
def health_journal_entry_add(request):
    if request.method != 'POST':
        return redirect('patient_dashboard')
    patient = get_object_or_404(Patient, user=request.user)
    form = HealthJournalEntryForm(request.POST)
    if form.is_valid():
        entry = form.save(commit=False)
        entry.patient = patient
        entry.save()
        messages.success(request, 'Health journal entry saved.')
    else:
        messages.error(request, 'Please check the health journal entry and try again.')
    return redirect('patient_dashboard')


@role_required(User.ROLE_PATIENT)
def health_journal_generate_weekly(request):
    if request.method != 'POST':
        return redirect('patient_dashboard')
    patient = get_object_or_404(Patient, user=request.user)
    today = timezone.localdate()
    week_start = today - timedelta(days=today.weekday())
    week_end = week_start + timedelta(days=6)
    entries = patient.health_entries.filter(
        entry_date__range=(week_start, week_end)
    ).order_by('entry_date')
    if not entries.exists():
        messages.warning(request, 'This week has no health journal entries to summarize.')
        return redirect('patient_dashboard')

    result = summarize_health_entries([
        {
            'date': entry.entry_date,
            'mode': entry.entry_mode,
            'text': entry.entry_text,
        }
        for entry in entries
    ])
    WeeklyHealthSummary.objects.update_or_create(
        patient=patient,
        week_start=week_start,
        defaults={
            'summary': result['summary'],
            'entry_count': entries.count(),
            'summary_method': result['method'],
            'warning': result['warning'],
        },
    )
    if result['warning']:
        messages.warning(request, result['warning'])
    else:
        messages.success(request, 'Weekly health summary generated for your doctor.')
    return redirect('patient_dashboard')


@role_required(User.ROLE_PATIENT)
def health_journal_summary_delete(request, pk):
    if request.method != 'POST':
        return redirect('patient_dashboard')

    summary = get_object_or_404(
        WeeklyHealthSummary,
        pk=pk,
        patient__user=request.user,
    )
    summary.delete()
    messages.success(request, 'Weekly health summary removed.')
    return redirect('patient_dashboard')


def _extract_pdf_text(uploaded_file):
    uploaded_file.seek(0)
    reader = PdfReader(uploaded_file)
    text = '\n'.join(
        page.extract_text() or ''
        for page in reader.pages
    ).strip()
    uploaded_file.seek(0)
    if not text:
        raise ValueError('The PDF does not contain readable text.')
    return text[:12000]


@role_required(User.ROLE_PATIENT)
def medical_report_upload(request):
    if request.method != 'POST':
        return redirect('patient_dashboard')
    patient = get_object_or_404(Patient, user=request.user)
    form = MedicalReportUploadForm(request.POST, request.FILES)
    if not form.is_valid():
        messages.error(request, 'Please upload a valid PDF report under 10 MB.')
        return redirect('patient_dashboard')

    uploaded_file = form.cleaned_data['report_file']
    try:
        extracted_text = _extract_pdf_text(uploaded_file)
    except (PdfReadError, OSError, ValueError, TypeError) as exc:
        messages.error(request, f'Could not read this PDF: {exc}')
        return redirect('patient_dashboard')

    analysis = analyze_medical_report(extracted_text)
    report = form.save(commit=False)
    report.patient = patient
    report.extracted_text = extracted_text
    report.ai_summary = analysis['summary']
    report.analysis_method = analysis['method']
    report.analysis_warning = analysis['warning']
    report.save()
    if analysis['warning']:
        messages.warning(request, analysis['warning'])
    else:
        messages.success(request, 'Medical report analyzed in simple English.')
    return redirect('patient_dashboard')


@role_required(User.ROLE_PATIENT)
def medical_report_delete(request, pk):
    if request.method != 'POST':
        return redirect('patient_dashboard')

    report = get_object_or_404(
        MedicalReport,
        pk=pk,
        patient__user=request.user,
    )
    if report.report_file:
        report.report_file.delete(save=False)
    report.delete()
    messages.success(request, 'Medical report removed.')
    return redirect('patient_dashboard')


def _follow_up_requires_doctor_review(health_status, medicine_issue, wants_appointment):
    concern_words = (
        'chest pain', 'breathing', 'unconscious', 'severe', 'blood',
        'vomiting', 'dizziness', 'છાતી', 'શ્વાસ', 'ગંભીર', 'બેહોશ',
        'ઉલટી', 'ચક્કર', 'લોહી',
    )
    text = f'{health_status} {medicine_issue}'.lower()
    return (
        wants_appointment
        or bool(medicine_issue.strip())
        or any(word in text for word in concern_words)
    )


@role_required(User.ROLE_PATIENT)
def follow_up_submit(request):
    if request.method != 'POST':
        return redirect('patient_dashboard')
    patient = get_object_or_404(Patient, user=request.user)
    form = FollowUpForm(request.POST, patient=patient)
    if not form.is_valid():
        messages.error(request, 'Please select a completed appointment and answer the follow-up questions.')
        return redirect('patient_dashboard')

    follow_up = form.save(commit=False)
    follow_up.patient = patient
    result = generate_follow_up_response(
        follow_up.health_status,
        follow_up.medicine_issue,
        follow_up.wants_appointment,
    )
    follow_up.ai_response = result['response']
    follow_up.requires_doctor_review = _follow_up_requires_doctor_review(
        follow_up.health_status,
        follow_up.medicine_issue,
        follow_up.wants_appointment,
    )
    follow_up.save()

    if follow_up.requires_doctor_review:
        doctor = follow_up.doctor
        _create_notification(
            doctor.user,
            f'Patient follow-up needs review: {patient.user.get_display_name()}',
            reverse('doctor_dashboard'),
        )
        follow_up.doctor_notified_at = timezone.now()
        follow_up.save(update_fields=['doctor_notified_at'])
        messages.success(request, 'Follow-up saved and sent to your doctor for review.')
    else:
        messages.success(request, 'Follow-up saved. Your doctor will see it in the patient care updates.')
    if result['warning']:
        messages.warning(request, result['warning'])
    return redirect('patient_dashboard')


@role_required(User.ROLE_PATIENT)
def follow_up_delete(request, pk):
    if request.method != 'POST':
        return redirect('patient_dashboard')

    follow_up = get_object_or_404(
        FollowUpResponse,
        pk=pk,
        patient__user=request.user,
    )
    follow_up.delete()
    messages.success(request, 'Follow-up response removed.')
    return redirect('patient_dashboard')


@role_required(User.ROLE_PATIENT)
def patient_cancel_appointment(request, pk):
    if request.method == 'POST':
        patient = get_object_or_404(Patient, user=request.user)
        appointment = get_object_or_404(Appointment, pk=pk, patient=patient)
        if appointment.status in (Appointment.STATUS_PENDING, Appointment.STATUS_CONFIRMED):
            appointment.status = Appointment.STATUS_CANCELLED
            appointment.save(update_fields=['status'])
            messages.info(request, f'Appointment {appointment.appointment_number} has been cancelled.')
        else:
            messages.warning(request, 'Only pending or confirmed appointments can be cancelled.')
    return redirect('patient_dashboard')


def _render_patient_doctor_chat(request, conversation, other_person):
    chat_messages = list(
        conversation.messages.select_related('sender').order_by('-created_at')[:100]
    )
    chat_messages.reverse()
    return render(request, 'hospital/patient_doctor_chat.html', {
        'conversation': conversation,
        'chat_messages': chat_messages,
        'other_person': other_person,
        'socket_path': f'/ws/chat/{conversation.pk}/',
        'chat_label': 'Patient ↔ Doctor',
    })


@role_required(User.ROLE_PATIENT)
def patient_doctor_chat(request, doctor_id):
    patient = get_object_or_404(Patient, user=request.user)
    doctor = get_object_or_404(Doctor.objects.select_related('user'), pk=doctor_id)
    if not Appointment.objects.filter(patient=patient, doctor=doctor).exists():
        messages.error(request, 'You can chat only with a doctor you have an appointment with.')
        return redirect('patient_dashboard')

    conversation, _ = PatientDoctorConversation.objects.get_or_create(
        patient=patient,
        doctor=doctor,
    )
    return _render_patient_doctor_chat(request, conversation, f"Dr. {doctor.user.get_display_name()}")


@role_required(User.ROLE_DOCTOR)
def doctor_patient_chat(request, patient_id):
    doctor = get_object_or_404(Doctor, user=request.user)
    patient = get_object_or_404(Patient.objects.select_related('user'), pk=patient_id)
    if not Appointment.objects.filter(patient=patient, doctor=doctor).exists():
        messages.error(request, 'You can chat only with a patient assigned to your appointments.')
        return redirect('doctor_dashboard')

    conversation, _ = PatientDoctorConversation.objects.get_or_create(
        patient=patient,
        doctor=doctor,
    )
    return _render_patient_doctor_chat(request, conversation, patient.user.get_display_name())


def _render_admin_patient_chat(request, conversation, other_person):
    chat_messages = list(
        conversation.messages.select_related('sender').order_by('-created_at')[:100]
    )
    chat_messages.reverse()
    return render(request, 'hospital/patient_doctor_chat.html', {
        'conversation': conversation,
        'chat_messages': chat_messages,
        'other_person': other_person,
        'socket_path': f'/ws/admin-chat/{conversation.pk}/',
        'chat_label': 'Patient ↔ Admin',
    })


@role_required(User.ROLE_PATIENT)
def patient_admin_chat(request):
    patient = get_object_or_404(Patient, user=request.user)
    admin_user = User.objects.filter(role=User.ROLE_ADMIN).order_by('pk').first()
    if not admin_user:
        messages.error(request, 'No admin account is available for live chat.')
        return redirect('patient_dashboard')

    conversation, _ = AdminPatientConversation.objects.get_or_create(
        patient=patient,
        admin=admin_user,
    )
    return _render_admin_patient_chat(request, conversation, admin_user.get_display_name())


@role_required(User.ROLE_ADMIN)
def admin_patient_chat(request, patient_id):
    patient = get_object_or_404(Patient.objects.select_related('user'), pk=patient_id)
    conversation, _ = AdminPatientConversation.objects.get_or_create(
        patient=patient,
        admin=request.user,
    )
    return _render_admin_patient_chat(request, conversation, patient.user.get_display_name())


@role_required(User.ROLE_PATIENT)
def medicine_reminder_add(request):
    patient = get_object_or_404(Patient, user=request.user)
    if request.method == 'POST':
        form = MedicineReminderForm(request.POST)
        if form.is_valid():
            reminder = form.save(commit=False)
            reminder.patient = patient
            reminder.save()
            messages.success(request, 'Medicine reminder saved. Keep your dashboard open to receive browser reminders.')
            return redirect('patient_dashboard')
    else:
        form = MedicineReminderForm()
    return render(request, 'hospital/medicine_reminder_form.html', {'form': form})


@role_required(User.ROLE_PATIENT)
def medicine_reminder_toggle(request, pk):
    if request.method == 'POST':
        reminder = get_object_or_404(MedicineReminder, pk=pk, patient__user=request.user)
        reminder.is_active = not reminder.is_active
        reminder.save(update_fields=['is_active'])
        messages.success(
            request,
            f'Reminder for {reminder.medicine_name} {"enabled" if reminder.is_active else "paused"}.',
        )
    return redirect('patient_dashboard')


@role_required(User.ROLE_PATIENT)
def notification_mark_read(request, pk):
    if request.method == 'POST':
        notification = get_object_or_404(Notification, pk=pk, user=request.user)
        notification.is_read = True
        notification.save(update_fields=['is_read'])
    return redirect(notification.url or 'patient_dashboard')


@role_required(User.ROLE_PATIENT)
def doctor_review_add(request, appointment_id):
    patient = get_object_or_404(Patient, user=request.user)
    appointment = get_object_or_404(
        Appointment,
        pk=appointment_id,
        patient=patient,
        status=Appointment.STATUS_COMPLETED,
    )
    if request.method == 'POST':
        if hasattr(appointment, 'review'):
            messages.info(request, 'You have already reviewed this appointment.')
            return redirect('patient_dashboard')
        form = DoctorReviewForm(request.POST)
        if form.is_valid():
            review = form.save(commit=False)
            review.appointment = appointment
            review.patient = patient
            review.doctor = appointment.doctor
            review.save()
            messages.success(request, 'Thank you for reviewing your doctor.')
        else:
            messages.error(request, 'Please choose a valid rating before submitting your review.')
    return redirect('patient_dashboard')


# ---------------------------------------------------------------------------
# Doctor Dashboard & Prescription Management
# ---------------------------------------------------------------------------

@role_required(User.ROLE_DOCTOR)
def doctor_dashboard(request):
    doctor = getattr(request.user, 'doctor_profile', None)
    if not doctor:
        messages.error(request, 'Doctor profile is not configured. Contact Admin.')
        return redirect('home')

    today = timezone.localdate()
    appointments = doctor.appointments.select_related('patient__user', 'department').all()
    today_appointments = appointments.filter(appointment_date=today)
    prescriptions = doctor.prescriptions.select_related('patient__user', 'appointment').prefetch_related('items').all()
    lab_orders = doctor.lab_orders.select_related('patient__user', 'ordered_by__user').all()
    weekly_summaries = WeeklyHealthSummary.objects.filter(
        patient__appointments__doctor=doctor
    ).distinct().select_related('patient__user').order_by('-week_start')[:20]
    medical_reports = MedicalReport.objects.filter(
        patient__appointments__doctor=doctor
    ).distinct().select_related('patient__user').order_by('-created_at')[:20]
    follow_up_responses = FollowUpResponse.objects.filter(
        Q(doctor=doctor) | Q(appointment__doctor=doctor)
    ).distinct().select_related(
        'doctor__user',
        'patient__user',
        'appointment__doctor__user',
    ).order_by('-created_at')[:20]

    stats = {
        'total_appointments': appointments.count(),
        'today_count': today_appointments.count(),
        'pending_count': appointments.filter(status=Appointment.STATUS_PENDING).count(),
        'completed_count': appointments.filter(status=Appointment.STATUS_COMPLETED).count(),
        'prescriptions_count': prescriptions.count(),
    }

    return render(request, 'hospital/doctor_dashboard.html', {
        'doctor': doctor,
        'appointments': appointments,
        'today_appointments': today_appointments,
        'prescriptions': prescriptions,
        'lab_orders': lab_orders,
        'weekly_summaries': weekly_summaries,
        'medical_reports': medical_reports,
        'follow_up_responses': follow_up_responses,
        'stats': stats,
        'today': today,
    })


@role_required(User.ROLE_DOCTOR)
def doctor_lab_report_detail(request, order_id):
    doctor = get_object_or_404(Doctor, user=request.user)
    order = get_object_or_404(
        LabTestOrder.objects.select_related('patient__user', 'ordered_by__user'),
        pk=order_id,
        ordered_by=doctor,
    )

    return render(request, 'hospital/admin_lab_report_detail.html', {
        'patient': order.patient,
        'orders': [order],
        'ordered_by': order.ordered_by,
        'report_number': f"LR-{order.pk:06d}",
        'generated_at': order.ordered_at,
        'back_url': reverse('doctor_dashboard'),
        'back_label': 'Back to Doctor Dashboard',
    })


@role_required(User.ROLE_DOCTOR, User.ROLE_ADMIN)
def update_appointment_status(request, pk):
    if request.method == 'POST':
        appointment = get_object_or_404(Appointment, pk=pk)
        if request.user.is_doctor_role:
            doctor = get_object_or_404(Doctor, user=request.user)
            if appointment.doctor != doctor:
                messages.error(request, 'You can only update your own appointments.')
                return redirect('doctor_dashboard')

        new_status = request.POST.get('status')
        valid_statuses = {choice[0] for choice in Appointment.STATUS_CHOICES}
        if new_status in valid_statuses:
            appointment.status = new_status
            appointment.save(update_fields=['status'])
            _create_notification(
                appointment.patient.user,
                f'Appointment {appointment.appointment_number} is now {new_status}.',
                reverse('patient_dashboard'),
            )
            messages.success(request, f'Appointment {appointment.appointment_number} marked as {new_status}.')

    if request.user.is_admin_role:
        return redirect('admin_dashboard')
    return redirect('doctor_dashboard')


@role_required(User.ROLE_DOCTOR)
def doctor_toggle_availability(request):
    if request.method == 'POST':
        doctor = get_object_or_404(Doctor, user=request.user)
        doctor.is_available = not doctor.is_available
        doctor.save(update_fields=['is_available'])
        status_label = 'Available' if doctor.is_available else 'Unavailable'
        messages.info(request, f'Your consultation availability is now set to: {status_label}.')
    return redirect('doctor_dashboard')


@role_required(User.ROLE_DOCTOR)
def write_prescription(request, appointment_id):
    doctor = get_object_or_404(Doctor, user=request.user)
    appointment = get_object_or_404(Appointment, pk=appointment_id, doctor=doctor)
    existing = getattr(appointment, 'prescription', None)

    if request.method == 'POST':
        form = PrescriptionForm(request.POST, instance=existing)
        med_names = request.POST.getlist('medicine_name')
        dosages = request.POST.getlist('dosage')
        frequencies = request.POST.getlist('frequency')
        durations = request.POST.getlist('duration')
        instructions_list = request.POST.getlist('instructions')

        medicines = []
        for idx, name in enumerate(med_names):
            clean_name = name.strip()
            if clean_name:
                medicines.append({
                    'medicine_name': clean_name,
                    'dosage': dosages[idx].strip() if idx < len(dosages) else '',
                    'frequency': frequencies[idx].strip() if idx < len(frequencies) else '',
                    'duration': durations[idx].strip() if idx < len(durations) else '',
                    'instructions': instructions_list[idx].strip() if idx < len(instructions_list) else '',
                })

        if form.is_valid():
            if not medicines:
                messages.error(request, 'Please add at least one medicine to the prescription.')
            else:
                with transaction.atomic():
                    prescription = form.save(commit=False)
                    prescription.appointment = appointment
                    prescription.patient = appointment.patient
                    prescription.doctor = doctor
                    prescription.save()

                    prescription.items.all().delete()
                    for med in medicines:
                        PrescriptionItem.objects.create(prescription=prescription, **med)

                    if appointment.status != Appointment.STATUS_COMPLETED:
                        appointment.status = Appointment.STATUS_COMPLETED
                        appointment.save(update_fields=['status'])

                _create_notification(
                    appointment.patient.user,
                    f'A new prescription is available for appointment {appointment.appointment_number}.',
                    reverse('prescription_detail', args=[prescription.pk]),
                )
                messages.success(request, f'Prescription saved for {appointment.patient.user.get_display_name()}.')
                return redirect('prescription_detail', pk=prescription.pk)
    else:
        form = PrescriptionForm(instance=existing)

    existing_items = list(existing.items.all()) if existing else []
    return render(request, 'hospital/write_prescription.html', {
        'form': form,
        'appointment': appointment,
        'existing': existing,
        'existing_items': existing_items,
    })


@role_required(User.ROLE_ADMIN)
def emergency_registration_add(request):
    if request.method == 'POST':
        form = EmergencyRegistrationForm(request.POST)
        if form.is_valid():
            registration = form.save(commit=False)
            registration.registered_by = request.user
            registration.save()
            messages.success(request, f'Emergency patient {registration.patient_name} registered.')
            return redirect('emergency_registration_add')
    else:
        form = EmergencyRegistrationForm()
    recent_registrations = EmergencyRegistration.objects.all()[:20]
    return render(request, 'hospital/emergency_registration_form.html', {
        'form': form,
        'recent_registrations': recent_registrations,
    })


# ---------------------------------------------------------------------------
# Admin Dashboard & Management CRUD
# ---------------------------------------------------------------------------

def _lab_test_groups():
    return [
        {
            'category': 'Blood Tests',
            'icon': 'bi-droplet',
            'tests': [
                {'name': 'Complete Blood Count (CBC)', 'value': 'CBC', 'key': 'cbc'},
                {'name': 'Blood Sugar - Fasting', 'value': 'Fasting Blood Sugar', 'key': 'fasting-blood-sugar'},
                {'name': 'Blood Sugar - Random', 'value': 'Random Blood Sugar', 'key': 'random-blood-sugar'},
                {'name': 'HbA1c', 'value': 'HbA1c', 'key': 'hba1c'},
                {'name': 'Lipid Profile', 'value': 'Lipid Profile', 'key': 'lipid-profile'},
                {'name': 'Liver Function Test', 'value': 'Liver Function Test', 'key': 'liver-function-test'},
                {'name': 'Kidney Function Test', 'value': 'Kidney Function Test', 'key': 'kidney-function-test'},
            ],
        },
        {
            'category': 'Special Tests',
            'icon': 'bi-clipboard2-pulse',
            'tests': [
                {'name': 'Thyroid Profile (T3, T4, TSH)', 'value': 'Thyroid Profile', 'key': 'thyroid-profile'},
                {'name': 'Vitamin D', 'value': 'Vitamin D', 'key': 'vitamin-d'},
                {'name': 'Vitamin B12', 'value': 'Vitamin B12', 'key': 'vitamin-b12'},
                {'name': 'C-Reactive Protein (CRP)', 'value': 'CRP', 'key': 'crp'},
                {'name': 'Erythrocyte Sedimentation Rate', 'value': 'ESR', 'key': 'esr'},
                {'name': 'Uric Acid', 'value': 'Uric Acid', 'key': 'uric-acid'},
            ],
        },
        {
            'category': 'Urine & Imaging',
            'icon': 'bi-file-medical',
            'tests': [
                {'name': 'Urine Routine & Microscopy', 'value': 'Urine Routine', 'key': 'urine-routine'},
                {'name': 'ECG', 'value': 'ECG', 'key': 'ecg'},
                {'name': 'Chest X-Ray', 'value': 'Chest X-Ray', 'key': 'chest-x-ray'},
                {'name': 'Ultrasound Abdomen', 'value': 'Ultrasound Abdomen', 'key': 'ultrasound-abdomen'},
            ],
        },
    ]


@role_required(User.ROLE_ADMIN)
def admin_dashboard(request):
    tab = request.GET.get('tab', 'overview')
    departments = Department.objects.annotate(doctor_count=Count('doctors')).all()
    doctors = Doctor.objects.select_related('user', 'department').all()
    patients = Patient.objects.select_related('user').all()
    appointments = Appointment.objects.select_related('patient__user', 'doctor__user', 'department').all()
    bills = Bill.objects.select_related('patient__user', 'appointment').all()
    prescriptions = Prescription.objects.select_related('patient__user', 'doctor__user', 'appointment').prefetch_related('items').all()
    messages_list = ContactMessage.objects.all()

    paid_revenue = bills.filter(status=Bill.STATUS_PAID).aggregate(total=Sum('total_amount'))['total'] or Decimal('0.00')
    unpaid_revenue = bills.filter(status=Bill.STATUS_UNPAID).aggregate(total=Sum('total_amount'))['total'] or Decimal('0.00')

    stats = {
        'departments_count': departments.count(),
        'doctors_count': doctors.count(),
        'patients_count': patients.count(),
        'appointments_count': appointments.count(),
        'pending_appointments': appointments.filter(status=Appointment.STATUS_PENDING).count(),
        'paid_revenue': paid_revenue,
        'unpaid_revenue': unpaid_revenue,
        'unread_messages': messages_list.filter(is_resolved=False).count(),
    }

    today = timezone.localdate()
    initial_start = today.replace(day=1)
    filter_data = {
        'start_date': initial_start.isoformat(),
        'end_date': today.isoformat(),
    }
    filter_data.update(request.GET.dict())
    analytics_form = AnalyticsFilterForm(filter_data)
    analytics = None

    if tab == 'analytics' and analytics_form.is_valid():
        start_date = analytics_form.cleaned_data['start_date']
        end_date = analytics_form.cleaned_data['end_date']
        filtered_appointments = Appointment.objects.filter(
            appointment_date__gte=start_date,
            appointment_date__lte=end_date,
        )
        filtered_bills = Bill.objects.filter(
            created_at__date__gte=start_date,
            created_at__date__lte=end_date,
        )
        appointment_stats = filtered_appointments.aggregate(
            total=Count('id'),
            completed=Count('id', filter=Q(status=Appointment.STATUS_COMPLETED)),
            pending=Count('id', filter=Q(status=Appointment.STATUS_PENDING)),
            cancelled=Count('id', filter=Q(status=Appointment.STATUS_CANCELLED)),
        )
        department_rows = list(
            filtered_appointments.order_by()
            .values('department__name')
            .annotate(
                appointments=Count('id'),
                completed=Count('id', filter=Q(status=Appointment.STATUS_COMPLETED)),
                pending=Count('id', filter=Q(status=Appointment.STATUS_PENDING)),
                cancelled=Count('id', filter=Q(status=Appointment.STATUS_CANCELLED)),
            )
            .order_by('-appointments', 'department__name')
        )
        max_department_appointments = max(
            (row['appointments'] for row in department_rows),
            default=0,
        )
        for row in department_rows:
            row['department_name'] = row.pop('department__name') or 'Unassigned'
            row['bar_percent'] = round(
                row['appointments'] * 100 / max_department_appointments,
                1,
            ) if max_department_appointments else 0

        monthly_rows = list(
            filtered_appointments.order_by()
            .annotate(month=TruncMonth('appointment_date'))
            .values('month')
            .annotate(appointments=Count('id'))
            .order_by('month')
        )
        max_monthly_appointments = max(
            (row['appointments'] for row in monthly_rows),
            default=0,
        )
        for row in monthly_rows:
            row['label'] = row['month'].strftime('%b %Y')
            row['bar_percent'] = round(
                row['appointments'] * 100 / max_monthly_appointments,
                1,
            ) if max_monthly_appointments else 0

        bill_stats = filtered_bills.aggregate(
            paid_count=Count('id', filter=Q(status=Bill.STATUS_PAID)),
            unpaid_count=Count('id', filter=Q(status=Bill.STATUS_UNPAID)),
            paid_revenue=Sum('total_amount', filter=Q(status=Bill.STATUS_PAID)),
            outstanding=Sum('total_amount', filter=Q(status=Bill.STATUS_UNPAID)),
        )
        analytics = {
            'start_date': start_date,
            'end_date': end_date,
            'appointments': appointment_stats['total'],
            'completed_appointments': appointment_stats['completed'],
            'pending_appointments': appointment_stats['pending'],
            'cancelled_appointments': appointment_stats['cancelled'],
            'new_patients': Patient.objects.filter(
                created_at__date__gte=start_date,
                created_at__date__lte=end_date,
            ).count(),
            'departments': department_rows,
            'monthly_trend': monthly_rows,
            'paid_bills': bill_stats['paid_count'],
            'unpaid_bills': bill_stats['unpaid_count'],
            'paid_revenue': bill_stats['paid_revenue'] or Decimal('0.00'),
            'outstanding': bill_stats['outstanding'] or Decimal('0.00'),
        }

        if request.GET.get('export') == 'csv':
            response = HttpResponse(content_type='text/csv; charset=utf-8')
            response.write('\ufeff')
            writer = csv.writer(response)
            writer.writerow(['CarePlus Hospital Analytics Report'])
            writer.writerow(['Period', start_date.isoformat(), end_date.isoformat()])
            writer.writerow([])
            writer.writerow(['Metric', 'Value'])
            writer.writerow(['Appointments', analytics['appointments']])
            writer.writerow(['Completed appointments', analytics['completed_appointments']])
            writer.writerow(['Pending appointments', analytics['pending_appointments']])
            writer.writerow(['Cancelled appointments', analytics['cancelled_appointments']])
            writer.writerow(['New patients', analytics['new_patients']])
            writer.writerow(['Paid revenue', f"{analytics['paid_revenue']:.2f}"])
            writer.writerow(['Outstanding bills', f"{analytics['outstanding']:.2f}"])
            writer.writerow([])
            writer.writerow(['Department', 'Appointments', 'Completed', 'Pending', 'Cancelled'])
            for row in department_rows:
                department_name = row['department_name']
                if department_name.startswith(('=', '+', '-', '@', '\t', '\r')):
                    department_name = f"'{department_name}"
                writer.writerow([
                    department_name,
                    row['appointments'],
                    row['completed'],
                    row['pending'],
                    row['cancelled'],
                ])
            response['Content-Disposition'] = (
                f'attachment; filename="careplus-analytics-{start_date.isoformat()}-{end_date.isoformat()}.csv"'
            )
            return response

    return render(request, 'hospital/admin_dashboard.html', {
        'tab': tab,
        'stats': stats,
        'departments': departments,
        'doctors': doctors,
        'patients': patients,
        'appointments': appointments,
        'bills': bills,
        'prescriptions': prescriptions,
        'messages_list': messages_list,
        'analytics_form': analytics_form,
        'analytics': analytics,
    })


@role_required(User.ROLE_ADMIN)
def admin_lab_report_generate(request):
    patients = Patient.objects.select_related('user').all()
    doctors = Doctor.objects.select_related('user', 'department').all()
    test_groups = _lab_test_groups()
    test_catalog = {
        test['value']: test['name']
        for group in test_groups
        for test in group['tests']
    }

    if request.method == 'POST':
        patient_id = request.POST.get('patient')
        doctor_id = request.POST.get('doctor')
        selected_tests = request.POST.getlist('test_names')
        patient = Patient.objects.filter(pk=patient_id).select_related('user').first()
        doctor = Doctor.objects.filter(pk=doctor_id).select_related('user').first()

        if not patient:
            messages.error(request, 'Please select a valid patient.')
        elif not doctor:
            messages.error(request, 'Please select a valid doctor.')
        elif not selected_tests:
            messages.error(request, 'Please select at least one lab test.')
        elif any(test_value not in test_catalog for test_value in selected_tests):
            messages.error(request, 'One or more selected lab tests are invalid.')
        else:
            created_orders = []
            with transaction.atomic():
                for test_value in selected_tests:
                    result_key = slugify(test_value)
                    created_orders.append(LabTestOrder.objects.create(
                        patient=patient,
                        ordered_by=doctor,
                        test_name=test_catalog[test_value],
                        status=LabTestOrder.STATUS_READY,
                        result=request.POST.get(f'result_{result_key}', '').strip(),
                    ))

            order_ids = ','.join(str(order.pk) for order in created_orders)
            messages.success(request, f'Lab report generated for {patient.user.get_display_name()}.')
            return redirect(f"{reverse('admin_lab_report_detail', args=[patient.pk])}?ids={order_ids}")

    return render(request, 'hospital/admin_lab_report_generate.html', {
        'patients': patients,
        'doctors': doctors,
        'lab_tests': test_groups,
        'selected_patient_id': request.POST.get('patient', ''),
        'selected_doctor_id': request.POST.get('doctor', ''),
        'selected_test_values': request.POST.getlist('test_names'),
    })


@role_required(User.ROLE_ADMIN)
def admin_lab_report_detail(request, patient_id):
    patient = get_object_or_404(Patient.objects.select_related('user'), pk=patient_id)
    raw_ids = request.GET.get('ids', '')
    try:
        order_ids = [int(value) for value in raw_ids.split(',') if value.strip()]
    except ValueError:
        order_ids = []

    orders = list(
        LabTestOrder.objects.filter(
            pk__in=order_ids,
            patient=patient,
        ).select_related('patient__user', 'ordered_by__user')
    )
    order_map = {order.pk: order for order in orders}
    orders = [order_map[order_id] for order_id in order_ids if order_id in order_map]

    if not orders:
        messages.error(request, 'The requested lab report could not be found.')
        return redirect('admin_lab_report_generate')

    return render(request, 'hospital/admin_lab_report_detail.html', {
        'patient': patient,
        'orders': orders,
        'ordered_by': orders[0].ordered_by,
        'report_number': f"LR-{orders[0].pk:06d}",
        'generated_at': orders[0].ordered_at,
        'back_url': reverse('admin_lab_report_generate'),
        'back_label': 'Generate Another Report',
    })


@role_required(User.ROLE_ADMIN)
def admin_department_save(request, pk=None):
    dept = get_object_or_404(Department, pk=pk) if pk else None
    if request.method == 'POST':
        form = DepartmentForm(request.POST, instance=dept)
        if form.is_valid():
            saved = form.save()
            messages.success(request, f'Department "{saved.name}" saved successfully.')
            return redirect('/dashboard/admin/?tab=departments')
    else:
        form = DepartmentForm(instance=dept)
    return render(request, 'hospital/admin_form.html', {
        'form': form,
        'title': 'Edit Department' if dept else 'Add New Department',
        'back_url': '/dashboard/admin/?tab=departments',
    })


@role_required(User.ROLE_ADMIN)
def admin_beds(request, pk=None):
    bed = get_object_or_404(Bed, pk=pk) if pk else None
    if request.method == 'POST':
        form = BedForm(request.POST, instance=bed)
        if form.is_valid():
            saved = form.save()
            action = 'updated' if bed else 'added'
            messages.success(request, f'Bed {saved.bed_number} {action} successfully.')
            return redirect('admin_beds')
    else:
        form = BedForm(instance=bed)

    return render(request, 'hospital/admin_beds.html', {
        'form': form,
        'beds': Bed.objects.all(),
        'editing_bed': bed,
    })


@role_required(User.ROLE_ADMIN)
def admin_bed_delete(request, pk):
    if request.method == 'POST':
        bed = get_object_or_404(Bed, pk=pk)
        bed_number = bed.bed_number
        bed.delete()
        messages.info(request, f'Bed {bed_number} deleted.')
    return redirect('admin_beds')


@role_required(User.ROLE_ADMIN)
def admin_department_delete(request, pk):
    if request.method == 'POST':
        dept = get_object_or_404(Department, pk=pk)
        name = dept.name
        dept.delete()
        messages.info(request, f'Department "{name}" deleted.')
    return redirect('/dashboard/admin/?tab=departments')


@role_required(User.ROLE_ADMIN)
def admin_doctor_save(request, pk=None):
    doctor = get_object_or_404(Doctor, pk=pk) if pk else None
    if request.method == 'POST':
        form = DoctorAdminForm(request.POST, instance=doctor)
        if form.is_valid():
            cd = form.cleaned_data
            with transaction.atomic():
                if doctor:
                    user = doctor.user
                    user.first_name = cd['first_name']
                    user.last_name = cd['last_name']
                    user.username = cd['username']
                    user.email = cd['email']
                    user.phone = cd.get('phone', '')
                    if cd.get('password'):
                        user.set_password(cd['password'])
                    user.save()

                    doctor.department = cd['department']
                    doctor.specialization = cd['specialization']
                    doctor.qualification = cd['qualification']
                    doctor.experience_years = cd['experience_years']
                    doctor.consultation_fee = cd['consultation_fee']
                    doctor.available_days = cd['available_days']
                    doctor.available_time = cd['available_time']
                    doctor.bio = cd.get('bio', '')
                    doctor.is_available = cd.get('is_available', True)
                    doctor.save()
                else:
                    user = User.objects.create_user(
                        username=cd['username'],
                        email=cd['email'],
                        password=cd['password'],
                        first_name=cd['first_name'],
                        last_name=cd['last_name'],
                        role=User.ROLE_DOCTOR,
                        phone=cd.get('phone', ''),
                    )
                    Doctor.objects.create(
                        user=user,
                        department=cd['department'],
                        specialization=cd['specialization'],
                        qualification=cd['qualification'],
                        experience_years=cd['experience_years'],
                        consultation_fee=cd['consultation_fee'],
                        available_days=cd['available_days'],
                        available_time=cd['available_time'],
                        bio=cd.get('bio', ''),
                        is_available=cd.get('is_available', True),
                    )
            messages.success(request, f'Doctor "Dr. {cd["first_name"]} {cd["last_name"]}" saved successfully.')
            return redirect('/dashboard/admin/?tab=doctors')
    else:
        form = DoctorAdminForm(instance=doctor)
    return render(request, 'hospital/admin_form.html', {
        'form': form,
        'title': 'Edit Doctor' if doctor else 'Add New Doctor',
        'back_url': '/dashboard/admin/?tab=doctors',
    })


@role_required(User.ROLE_ADMIN)
def admin_doctor_delete(request, pk):
    if request.method == 'POST':
        doctor = get_object_or_404(Doctor, pk=pk)
        name = doctor.user.get_display_name()
        doctor.user.delete()
        messages.info(request, f'Dr. {name} removed from system.')
    return redirect('/dashboard/admin/?tab=doctors')


@role_required(User.ROLE_ADMIN)
def admin_patient_save(request, pk=None):
    patient = get_object_or_404(Patient, pk=pk) if pk else None
    if request.method == 'POST':
        form = PatientAdminForm(request.POST, instance=patient)
        if form.is_valid():
            cd = form.cleaned_data
            with transaction.atomic():
                if patient:
                    user = patient.user
                    user.first_name = cd['first_name']
                    user.last_name = cd['last_name']
                    user.username = cd['username']
                    user.email = cd['email']
                    user.phone = cd.get('phone', '')
                    user.address = cd.get('address', '')
                    if cd.get('password'):
                        user.set_password(cd['password'])
                    user.save()

                    patient.date_of_birth = cd.get('date_of_birth')
                    patient.gender = cd['gender']
                    patient.blood_group = cd['blood_group']
                    patient.emergency_contact = cd.get('emergency_contact', '')
                    patient.medical_history = cd.get('medical_history', '')
                    patient.save()
                else:
                    user = User.objects.create_user(
                        username=cd['username'],
                        email=cd['email'],
                        password=cd['password'],
                        first_name=cd['first_name'],
                        last_name=cd['last_name'],
                        role=User.ROLE_PATIENT,
                        phone=cd.get('phone', ''),
                        address=cd.get('address', ''),
                    )
                    Patient.objects.create(
                        user=user,
                        date_of_birth=cd.get('date_of_birth'),
                        gender=cd['gender'],
                        blood_group=cd['blood_group'],
                        emergency_contact=cd.get('emergency_contact', ''),
                        medical_history=cd.get('medical_history', ''),
                    )
            messages.success(request, f'Patient "{cd["first_name"]} {cd["last_name"]}" saved successfully.')
            return redirect('/dashboard/admin/?tab=patients')
    else:
        form = PatientAdminForm(instance=patient)
    return render(request, 'hospital/admin_form.html', {
        'form': form,
        'title': 'Edit Patient' if patient else 'Register New Patient',
        'back_url': '/dashboard/admin/?tab=patients',
    })


@role_required(User.ROLE_ADMIN)
def admin_patient_delete(request, pk):
    if request.method == 'POST':
        patient = get_object_or_404(Patient, pk=pk)
        name = patient.user.get_display_name()
        patient.user.delete()
        messages.info(request, f'Patient "{name}" removed from system.')
    return redirect('/dashboard/admin/?tab=patients')


@role_required(User.ROLE_ADMIN)
def admin_prescription_delete(request, pk):
    if request.method == 'POST':
        prescription = get_object_or_404(Prescription, pk=pk)
        prescription.delete()
        messages.info(request, 'Prescription deleted successfully.')
    return redirect('/dashboard/admin/?tab=prescriptions')


@role_required(User.ROLE_ADMIN)
def admin_bill_create(request):
    initial = {}
    appointment_id = request.GET.get('appointment')
    if appointment_id:
        apt = Appointment.objects.select_related('patient', 'doctor').filter(pk=appointment_id).first()
        if apt:
            if hasattr(apt, 'bill'):
                messages.info(request, f'Bill {apt.bill.bill_number} already exists for this appointment.')
                return redirect('bill_detail', pk=apt.bill.pk)
            initial = {
                'patient': apt.patient_id,
                'appointment': apt.pk,
                'consultation_fee': apt.doctor.consultation_fee,
            }

    if request.method == 'POST':
        appointment_id = request.POST.get('appointment')
        if appointment_id:
            existing_bill = Bill.objects.filter(appointment_id=appointment_id).first()
            if existing_bill:
                messages.info(
                    request,
                    f'Bill {existing_bill.bill_number} already exists for this appointment.',
                )
                return redirect('bill_detail', pk=existing_bill.pk)

        form = BillForm(request.POST)
        if form.is_valid():
            bill = form.save(commit=False)
            bill.status = Bill.STATUS_UNPAID
            bill.payment_method = ''
            bill.paid_at = None
            bill.save()
            _create_notification(
                bill.patient.user,
                f'Bill {bill.bill_number} is ready for ₹{bill.total_amount}.',
                reverse('bill_detail', args=[bill.pk]),
            )
            messages.success(request, f'Bill {bill.bill_number} generated successfully (Total: ₹{bill.total_amount}).')
            return redirect('bill_detail', pk=bill.pk)
    else:
        form = BillForm(initial=initial)

    return render(request, 'hospital/bill_form.html', {
        'form': form,
        'title': 'Generate Patient Bill / Invoice',
    })


@role_required(User.ROLE_ADMIN)
def admin_message_resolve(request, pk):
    if request.method == 'POST':
        msg = get_object_or_404(ContactMessage, pk=pk)
        msg.is_resolved = not msg.is_resolved
        msg.save(update_fields=['is_resolved'])
        messages.success(request, 'Inquiry status updated.')
    return redirect('/dashboard/admin/?tab=messages')


# ---------------------------------------------------------------------------
# Shared Detail & Payment Views (Prescription & Billing)
# ---------------------------------------------------------------------------

@login_required
def prescription_detail(request, pk):
    prescription = get_object_or_404(
        Prescription.objects.select_related('patient__user', 'doctor__user', 'doctor__department', 'appointment')
        .prefetch_related('items'),
        pk=pk,
    )
    user = request.user
    allowed = (
        user.is_admin_role
        or (user.is_doctor_role and prescription.doctor.user == user)
        or (user.is_patient_role and prescription.patient.user == user)
    )
    if not allowed:
        messages.error(request, 'You do not have permission to view this prescription.')
        return redirect('dashboard_redirect')

    return render(request, 'hospital/prescription_detail.html', {'prescription': prescription})


@login_required
def bill_detail(request, pk):
    bill = get_object_or_404(
        Bill.objects.select_related('patient__user', 'appointment__doctor__user', 'appointment__department'),
        pk=pk,
    )
    user = request.user
    allowed = user.is_admin_role or (user.is_patient_role and bill.patient.user == user)
    if not allowed:
        messages.error(request, 'You do not have permission to view this invoice.')
        return redirect('dashboard_redirect')

    return render(request, 'hospital/bill_detail.html', {'bill': bill})


@login_required
def pay_bill(request, pk):
    bill = get_object_or_404(Bill, pk=pk)
    user = request.user
    if not (user.is_patient_role and bill.patient.user == user):
        messages.error(request, 'Only the respective patient can pay this bill from the Patient Portal.')
        return redirect('dashboard_redirect')

    if request.method == 'POST':
        if bill.status == Bill.STATUS_PAID:
            messages.info(request, f'Bill {bill.bill_number} is already paid.')
            return redirect('bill_detail', pk=bill.pk)

        method = request.POST.get('payment_method', 'UPI')
        valid_methods = {c[0] for c in Bill.PAYMENT_METHOD_CHOICES}
        if method not in valid_methods:
            method = 'UPI'
        bill.status = Bill.STATUS_PAID
        bill.payment_method = method
        bill.paid_at = timezone.now()
        bill.save()
        _create_notification(
            bill.patient.user,
            f'Bill {bill.bill_number} was marked paid using demo payment mode.',
            reverse('bill_detail', args=[bill.pk]),
        )
        messages.success(request, f'Demo payment recorded for {bill.bill_number} via {method}. No real payment was processed.')
        return redirect('bill_detail', pk=bill.pk)

    return redirect('bill_detail', pk=bill.pk)


def assistant_api(request):
    if request.method != 'POST':
        return JsonResponse({'error': 'POST required'}, status=405)
    try:
        payload = json.loads(request.body.decode('utf-8') or '{}')
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({'error': 'Invalid JSON request.'}, status=400)
    if not isinstance(payload, dict):
        return JsonResponse({'error': 'A JSON object is required.'}, status=400)
    message = payload.get('message', '')
    lang = payload.get('lang', 'en-IN')
    if not isinstance(message, str) or len(message) > 1000:
        return JsonResponse({'error': 'Message must be a string of at most 1000 characters.'}, status=400)
    if lang not in ('en-IN', 'gu-IN', 'hi-IN'):
        lang = 'en-IN'

    client_ip = request.META.get('REMOTE_ADDR', 'unknown')
    rate_key = f"careplus-assistant-{sha256(client_ip.encode('utf-8')).hexdigest()}"
    if not cache.add(rate_key, 1, timeout=60):
        try:
            request_count = cache.incr(rate_key)
        except ValueError:
            cache.set(rate_key, 1, timeout=60)
            request_count = 1
        if request_count > 30:
            return JsonResponse(
                {'error': 'Too many assistant requests. Please wait a minute and try again.', 'code': 'rate_limited'},
                status=429,
            )

    try:
        result = handle_assistant_query(request, message, lang=lang)
    except LLMNotConfiguredError:
        return JsonResponse(
            {
                'error': 'AI answers are not configured. Set OPENAI_API_KEY and restart the server.',
                'code': 'llm_not_configured',
            },
            status=503,
        )
    except LLMProviderError:
        return JsonResponse(
            {
                'error': 'The AI provider could not answer right now. Please try again later.',
                'code': 'llm_unavailable',
            },
            status=503,
        )
    return JsonResponse(result)
