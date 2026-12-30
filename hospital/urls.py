from django.contrib.auth import views as auth_views
from django.urls import path
from . import views

urlpatterns = [
    # Public pages
    path('', views.home, name='home'),
    path('about/', views.about, name='about'),
    path('departments/', views.departments_list, name='departments'),
    path('doctors/', views.doctors_list, name='doctors'),
    path('contact/', views.contact, name='contact'),

    # Registration & Authentication
    path('register/', views.patient_register, name='register'),
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path(
        'password-reset/',
        auth_views.PasswordResetView.as_view(
            template_name='hospital/password_reset_form.html',
            email_template_name='hospital/password_reset_email.txt',
            subject_template_name='hospital/password_reset_subject.txt',
        ),
        name='password_reset',
    ),
    path(
        'password-reset/done/',
        auth_views.PasswordResetDoneView.as_view(
            template_name='hospital/password_reset_done.html',
        ),
        name='password_reset_done',
    ),
    path(
        'password-reset/<uidb64>/<token>/',
        auth_views.PasswordResetConfirmView.as_view(
            template_name='hospital/password_reset_confirm.html',
        ),
        name='password_reset_confirm',
    ),
    path(
        'password-reset/complete/',
        auth_views.PasswordResetCompleteView.as_view(
            template_name='hospital/password_reset_complete.html',
        ),
        name='password_reset_complete',
    ),

    # Appointment Booking & API
    path('appointments/book/', views.book_appointment, name='book_appointment'),
    path('appointments/<int:pk>/status/', views.update_appointment_status, name='update_appointment_status'),
    path('api/doctors-by-department/', views.api_doctors_by_department, name='api_doctors_by_department'),
    path('api/assistant/', views.assistant_api, name='api_assistant'),

    # Role Dashboards & Portal Switcher
    path('dashboard/', views.dashboard_redirect, name='dashboard_redirect'),
    path('dashboard/patient/', views.patient_dashboard, name='patient_dashboard'),
    path('dashboard/patient/appointments/<int:pk>/cancel/', views.patient_cancel_appointment, name='patient_cancel_appointment'),
    path('dashboard/patient/reminders/add/', views.medicine_reminder_add, name='medicine_reminder_add'),
    path('dashboard/patient/reminders/<int:pk>/toggle/', views.medicine_reminder_toggle, name='medicine_reminder_toggle'),
    path('dashboard/patient/notifications/<int:pk>/read/', views.notification_mark_read, name='notification_mark_read'),
    path('dashboard/patient/health-journal/add/', views.health_journal_entry_add, name='health_journal_entry_add'),
    path('dashboard/patient/health-journal/weekly/', views.health_journal_generate_weekly, name='health_journal_generate_weekly'),
    path('dashboard/patient/health-journal/weekly/<int:pk>/delete/', views.health_journal_summary_delete, name='health_journal_summary_delete'),
    path('dashboard/patient/reports/upload/', views.medical_report_upload, name='medical_report_upload'),
    path('dashboard/patient/reports/<int:pk>/delete/', views.medical_report_delete, name='medical_report_delete'),
    path('dashboard/patient/follow-up/', views.follow_up_submit, name='follow_up_submit'),
    path('dashboard/patient/follow-up/<int:pk>/delete/', views.follow_up_delete, name='follow_up_delete'),
    path('dashboard/patient/appointments/<int:appointment_id>/review/', views.doctor_review_add, name='doctor_review_add'),
    path('dashboard/patient/chat/doctor/<int:doctor_id>/', views.patient_doctor_chat, name='patient_doctor_chat'),
    path('dashboard/patient/chat/admin/', views.patient_admin_chat, name='patient_admin_chat'),

    path('dashboard/doctor/', views.doctor_dashboard, name='doctor_dashboard'),
    path('dashboard/doctor/toggle-availability/', views.doctor_toggle_availability, name='doctor_toggle_availability'),
    path('dashboard/doctor/appointments/<int:appointment_id>/prescribe/', views.write_prescription, name='write_prescription'),
    path('dashboard/doctor/lab-reports/<int:order_id>/', views.doctor_lab_report_detail, name='doctor_lab_report_detail'),
    path('dashboard/doctor/chat/patient/<int:patient_id>/', views.doctor_patient_chat, name='doctor_patient_chat'),

    path('dashboard/admin/', views.admin_dashboard, name='admin_dashboard'),
    path('dashboard/admin/lab-reports/generate/', views.admin_lab_report_generate, name='admin_lab_report_generate'),
    path('dashboard/admin/lab-reports/<int:patient_id>/', views.admin_lab_report_detail, name='admin_lab_report_detail'),
    path('dashboard/admin/chat/patient/<int:patient_id>/', views.admin_patient_chat, name='admin_patient_chat'),
    path('dashboard/admin/emergency/add/', views.emergency_registration_add, name='emergency_registration_add'),
    path('dashboard/admin/departments/add/', views.admin_department_save, name='admin_department_add'),
    path('dashboard/admin/departments/<int:pk>/edit/', views.admin_department_save, name='admin_department_edit'),
    path('dashboard/admin/departments/<int:pk>/delete/', views.admin_department_delete, name='admin_department_delete'),
    path('dashboard/admin/beds/', views.admin_beds, name='admin_beds'),
    path('dashboard/admin/beds/<int:pk>/edit/', views.admin_beds, name='admin_bed_edit'),
    path('dashboard/admin/beds/<int:pk>/delete/', views.admin_bed_delete, name='admin_bed_delete'),

    path('dashboard/admin/doctors/add/', views.admin_doctor_save, name='admin_doctor_add'),
    path('dashboard/admin/doctors/<int:pk>/edit/', views.admin_doctor_save, name='admin_doctor_edit'),
    path('dashboard/admin/doctors/<int:pk>/delete/', views.admin_doctor_delete, name='admin_doctor_delete'),

    path('dashboard/admin/patients/add/', views.admin_patient_save, name='admin_patient_add'),
    path('dashboard/admin/patients/<int:pk>/edit/', views.admin_patient_save, name='admin_patient_edit'),
    path('dashboard/admin/patients/<int:pk>/delete/', views.admin_patient_delete, name='admin_patient_delete'),

    path('dashboard/admin/bills/create/', views.admin_bill_create, name='admin_bill_create'),
    path('dashboard/admin/prescriptions/<int:pk>/delete/', views.admin_prescription_delete, name='admin_prescription_delete'),
    path('dashboard/admin/messages/<int:pk>/resolve/', views.admin_message_resolve, name='admin_message_resolve'),

    # Shared Prescription & Billing Details
    path('prescriptions/<int:pk>/', views.prescription_detail, name='prescription_detail'),
    path('bills/<int:pk>/', views.bill_detail, name='bill_detail'),
    path('bills/<int:pk>/pay/', views.pay_bill, name='pay_bill'),
]
