import json
from tempfile import TemporaryDirectory
from datetime import timedelta
from io import BytesIO
from decimal import Decimal
from unittest.mock import patch

from asgiref.sync import async_to_sync
from channels.testing import WebsocketCommunicator
from django.conf import settings
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from hospital.assistant import analyze_medical_report
from hms_project.asgi import application
from hospital.models import (
    AdminPatientChatMessage,
    AdminPatientConversation,
    Appointment,
    Bill,
    Bed,
    ChatMessage,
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


class HospitalManagementSystemTests(TestCase):
    def setUp(self):
        self.dept = Department.objects.create(
            name='Cardiology',
            description='Heart Care',
            floor='2nd Floor',
            phone_ext='201',
        )
        self.admin_user = User.objects.create_user(
            username='admin_test',
            email='admin@test.com',
            password='password123',
            role=User.ROLE_ADMIN,
            is_staff=True,
        )
        self.doctor_user = User.objects.create_user(
            username='doc_test',
            email='doc@test.com',
            password='password123',
            first_name='Aarav',
            last_name='Mehta',
            role=User.ROLE_DOCTOR,
        )
        self.doctor = Doctor.objects.create(
            user=self.doctor_user,
            department=self.dept,
            specialization='Cardiologist',
            qualification='MD, DM',
            experience_years=10,
            consultation_fee=Decimal('700.00'),
        )
        self.patient_user = User.objects.create_user(
            username='pat_test',
            email='pat@test.com',
            password='password123',
            first_name='Raj',
            last_name='Shah',
            role=User.ROLE_PATIENT,
        )
        self.patient = Patient.objects.create(
            user=self.patient_user,
            gender='Male',
            blood_group='B+',
        )

    def test_all_public_pages_render_200(self):
        for url_name in ('home', 'about', 'register', 'login', 'contact'):
            resp = self.client.get(reverse(url_name))
            self.assertEqual(resp.status_code, 200, f'{url_name} did not return 200')

    def test_careplus_assistant_board_renders(self):
        response = self.client.get(reverse('home'))
        self.assertContains(response, 'CarePlus AI')
        self.assertContains(response, 'id="hms-chatbot-expand"')
        self.assertContains(response, 'id="hms-chatbot-form"')
        self.assertContains(response, 'data-query="Book appointment"')
        self.assertContains(response, 'Check symptoms')
        self.assertContains(response, 'AI Appointment Booking')
        self.assertContains(response, 'AI Doctor Finder')
        self.assertContains(response, 'AI Voice Assistant')
        self.assertContains(response, 'Multilingual AI')
        self.assertContains(response, 'Medical Report Explainer')
        self.assertContains(response, 'Medicine Information')
        self.assertContains(response, 'Hospital Navigation')
        self.assertContains(response, 'Smart FAQ')
        self.assertContains(response, 'AI Chat History')
        self.assertContains(response, 'Emergency Assistant')
        self.assertContains(response, 'Appointment Reminder')
        self.assertContains(response, 'Feedback &amp; Rating')
        self.assertContains(response, 'does not replace medical advice')

    def test_duplicate_appointment_bill_opens_existing_bill(self):
        appointment = Appointment.objects.create(
            patient=self.patient,
            doctor=self.doctor,
            department=self.dept,
            appointment_date=timezone.localdate(),
            appointment_time='09:00 AM',
        )
        existing_bill = Bill.objects.create(
            patient=self.patient,
            appointment=appointment,
            consultation_fee=Decimal('700.00'),
        )
        self.client.login(username='admin_test', password='password123')

        response = self.client.post(reverse('admin_bill_create'), {
            'patient': self.patient.pk,
            'appointment': appointment.pk,
            'consultation_fee': '700.00',
            'medicine_charges': '0',
            'lab_charges': '0',
            'other_charges': '0',
            'discount': '0',
            'notes': '',
        })

        self.assertRedirects(response, reverse('bill_detail', args=[existing_bill.pk]))
        self.assertEqual(Bill.objects.filter(appointment=appointment).count(), 1)

    def test_reminders_labs_notifications_and_bed_count(self):
        Bed.objects.create(bed_number='A-101', ward='General Ward', status=Bed.STATUS_AVAILABLE)
        response = self.client.get(reverse('home'))
        self.assertEqual(response.context['stats']['available_beds'], 1)

        self.client.login(username='pat_test', password='password123')
        reminder_response = self.client.post(reverse('medicine_reminder_add'), {
            'medicine_name': 'Vitamin D',
            'dosage': '1000 IU',
            'reminder_time': '09:00',
            'end_date': '',
        })
        self.assertRedirects(reminder_response, reverse('patient_dashboard'))
        reminder = MedicineReminder.objects.get(patient=self.patient)
        self.assertEqual(reminder.medicine_name, 'Vitamin D')

        LabTestOrder.objects.create(
            patient=self.patient,
            test_name='Complete Blood Count',
            status=LabTestOrder.STATUS_READY,
            result='Within reference range',
        )
        Notification.objects.create(user=self.patient_user, message='Appointment update')
        dashboard = self.client.get(reverse('patient_dashboard'))
        self.assertContains(dashboard, 'Vitamin D')
        self.assertContains(dashboard, 'Complete Blood Count')
        self.assertContains(dashboard, 'Within reference range')
        self.assertContains(dashboard, 'Appointment update')

    def test_ai_health_journal_report_and_follow_up_workflows(self):
        appointment = Appointment.objects.create(
            patient=self.patient,
            doctor=self.doctor,
            department=self.dept,
            appointment_date=timezone.localdate(),
            appointment_time='09:00 AM',
            symptoms='Routine follow-up',
            status=Appointment.STATUS_COMPLETED,
        )
        self.client.login(username='pat_test', password='password123')

        entry_response = self.client.post(reverse('health_journal_entry_add'), {
            'entry_date': timezone.localdate(),
            'entry_text': 'આજે તાવ આવ્યો અને ઊંઘ બરાબર આવી નથી.',
            'entry_mode': HealthJournalEntry.MODE_TEXT,
        })
        self.assertRedirects(entry_response, reverse('patient_dashboard'))
        self.assertTrue(HealthJournalEntry.objects.filter(patient=self.patient).exists())

        weekly_response = self.client.post(reverse('health_journal_generate_weekly'))
        self.assertRedirects(weekly_response, reverse('patient_dashboard'))
        summary = WeeklyHealthSummary.objects.get(patient=self.patient)
        self.assertIn('Journal Entries', summary.summary)
        self.assertEqual(summary.entry_count, 1)

        with TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                uploaded_pdf = SimpleUploadedFile(
                    'cbc.pdf',
                    b'%PDF-1.4 test report',
                    content_type='application/pdf',
                )
                with patch(
                    'hospital.views._extract_pdf_text',
                    return_value=(
                        'Hemoglobin 10 g/dL, normal range 12-16\n'
                        'WBC 12.5 x10^3/uL, reference range 4-11'
                    ),
                ):
                    report_response = self.client.post(
                        reverse('medical_report_upload'),
                        {
                            'title': 'CBC Report',
                            'report_file': uploaded_pdf,
                        },
                    )
        self.assertRedirects(report_response, reverse('patient_dashboard'))
        report = MedicalReport.objects.get(patient=self.patient)
        self.assertIn('Hemoglobin', report.ai_summary)
        self.assertIn('Status: Low', report.ai_summary)
        self.assertIn('12-16', report.ai_summary)
        self.assertIn('WBC: 12.5', report.ai_summary)
        self.assertIn('Status: High', report.ai_summary)

        dashboard = self.client.get(reverse('patient_dashboard'))
        self.assertContains(dashboard, 'data-report-toggle')
        self.assertContains(dashboard, 'Hide Report')
        self.assertContains(dashboard, 'Show Report')

        follow_up_response = self.client.post(reverse('follow_up_submit'), {
            'doctor': self.doctor.pk,
            'health_status': 'Still tired',
            'medicine_issue': 'Nausea after taking medicine',
            'wants_appointment': 'on',
            'notes': 'Please review',
        })
        self.assertRedirects(follow_up_response, reverse('patient_dashboard'))
        follow_up = FollowUpResponse.objects.get(patient=self.patient)
        self.assertTrue(follow_up.requires_doctor_review)
        self.assertTrue(follow_up.doctor_notified_at)

        self.client.logout()
        self.client.login(username='doc_test', password='password123')
        doctor_dashboard = self.client.get(reverse('doctor_dashboard'))
        self.assertContains(doctor_dashboard, 'AI Patient Care Updates')
        self.assertContains(doctor_dashboard, 'Journal Entries')
        self.assertContains(doctor_dashboard, 'CBC Report')
        self.assertContains(doctor_dashboard, 'Nausea after taking medicine')

    def test_local_report_analyzer_reads_separate_rows_and_generic_tests(self):
        result = analyze_medical_report(
            'Hemoglobin\n13.8 g/dL\nNormal Range: 13.0–17.0\nStatus: Normal\n'
            'CRP 5 mg/L 0-10 Normal'
        )
        self.assertIn(
            'Hemoglobin: 13.8 g/dL | Normal Range: 13.0–17.0 | Status: Normal',
            result['summary'],
        )
        self.assertIn(
            'CRP: 5 mg/L | Normal Range: 0-10 | Status: Normal',
            result['summary'],
        )

    def test_follow_up_choices_show_doctors_tests_and_reports(self):
        LabTestOrder.objects.create(
            patient=self.patient,
            ordered_by=self.doctor,
            test_name='Complete Blood Count',
        )
        MedicalReport.objects.create(
            patient=self.patient,
            title='CBC Report',
            report_file='medical_reports/cbc.pdf',
            ai_summary='CBC summary',
        )

        self.client.login(username='pat_test', password='password123')
        response = self.client.get(reverse('patient_dashboard'))
        follow_up_form = response.context['follow_up_form']
        labels = [str(label) for _, label in follow_up_form.fields['doctor'].choices]
        doctor_label = next(label for label in labels if 'Dr. Aarav Mehta' in label)

        self.assertIn('Dr. Aarav Mehta', doctor_label)
        self.assertIn('Complete Blood Count', doctor_label)
        self.assertIn('CBC Report', doctor_label)

    def test_follow_up_choices_include_all_doctors_without_appointments(self):
        second_doctor_user = User.objects.create_user(
            username='doc_second',
            password='password123',
            first_name='Second',
            last_name='Doctor',
            role=User.ROLE_DOCTOR,
        )
        second_doctor = Doctor.objects.create(
            user=second_doctor_user,
            department=self.dept,
            specialization='General Medicine',
            qualification='MBBS',
        )

        self.client.login(username='pat_test', password='password123')
        response = self.client.get(reverse('patient_dashboard'))
        labels = [
            str(label)
            for _, label in response.context['follow_up_form'].fields['doctor'].choices
        ]

        self.assertTrue(any('Dr. Aarav Mehta' in label for label in labels))
        self.assertTrue(any('Dr. Second Doctor' in label for label in labels))
        self.assertTrue(
            any(
                second_doctor.specialization in label
                for label in labels
                if 'Dr. Second Doctor' in label
            )
        )

    def test_patient_can_remove_own_medical_report(self):
        report = MedicalReport.objects.create(
            patient=self.patient,
            title='CBC Report',
            report_file='medical_reports/cbc.pdf',
            ai_summary='CBC summary',
        )
        self.client.login(username='pat_test', password='password123')
        response = self.client.post(reverse('medical_report_delete', args=[report.pk]))

        self.assertRedirects(response, reverse('patient_dashboard'))
        self.assertFalse(MedicalReport.objects.filter(pk=report.pk).exists())

    def test_patient_can_hide_and_remove_weekly_health_summary(self):
        summary = WeeklyHealthSummary.objects.create(
            patient=self.patient,
            week_start=timezone.localdate(),
            summary='Weekly journal summary',
            entry_count=1,
        )
        self.client.login(username='pat_test', password='password123')
        dashboard = self.client.get(reverse('patient_dashboard'))

        self.assertContains(dashboard, 'data-journal-summary-toggle')
        self.assertContains(dashboard, 'Hide Summary')
        self.assertContains(dashboard, 'Show Summary')
        self.assertContains(dashboard, 'Remove Summary')

        response = self.client.post(
            reverse('health_journal_summary_delete', args=[summary.pk])
        )
        self.assertRedirects(response, reverse('patient_dashboard'))
        self.assertFalse(WeeklyHealthSummary.objects.filter(pk=summary.pk).exists())

    def test_patient_can_remove_follow_up_response(self):
        follow_up = FollowUpResponse.objects.create(
            patient=self.patient,
            doctor=self.doctor,
            health_status='Feeling better',
            ai_response='Follow-up recorded.',
        )
        self.client.login(username='pat_test', password='password123')
        dashboard = self.client.get(reverse('patient_dashboard'))

        self.assertContains(dashboard, 'Remove follow-up response')

        response = self.client.post(
            reverse('follow_up_delete', args=[follow_up.pk])
        )
        self.assertRedirects(response, reverse('patient_dashboard'))
        self.assertFalse(FollowUpResponse.objects.filter(pk=follow_up.pk).exists())

    def test_emergency_registration_is_admin_only(self):
        self.client.login(username='pat_test', password='password123')
        denied = self.client.get(reverse('emergency_registration_add'))
        self.assertRedirects(denied, reverse('patient_dashboard'))

        self.client.login(username='admin_test', password='password123')
        self.assertNotContains(
            self.client.get(reverse('admin_dashboard')),
            'Emergency Registration',
        )
        response = self.client.post(reverse('emergency_registration_add'), {
            'patient_name': 'Emergency Patient',
            'phone': '9999999999',
            'age': '32',
            'symptoms': 'Severe injury',
        })
        self.assertRedirects(response, reverse('emergency_registration_add'))
        self.assertTrue(EmergencyRegistration.objects.filter(patient_name='Emergency Patient').exists())

    def test_doctor_review_requires_completed_appointment_and_is_displayed(self):
        appointment = Appointment.objects.create(
            patient=self.patient,
            doctor=self.doctor,
            department=self.dept,
            appointment_date=timezone.localdate(),
            appointment_time='09:00 AM',
            symptoms='Routine visit',
            status=Appointment.STATUS_COMPLETED,
        )
        self.client.login(username='pat_test', password='password123')
        response = self.client.post(reverse('doctor_review_add', args=[appointment.pk]), {
            'rating': '5',
            'comment': 'Helpful consultation',
        })
        self.assertRedirects(response, reverse('patient_dashboard'))
        review = DoctorReview.objects.get(appointment=appointment)
        self.assertEqual(review.rating, 5)

        doctors_response = self.client.get(reverse('doctors'))
        self.assertContains(doctors_response, '5.0/5')
        self.assertContains(doctors_response, 'Helpful consultation')

    def test_assistant_routes_common_symptoms_to_department(self):
        general_medicine = Department.objects.create(
            name='General Medicine',
            description='General medical care',
            floor='Ground Floor',
            phone_ext='101',
        )
        response = self.client.post(
            reverse('api_assistant'),
            data='{"message":"I have fever and cough","lang":"en-IN"}',
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn('General Medicine', payload['reply'])
        self.assertIn('not a diagnosis or prescription', payload['reply'])
        self.assertTrue(any(general_medicine.pk == department_id for department_id in (
            int(action['url'].split('department=')[1]) if 'department=' in action['url'] else 0
            for action in payload['actions']
        )))

    def test_departments_doctors_and_booking_require_login(self):
        for url_name in ('departments', 'doctors', 'book_appointment'):
            resp = self.client.get(reverse(url_name))
            self.assertRedirects(
                resp,
                f'{reverse("login")}?next={reverse(url_name)}',
            )

        api_resp = self.client.get(
            reverse('api_doctors_by_department'),
            {'department_id': self.dept.id},
        )
        self.assertEqual(api_resp.status_code, 302)
        self.assertTrue(api_resp.url.startswith(reverse('login')))

    def test_role_access_for_public_pages_and_booking_api(self):
        public_pages = ('home', 'about', 'departments', 'doctors', 'book_appointment', 'contact')
        for username, password in (
            ('admin_test', 'password123'),
            ('doc_test', 'password123'),
            ('pat_test', 'password123'),
        ):
            self.client.login(username=username, password=password)
            for url_name in public_pages:
                resp = self.client.get(reverse(url_name))
                if url_name == 'home' and username in ('admin_test', 'doc_test'):
                    self.assertEqual(resp.status_code, 200)
                    if username == 'admin_test':
                        self.assertContains(resp, 'Admin Side')
                    else:
                        self.assertContains(resp, 'Trusted Healthcare')
                elif username in ('admin_test', 'doc_test'):
                    dashboard_name = 'admin_dashboard' if username == 'admin_test' else 'doctor_dashboard'
                    self.assertRedirects(resp, reverse(dashboard_name))
                else:
                    self.assertEqual(
                        resp.status_code,
                        200,
                        f'{username} could not access {url_name}',
                    )
            api_resp = self.client.get(
                reverse('api_doctors_by_department'),
                {'department_id': self.dept.id},
            )
            if username in ('admin_test', 'doc_test'):
                dashboard_name = 'admin_dashboard' if username == 'admin_test' else 'doctor_dashboard'
                self.assertRedirects(api_resp, reverse(dashboard_name))
            else:
                self.assertEqual(api_resp.status_code, 200, f'{username} could not load doctors')
            self.client.logout()

    def test_chat_pages_are_limited_to_appointment_participants(self):
        self.client.login(username='pat_test', password='password123')
        no_appointment = self.client.get(reverse('patient_doctor_chat', args=[self.doctor.pk]))
        self.assertRedirects(no_appointment, reverse('patient_dashboard'))
        self.assertFalse(PatientDoctorConversation.objects.exists())

        appointment = Appointment.objects.create(
            patient=self.patient,
            doctor=self.doctor,
            department=self.dept,
            appointment_date=timezone.localdate() + timedelta(days=1),
            appointment_time='10:00 AM',
            symptoms='Consultation',
        )
        patient_chat = self.client.get(reverse('patient_doctor_chat', args=[self.doctor.pk]))
        self.assertEqual(patient_chat.status_code, 200)
        self.assertContains(patient_chat, 'Chat with Dr. Aarav Mehta')

        self.client.logout()
        self.client.login(username='doc_test', password='password123')
        doctor_chat = self.client.get(reverse('doctor_patient_chat', args=[appointment.patient_id]))
        self.assertEqual(doctor_chat.status_code, 200)
        self.assertContains(doctor_chat, 'Raj Shah')

    def test_admin_patient_chat_pages_are_available_to_both_roles(self):
        self.client.login(username='admin_test', password='password123')
        admin_chat = self.client.get(reverse('admin_patient_chat', args=[self.patient.pk]))
        self.assertEqual(admin_chat.status_code, 200)
        self.assertContains(admin_chat, 'Patient ↔ Admin')
        self.assertContains(admin_chat, 'Raj Shah')

        self.client.logout()
        self.client.login(username='pat_test', password='password123')
        patient_chat = self.client.get(reverse('patient_admin_chat'))
        self.assertEqual(patient_chat.status_code, 200)
        self.assertContains(patient_chat, 'Patient ↔ Admin')
        self.assertContains(patient_chat, 'admin_test')
        self.assertTrue(
            AdminPatientConversation.objects.filter(
                patient=self.patient,
                admin=self.admin_user,
            ).exists()
        )

    def test_patient_registration_and_auto_login(self):
        resp = self.client.post(reverse('register'), {
            'first_name': 'Kiran',
            'last_name': 'Patel',
            'username': 'kiran_patel',
            'email': 'kiran@example.com',
            'phone': '9876543210',
            'gender': 'Female',
            'blood_group': 'O+',
            'password': 'secret123',
            'confirm_password': 'secret123',
        })
        self.assertRedirects(resp, reverse('patient_dashboard'))
        self.assertTrue(Patient.objects.filter(user__username='kiran_patel').exists())

    def test_role_login_validation_and_redirect(self):
        login_page = self.client.get(reverse('login'))
        self.assertNotContains(login_page, 'data-role="admin"')
        self.assertNotContains(login_page, '>Admin<')
        self.assertContains(login_page, 'Forgot password?')
        self.assertContains(login_page, 'Continue with Google')

        # Wrong role selected
        resp = self.client.post(reverse('login'), {
            'role': 'doctor',
            'username': 'pat_test',
            'password': 'password123',
        })
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'registered as Patient')

        # Correct role login for doctor
        resp = self.client.post(reverse('login'), {
            'role': 'doctor',
            'username': 'doc_test',
            'password': 'password123',
        })
        self.assertRedirects(resp, reverse('doctor_dashboard'))

        # Admin login remains available for authorized credentials without
        # exposing an Admin option on the public login page.
        self.client.logout()
        resp = self.client.post(reverse('login'), {
            'role': 'admin',
            'username': 'admin_test',
            'password': 'password123',
        })
        self.assertRedirects(resp, reverse('admin_dashboard'))
        self.assertFalse(resp.cookies['sessionid']['max-age'])

    @override_settings(
        EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    )
    def test_password_reset_email_is_sent(self):
        response = self.client.post(
            reverse('password_reset'),
            {'email': self.patient_user.email},
        )
        self.assertRedirects(response, reverse('password_reset_done'))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('password reset', mail.outbox[0].subject.lower())
        self.assertIn('/password-reset/', mail.outbox[0].body)

    def test_patient_book_appointment_doctor_prescribe_and_admin_bill(self):
        # 1. Patient books appointment
        self.client.login(username='pat_test', password='password123')
        apt_date = (timezone.localdate() + timedelta(days=2)).isoformat()
        resp = self.client.post(reverse('book_appointment'), {
            'department': self.dept.id,
            'doctor': self.doctor.id,
            'appointment_date': apt_date,
            'appointment_time': '10:00 AM',
            'symptoms': 'Routine checkup',
        })
        self.assertRedirects(resp, reverse('patient_dashboard'))
        apt = Appointment.objects.get(patient=self.patient)
        self.assertEqual(apt.status, Appointment.STATUS_PENDING)
        self.client.logout()

        # 2. Doctor writes prescription
        self.client.login(username='doc_test', password='password123')
        resp = self.client.post(reverse('write_prescription', args=[apt.id]), {
            'diagnosis': 'Normal sinus rhythm',
            'notes': 'Stay hydrated',
            'medicine_name': ['Vitamin D3', 'Aspirin 75mg'],
            'dosage': ['60000 IU', '75 mg'],
            'frequency': ['Weekly', '0-1-0'],
            'duration': ['4 Weeks', '15 Days'],
            'instructions': ['After breakfast', 'After lunch'],
        })
        prescription = Prescription.objects.get(appointment=apt)
        self.assertRedirects(resp, reverse('prescription_detail', args=[prescription.id]))
        self.assertEqual(prescription.items.count(), 2)
        apt.refresh_from_db()
        self.assertEqual(apt.status, Appointment.STATUS_COMPLETED)
        self.client.logout()

        # 3. Admin generates bill (always Unpaid; admin cannot pay)
        self.client.login(username='admin_test', password='password123')
        bill_form_resp = self.client.get(reverse('admin_bill_create'))
        self.assertNotContains(bill_form_resp, 'Payment Status')
        resp = self.client.post(reverse('admin_bill_create'), {
            'patient': self.patient.id,
            'appointment': apt.id,
            'consultation_fee': '700.00',
            'medicine_charges': '300.00',
            'lab_charges': '500.00',
            'other_charges': '0.00',
            'discount': '100.00',
            'notes': 'OPD Billing',
        })
        bill = Bill.objects.get(appointment=apt)
        self.assertRedirects(resp, reverse('bill_detail', args=[bill.id]))
        self.assertEqual(bill.total_amount, Decimal('1400.00'))
        self.assertEqual(bill.status, Bill.STATUS_UNPAID)

        admin_detail_resp = self.client.get(reverse('bill_detail', args=[bill.id]))
        self.assertNotContains(admin_detail_resp, 'Complete Payment')
        self.client.post(reverse('pay_bill', args=[bill.id]), {'payment_method': 'Cash'})
        bill.refresh_from_db()
        self.assertEqual(bill.status, Bill.STATUS_UNPAID)
        self.client.logout()

        # 4. Patient sees total bill on dashboard, sees payment option, and pays bill
        self.client.login(username='pat_test', password='password123')
        pat_dash_resp = self.client.get(reverse('patient_dashboard'))
        self.assertContains(pat_dash_resp, 'Total Bill Amount')
        self.assertContains(pat_dash_resp, '1400.00')
        pat_detail_resp = self.client.get(reverse('bill_detail', args=[bill.id]))
        self.assertContains(pat_detail_resp, 'Complete Payment')
        resp = self.client.post(reverse('pay_bill', args=[bill.id]), {'payment_method': 'UPI'})
        self.assertRedirects(resp, reverse('bill_detail', args=[bill.id]))
        bill.refresh_from_db()
        self.assertEqual(bill.status, Bill.STATUS_PAID)
        self.assertEqual(bill.payment_method, 'UPI')
        pat_dash_after = self.client.get(reverse('patient_dashboard'))
        self.assertContains(pat_dash_after, 'Paid: ₹1400.00')

    def test_contact_us_submission_and_api_doctors(self):
        resp = self.client.post(reverse('contact'), {
            'name': 'Test Visitor',
            'email': 'visitor@example.com',
            'phone': '9999999999',
            'subject': 'Timing Inquiry',
            'message': 'What are Sunday hours?',
        })
        self.assertRedirects(resp, reverse('contact'))
        self.assertTrue(ContactMessage.objects.filter(email='visitor@example.com').exists())

        self.client.login(username='pat_test', password='password123')
        api_resp = self.client.get(reverse('api_doctors_by_department'), {'department_id': self.dept.id})
        self.assertEqual(api_resp.status_code, 200)
        data = api_resp.json()
        self.assertEqual(len(data['doctors']), 1)
        self.assertEqual(data['doctors'][0]['name'], 'Dr. Aarav Mehta')

    def test_all_three_dashboards_and_admin_tabs_render(self):
        # Patient dashboard
        self.client.login(username='pat_test', password='password123')
        self.assertEqual(self.client.get(reverse('patient_dashboard')).status_code, 200)
        self.client.logout()

        # Doctor dashboard
        self.client.login(username='doc_test', password='password123')
        self.assertEqual(self.client.get(reverse('doctor_dashboard')).status_code, 200)
        self.client.logout()

        # Admin dashboard + tabs + department creation
        self.client.login(username='admin_test', password='password123')
        for tab in ('overview', 'doctors', 'patients', 'departments', 'appointments', 'bills', 'prescriptions', 'messages'):
            resp = self.client.get(reverse('admin_dashboard'), {'tab': tab})
            self.assertEqual(resp.status_code, 200, f'Admin tab {tab} failed')

        resp = self.client.post(reverse('admin_department_add'), {
            'name': 'Orthopedics',
            'icon': 'bi-bandaid',
            'floor': '1st Floor',
            'phone_ext': '105',
            'description': 'Bone & joint care',
        })
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(Department.objects.filter(name='Orthopedics').exists())

    def test_admin_can_manage_beds_from_custom_page(self):
        self.client.login(username='admin_test', password='password123')
        response = self.client.get(reverse('admin_beds'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Manage Beds')

        response = self.client.post(reverse('admin_beds'), {
            'bed_number': 'A-101',
            'ward': 'General Ward',
            'status': Bed.STATUS_AVAILABLE,
        })
        self.assertRedirects(response, reverse('admin_beds'))
        bed = Bed.objects.get(bed_number='A-101')

        response = self.client.post(reverse('admin_bed_edit', args=[bed.pk]), {
            'bed_number': 'A-101',
            'ward': 'ICU',
            'status': Bed.STATUS_OCCUPIED,
        })
        self.assertRedirects(response, reverse('admin_beds'))
        bed.refresh_from_db()
        self.assertEqual(bed.ward, 'ICU')
        self.assertEqual(bed.status, Bed.STATUS_OCCUPIED)

        response = self.client.post(reverse('admin_bed_delete', args=[bed.pk]))
        self.assertRedirects(response, reverse('admin_beds'))
        self.assertFalse(Bed.objects.filter(pk=bed.pk).exists())

        self.client.logout()
        self.client.login(username='pat_test', password='password123')
        denied = self.client.get(reverse('admin_beds'))
        self.assertRedirects(denied, reverse('patient_dashboard'))

    def test_doctor_dashboard_only_shows_lab_tests_ordered_by_that_doctor(self):
        other_doctor_user = User.objects.create_user(
            username='other_doc',
            password='password123',
            role=User.ROLE_DOCTOR,
        )
        other_doctor = Doctor.objects.create(
            user=other_doctor_user,
            department=self.dept,
            specialization='Neurologist',
            qualification='MD',
        )
        LabTestOrder.objects.create(
            patient=self.patient,
            ordered_by=self.doctor,
            test_name='Complete Blood Count',
            status=LabTestOrder.STATUS_READY,
            result='13.2 g/dL',
        )
        LabTestOrder.objects.create(
            patient=self.patient,
            ordered_by=other_doctor,
            test_name='MRI Brain',
            status=LabTestOrder.STATUS_ORDERED,
        )

        self.client.login(username='doc_test', password='password123')
        response = self.client.get(reverse('doctor_dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Complete Blood Count')
        self.assertContains(response, '13.2 g/dL')
        self.assertContains(response, 'Dr. Aarav Mehta')
        self.assertContains(
            response,
            reverse('doctor_lab_report_detail', args=[LabTestOrder.objects.get(test_name='Complete Blood Count').pk]),
        )
        self.assertNotContains(response, 'MRI Brain')
        self.assertQuerySetEqual(
            response.context['lab_orders'],
            [LabTestOrder.objects.get(test_name='Complete Blood Count')],
        )

        report_response = self.client.get(
            reverse(
                'doctor_lab_report_detail',
                args=[LabTestOrder.objects.get(test_name='Complete Blood Count').pk],
            )
        )
        self.assertEqual(report_response.status_code, 200)
        self.assertContains(report_response, 'Dr. Aarav Mehta')
        self.assertContains(report_response, '13.2 g/dL')

        other_order = LabTestOrder.objects.get(test_name='MRI Brain')
        denied_report = self.client.get(reverse('doctor_lab_report_detail', args=[other_order.pk]))
        self.assertEqual(denied_report.status_code, 404)

    def test_admin_can_generate_and_view_lab_report(self):
        self.client.login(username='admin_test', password='password123')
        response = self.client.post(reverse('admin_lab_report_generate'), {
            'patient': self.patient.pk,
            'doctor': self.doctor.pk,
            'test_names': ['CBC', 'HbA1c'],
            'result_cbc': '13.2 g/dL',
            'result_hba1c': '5.8%',
        })
        self.assertEqual(response.status_code, 302)

        orders = LabTestOrder.objects.filter(patient=self.patient)
        self.assertEqual(orders.count(), 2)
        self.assertEqual(orders.get(test_name='Complete Blood Count (CBC)').result, '13.2 g/dL')
        self.assertEqual(orders.filter(ordered_by=self.doctor).count(), 2)

        response = self.client.get(response.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'LAB REPORT')
        self.assertContains(response, '13.2 g/dL')

    def test_admin_can_delete_issued_prescription(self):
        appointment = Appointment.objects.create(
            patient=self.patient,
            doctor=self.doctor,
            department=self.dept,
            appointment_date=timezone.localdate(),
            appointment_time='10:00 AM',
            symptoms='Follow-up',
        )
        prescription = Prescription.objects.create(
            appointment=appointment,
            patient=self.patient,
            doctor=self.doctor,
            diagnosis='Test diagnosis',
        )

        self.client.login(username='admin_test', password='password123')
        response = self.client.post(reverse('admin_prescription_delete', args=[prescription.pk]))

        self.assertRedirects(response, '/dashboard/admin/?tab=prescriptions')
        self.assertFalse(Prescription.objects.filter(pk=prescription.pk).exists())

    def test_admin_analytics_filters_data_and_exports_aggregate_csv(self):
        today = timezone.localdate()
        included_appointment = Appointment.objects.create(
            patient=self.patient,
            doctor=self.doctor,
            department=self.dept,
            appointment_date=today,
            appointment_time='09:00 AM',
            symptoms='Routine checkup',
            status=Appointment.STATUS_COMPLETED,
        )
        Appointment.objects.create(
            patient=self.patient,
            doctor=self.doctor,
            department=self.dept,
            appointment_date=today - timedelta(days=1),
            appointment_time='09:30 AM',
            symptoms='Outside selected period',
            status=Appointment.STATUS_PENDING,
        )
        Bill.objects.create(
            patient=self.patient,
            appointment=included_appointment,
            consultation_fee=Decimal('700.00'),
            status=Bill.STATUS_PAID,
        )
        self.client.login(username='admin_test', password='password123')

        params = {
            'tab': 'analytics',
            'start_date': today.isoformat(),
            'end_date': today.isoformat(),
        }
        response = self.client.get(reverse('admin_dashboard'), params)

        self.assertEqual(response.status_code, 200)
        analytics = response.context['analytics']
        self.assertEqual(analytics['appointments'], 1)
        self.assertEqual(analytics['completed_appointments'], 1)
        self.assertEqual(analytics['pending_appointments'], 0)
        self.assertEqual(analytics['paid_revenue'], Decimal('700.00'))
        self.assertContains(response, 'Department Workload')
        self.assertContains(response, 'Analytics &amp; Reports')

        invalid_response = self.client.get(reverse('admin_dashboard'), {
            'tab': 'analytics',
            'start_date': today.isoformat(),
            'end_date': (today - timedelta(days=1)).isoformat(),
        })
        self.assertIsNone(invalid_response.context['analytics'])
        self.assertContains(invalid_response, 'End date must be on or after the start date.')

        csv_response = self.client.get(reverse('admin_dashboard'), {
            **params,
            'export': 'csv',
        })
        self.assertEqual(csv_response['Content-Type'], 'text/csv; charset=utf-8')
        report = csv_response.content.decode('utf-8-sig')
        self.assertIn('CarePlus Hospital Analytics Report', report)
        self.assertIn('Paid revenue,700.00', report)
        self.assertIn('Cardiology,1,1,0,0', report)
        self.assertNotIn(self.patient_user.get_display_name(), report)

    def test_voice_ai_assistant_api(self):
        # 1. Doctor query
        resp = self.client.post(
            reverse('api_assistant'),
            data='{"message": "Show cardiology doctors", "lang": "en-IN"}',
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIn('Dr. Aarav Mehta', resp.json()['reply'])

        # 2. Gujarati appointment booking query
        gu_resp = self.client.post(
            reverse('api_assistant'),
            data='{"message": "એપોઇન્ટમેન્ટ બુક કરો", "lang": "gu-IN"}',
            content_type='application/json',
        )
        self.assertEqual(gu_resp.status_code, 200)
        self.assertIn('એપોઇન્ટમેન્ટ', gu_resp.json()['reply'])
        self.assertEqual(gu_resp.json()['navigate_url'], reverse('book_appointment'))

        # 3. Patient bill query when logged in
        Bill.objects.create(
            patient=self.patient,
            consultation_fee=Decimal('500.00'),
            status=Bill.STATUS_UNPAID,
        )
        self.client.login(username='pat_test', password='password123')
        bill_resp = self.client.post(
            reverse('api_assistant'),
            data='{"message": "What is my bill?", "lang": "en-IN"}',
            content_type='application/json',
        )
        self.assertEqual(bill_resp.status_code, 200)
        self.assertIn('500.00', bill_resp.json()['reply'])

    @override_settings(OPENAI_API_KEY='test-key', OPENAI_MODEL='gpt-4o-mini')
    @patch(
        'hospital.assistant.urlopen',
        return_value=BytesIO(json.dumps({
            'choices': [{'message': {'content': 'The hospital offers Cardiology and General Medicine.'}}],
        }).encode('utf-8')),
    )
    def test_openai_answers_from_public_site_context_only(self, openai_call):
        self.patient.medical_history = 'PRIVATE-RECORD-SHOULD-NOT-BE-SENT'
        self.patient.save(update_fields=['medical_history'])
        response = self.client.post(
            reverse('api_assistant'),
            data=json.dumps({
                'message': 'Is bicycle parking provided at CarePlus Hospital?',
                'lang': 'en-IN',
            }),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn('Cardiology', response.json()['reply'])

        request = openai_call.call_args.args[0]
        request_payload = json.loads(request.data.decode('utf-8'))
        prompt = request_payload['messages'][1]['content']
        self.assertIn('Cardiology', prompt)
        self.assertNotIn('PRIVATE-RECORD-SHOULD-NOT-BE-SENT', prompt)

    @override_settings(OPENAI_API_KEY='')
    def test_openai_chat_fallback_requires_api_key(self):
        response = self.client.post(
            reverse('api_assistant'),
            data=json.dumps({
                'message': 'Is bicycle parking provided?',
                'lang': 'en-IN',
            }),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()['code'], 'llm_not_configured')

    @override_settings(OPENAI_API_KEY='')
    def test_chatbot_greeting_does_not_require_openai(self):
        response = self.client.post(
            reverse('api_assistant'),
            data=json.dumps({'message': 'Hello!', 'lang': 'en-IN'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn('Hello!', response.json()['reply'])

    def test_admin_and_patient_portals_stay_separate(self):
        # 1. Patient login cannot see or open Admin Side
        self.client.login(username='pat_test', password='password123')
        pat_dash = self.client.get(reverse('patient_dashboard'))
        self.assertNotContains(pat_dash, 'Admin Side')
        self.assertRedirects(self.client.get(reverse('admin_dashboard')), reverse('patient_dashboard'))
        self.assertRedirects(self.client.get('/django-admin/'), reverse('patient_dashboard'))
        self.client.logout()

        # 2. Admin cannot open another role's dashboard or public-facing pages
        self.client.login(username='admin_test', password='password123')
        for blocked_url_name in ('patient_dashboard', 'doctor_dashboard'):
            blocked_resp = self.client.get(reverse(blocked_url_name))
            self.assertRedirects(blocked_resp, reverse('admin_dashboard'))
        self.assertEqual(self.client.get(reverse('home')).status_code, 200)
        for blocked_url_name in ('about', 'departments', 'doctors', 'book_appointment', 'contact'):
            self.assertRedirects(
                self.client.get(reverse(blocked_url_name)),
                reverse('admin_dashboard'),
            )

        admin_dash = self.client.get(reverse('admin_dashboard'))
        self.assertContains(admin_dash, 'Admin Side')
        self.assertNotContains(admin_dash, 'Patient Side')
        for public_page in ('home', 'about', 'departments', 'doctors', 'book_appointment', 'contact'):
            self.assertNotContains(admin_dash, f'href="{reverse(public_page)}"')
        self.assertNotContains(admin_dash, '>Add Patient<')
        self.assertNotContains(admin_dash, 'Voice AI Help')
        patients_tab = self.client.get(reverse('admin_dashboard'), {'tab': 'patients'})
        self.assertNotContains(patients_tab, 'Register Patient')
        self.assertNotContains(patients_tab, reverse('admin_patient_add'))
        self.assertNotContains(patients_tab, reverse('admin_patient_edit', args=[self.patient.pk]))

    def test_admin_can_delete_patient_user_from_patients_tab(self):
        self.client.login(username='admin_test', password='password123')
        patients_tab = self.client.get(reverse('admin_dashboard'), {'tab': 'patients'})
        self.assertContains(patients_tab, reverse('admin_patient_delete', args=[self.patient.pk]))

        response = self.client.post(reverse('admin_patient_delete', args=[self.patient.pk]))
        self.assertRedirects(response, reverse('admin_dashboard') + '?tab=patients')
        self.assertFalse(User.objects.filter(pk=self.patient_user.pk).exists())
        self.assertFalse(Patient.objects.filter(pk=self.patient.pk).exists())

    def test_role_dashboards_require_login_and_match_user_role(self):
        dashboard_roles = {
            'admin_dashboard': 'admin_test',
            'doctor_dashboard': 'doc_test',
            'patient_dashboard': 'pat_test',
        }

        for dashboard_name in dashboard_roles:
            response = self.client.get(reverse(dashboard_name))
            self.assertRedirects(
                response,
                f'{reverse("login")}?next={reverse(dashboard_name)}',
            )

        for own_dashboard, username in dashboard_roles.items():
            self.client.login(username=username, password='password123')
            self.assertEqual(self.client.get(reverse(own_dashboard)).status_code, 200)

            for other_dashboard in dashboard_roles:
                if other_dashboard == own_dashboard:
                    continue
                response = self.client.get(reverse(other_dashboard))
                self.assertRedirects(response, reverse(own_dashboard))

            self.client.logout()

    def test_doctor_portal_allows_home_but_blocks_other_public_pages(self):
        self.client.login(username='doc_test', password='password123')
        doctor_dashboard = self.client.get(reverse('doctor_dashboard'))
        self.assertEqual(doctor_dashboard.status_code, 200)

        home_page = self.client.get(reverse('home'))
        self.assertEqual(home_page.status_code, 200)
        self.assertContains(home_page, 'Trusted Healthcare')

        for public_page in ('departments', 'doctors', 'book_appointment', 'contact'):
            self.assertNotContains(
                doctor_dashboard,
                f'href="{reverse(public_page)}"',
            )

        for blocked_page in ('about', 'departments', 'doctors', 'book_appointment', 'contact'):
            self.assertRedirects(
                self.client.get(reverse(blocked_page)),
                reverse('doctor_dashboard'),
            )


@override_settings(
    ALLOWED_HOSTS=['testserver'],
    CHANNEL_LAYERS={
        'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'},
    },
)
class PatientDoctorChatWebSocketTests(TransactionTestCase):
    def setUp(self):
        department = Department.objects.create(
            name='Cardiology',
            description='Heart care',
            floor='2nd Floor',
            phone_ext='201',
        )
        patient_user = User.objects.create_user(
            username='chat_patient',
            password='password123',
            role=User.ROLE_PATIENT,
        )
        self.patient = Patient.objects.create(user=patient_user)
        doctor_user = User.objects.create_user(
            username='chat_doctor',
            password='password123',
            role=User.ROLE_DOCTOR,
            first_name='Lila',
            last_name='Shah',
        )
        self.doctor = Doctor.objects.create(
            user=doctor_user,
            department=department,
            specialization='Cardiologist',
            qualification='MD',
        )
        Appointment.objects.create(
            patient=self.patient,
            doctor=self.doctor,
            department=department,
            appointment_date=timezone.localdate(),
            appointment_time='09:00 AM',
            symptoms='Follow-up',
        )
        self.conversation = PatientDoctorConversation.objects.create(
            patient=self.patient,
            doctor=self.doctor,
        )

    def _communicator_for(self, user):
        client = Client()
        client.force_login(user)
        cookie = client.cookies[settings.SESSION_COOKIE_NAME].value
        headers = [
            (b'cookie', f'{settings.SESSION_COOKIE_NAME}={cookie}'.encode('ascii')),
            (b'origin', b'http://testserver'),
        ]
        return WebsocketCommunicator(
            application,
            f'/ws/chat/{self.conversation.pk}/',
            headers=headers,
        )

    def _admin_communicator_for(self, user, conversation):
        client = Client()
        client.force_login(user)
        cookie = client.cookies[settings.SESSION_COOKIE_NAME].value
        headers = [
            (b'cookie', f'{settings.SESSION_COOKIE_NAME}={cookie}'.encode('ascii')),
            (b'origin', b'http://testserver'),
        ]
        return WebsocketCommunicator(
            application,
            f'/ws/admin-chat/{conversation.pk}/',
            headers=headers,
        )

    def test_patient_and_doctor_exchange_live_persisted_messages(self):
        patient_socket = self._communicator_for(self.patient.user)
        doctor_socket = self._communicator_for(self.doctor.user)

        async def exchange_messages():
            patient_connected, _ = await patient_socket.connect()
            doctor_connected, _ = await doctor_socket.connect()
            self.assertTrue(patient_connected)
            self.assertTrue(doctor_connected)

            await patient_socket.send_json_to({'message': 'Hello doctor'})
            patient_echo = await patient_socket.receive_json_from(timeout=2)
            doctor_message = await doctor_socket.receive_json_from(timeout=2)

            self.assertEqual(patient_echo['content'], 'Hello doctor')
            self.assertEqual(doctor_message['content'], 'Hello doctor')
            self.assertEqual(patient_echo['sender_id'], self.patient.user_id)

            await patient_socket.disconnect()
            await doctor_socket.disconnect()

        async_to_sync(exchange_messages)()
        stored_message = ChatMessage.objects.get(conversation=self.conversation)
        self.assertEqual(stored_message.content, 'Hello doctor')
        self.assertEqual(stored_message.sender, self.patient.user)

    def test_unrelated_patient_cannot_join_conversation(self):
        unrelated_user = User.objects.create_user(
            username='other_patient',
            password='password123',
            role=User.ROLE_PATIENT,
        )
        Patient.objects.create(user=unrelated_user)
        communicator = self._communicator_for(unrelated_user)

        async def attempt_connect():
            connected, _ = await communicator.connect()
            self.assertFalse(connected)

        async_to_sync(attempt_connect)()

    def test_admin_and_patient_exchange_live_persisted_messages(self):
        admin_user = User.objects.create_user(
            username='chat_admin',
            password='password123',
            role=User.ROLE_ADMIN,
        )
        conversation = AdminPatientConversation.objects.create(
            patient=self.patient,
            admin=admin_user,
        )
        patient_socket = self._admin_communicator_for(self.patient.user, conversation)
        admin_socket = self._admin_communicator_for(admin_user, conversation)

        async def exchange_messages():
            patient_connected, _ = await patient_socket.connect()
            admin_connected, _ = await admin_socket.connect()
            self.assertTrue(patient_connected)
            self.assertTrue(admin_connected)

            await patient_socket.send_json_to({'message': 'Need help'})
            patient_echo = await patient_socket.receive_json_from(timeout=2)
            admin_message = await admin_socket.receive_json_from(timeout=2)

            self.assertEqual(patient_echo['content'], 'Need help')
            self.assertEqual(admin_message['content'], 'Need help')
            self.assertEqual(patient_echo['sender_id'], self.patient.user_id)

            await patient_socket.disconnect()
            await admin_socket.disconnect()

        async_to_sync(exchange_messages)()
        stored_message = AdminPatientChatMessage.objects.get(conversation=conversation)
        self.assertEqual(stored_message.content, 'Need help')
        self.assertEqual(stored_message.sender, self.patient.user)
