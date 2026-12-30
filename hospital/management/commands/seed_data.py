from datetime import date, timedelta
from decimal import Decimal
from django.core.management.base import BaseCommand
from django.utils import timezone

from hospital.models import (
    Appointment,
    Bill,
    ContactMessage,
    Department,
    Doctor,
    Patient,
    Prescription,
    PrescriptionItem,
    User,
)


class Command(BaseCommand):
    help = 'Seeds the Hospital Management System SQLite database with initial sample data.'

    def handle(self, *args, **options):
        # 1. Admin User
        admin_user, created = User.objects.get_or_create(
            username='admin',
            defaults={
                'email': 'admin@careplus-hospital.in',
                'first_name': 'Hospital',
                'last_name': 'Administrator',
                'role': User.ROLE_ADMIN,
                'phone': '+91 98000 10000',
                'address': 'CarePlus Multi-Specialty Hospital, SG Highway, Ahmedabad',
                'is_staff': True,
                'is_superuser': True,
            },
        )
        if created:
            admin_user.set_password('admin123')
            admin_user.save()

        # 2. Departments
        departments_data = [
            {
                'name': 'Cardiology',
                'icon': 'bi-heart-pulse',
                'floor': '2nd Floor, Wing A',
                'phone_ext': '201',
                'description': 'Comprehensive heart care including ECG, Echocardiography, interventional cardiology, and preventive cardiac screening.',
            },
            {
                'name': 'Neurology',
                'icon': 'bi-activity',
                'floor': '3rd Floor, Wing A',
                'phone_ext': '301',
                'description': 'Specialized diagnosis and treatment for stroke, epilepsy, migraine, spine disorders, and neuro-rehabilitation.',
            },
            {
                'name': 'Orthopedics',
                'icon': 'bi-bandaid',
                'floor': '1st Floor, Wing B',
                'phone_ext': '105',
                'description': 'Joint replacement, sports injury management, fracture trauma care, and physiotherapy.',
            },
            {
                'name': 'Pediatrics',
                'icon': 'bi-emoji-smile',
                'floor': '1st Floor, Wing A',
                'phone_ext': '102',
                'description': 'Dedicated child health, immunization clinics, neonatal care, and adolescent wellness.',
            },
            {
                'name': 'Dermatology',
                'icon': 'bi-shield-check',
                'floor': '2nd Floor, Wing B',
                'phone_ext': '208',
                'description': 'Clinical dermatology, allergy testing, pediatric skin care, and advanced laser procedures.',
            },
            {
                'name': 'General Medicine',
                'icon': 'bi-clipboard2-pulse',
                'floor': 'Ground Floor',
                'phone_ext': '101',
                'description': 'Primary internal medicine, diabetes & hypertension clinics, fever evaluation, and annual health checkups.',
            },
        ]
        departments = {}
        for d in departments_data:
            dept, created = Department.objects.get_or_create(name=d['name'], defaults=d)
            if not created:
                for field, value in d.items():
                    if field != 'name':
                        setattr(dept, field, value)
                dept.save()
            departments[d['name']] = dept

        # 3. Doctors
        doctors_data = [
            {
                'username': 'dr_mehta',
                'first_name': 'Aarav',
                'last_name': 'Mehta',
                'email': 'aarav.mehta@careplus-hospital.in',
                'phone': '+91 98250 11223',
                'department': 'Cardiology',
                'specialization': 'Interventional Cardiologist',
                'qualification': 'MD, DM (Cardiology)',
                'experience_years': 14,
                'consultation_fee': Decimal('800.00'),
                'available_days': 'Mon - Sat',
                'available_time': '09:30 AM - 04:30 PM',
                'bio': 'Senior cardiologist specializing in preventive heart health, hypertension, and non-invasive cardiac diagnostics.',
            },
            {
                'username': 'dr_patel',
                'first_name': 'Priya',
                'last_name': 'Patel',
                'email': 'priya.patel@careplus-hospital.in',
                'phone': '+91 98250 22334',
                'department': 'Neurology',
                'specialization': 'Consultant Neurologist',
                'qualification': 'MD, DM (Neurology)',
                'experience_years': 11,
                'consultation_fee': Decimal('750.00'),
                'available_days': 'Mon - Fri',
                'available_time': '10:00 AM - 05:00 PM',
                'bio': 'Expert in stroke management, chronic migraine care, and neuromuscular conditions.',
            },
            {
                'username': 'dr_sharma',
                'first_name': 'Rohan',
                'last_name': 'Sharma',
                'email': 'rohan.sharma@careplus-hospital.in',
                'phone': '+91 98250 33445',
                'department': 'Orthopedics',
                'specialization': 'Orthopedic & Joint Surgeon',
                'qualification': 'MS (Orthopedics)',
                'experience_years': 12,
                'consultation_fee': Decimal('650.00'),
                'available_days': 'Tue - Sun',
                'available_time': '09:00 AM - 03:30 PM',
                'bio': 'Focused on minimally invasive joint reconstruction, arthroscopy, and sports rehabilitation.',
            },
            {
                'username': 'dr_desai',
                'first_name': 'Kavita',
                'last_name': 'Desai',
                'email': 'kavita.desai@careplus-hospital.in',
                'phone': '+91 98250 44556',
                'department': 'Pediatrics',
                'specialization': 'Senior Pediatrician',
                'qualification': 'MD (Pediatrics)',
                'experience_years': 9,
                'consultation_fee': Decimal('500.00'),
                'available_days': 'Mon - Sat',
                'available_time': '09:00 AM - 04:00 PM',
                'bio': 'Compassionate child specialist providing developmental monitoring, vaccination schedules, and pediatric care.',
            },
            {
                'username': 'dr_joshi',
                'first_name': 'Neha',
                'last_name': 'Joshi',
                'email': 'neha.joshi@careplus-hospital.in',
                'phone': '+91 98250 55667',
                'department': 'Dermatology',
                'specialization': 'Clinical Dermatologist',
                'qualification': 'MD (Dermatology)',
                'experience_years': 8,
                'consultation_fee': Decimal('550.00'),
                'available_days': 'Mon - Sat',
                'available_time': '11:00 AM - 05:00 PM',
                'bio': 'Specializes in eczema, acne therapy, skin allergy diagnostics, and clinical cosmetology.',
            },
            {
                'username': 'dr_verma',
                'first_name': 'Siddharth',
                'last_name': 'Verma',
                'email': 'siddharth.verma@careplus-hospital.in',
                'phone': '+91 98250 66778',
                'department': 'General Medicine',
                'specialization': 'Consultant Physician',
                'qualification': 'MD (Internal Medicine)',
                'experience_years': 16,
                'consultation_fee': Decimal('450.00'),
                'available_days': 'Mon - Sat',
                'available_time': '09:00 AM - 05:00 PM',
                'bio': 'Experienced general physician managing metabolic disorders, infectious diseases, and preventive health.',
            },
        ]

        doctors = {}
        for doc_info in doctors_data:
            u, u_created = User.objects.get_or_create(
                username=doc_info['username'],
                defaults={
                    'first_name': doc_info['first_name'],
                    'last_name': doc_info['last_name'],
                    'email': doc_info['email'],
                    'phone': doc_info['phone'],
                    'role': User.ROLE_DOCTOR,
                },
            )
            if u_created:
                u.set_password('doctor123')
                u.save()

            doc_obj, _ = Doctor.objects.get_or_create(
                user=u,
                defaults={
                    'department': departments[doc_info['department']],
                    'specialization': doc_info['specialization'],
                    'qualification': doc_info['qualification'],
                    'experience_years': doc_info['experience_years'],
                    'consultation_fee': doc_info['consultation_fee'],
                    'available_days': doc_info['available_days'],
                    'available_time': doc_info['available_time'],
                    'bio': doc_info['bio'],
                    'is_available': True,
                },
            )
            doc_obj.department = departments[doc_info['department']]
            doc_obj.specialization = doc_info['specialization']
            doc_obj.qualification = doc_info['qualification']
            doc_obj.experience_years = doc_info['experience_years']
            doc_obj.consultation_fee = doc_info['consultation_fee']
            doc_obj.available_days = doc_info['available_days']
            doc_obj.available_time = doc_info['available_time']
            doc_obj.bio = doc_info['bio']
            doc_obj.is_available = True
            doc_obj.save()
            doctors[doc_info['username']] = doc_obj

        # 4. Patients
        patients_data = [
            {
                'username': 'patient_raj',
                'first_name': 'Raj',
                'last_name': 'Shah',
                'email': 'raj.shah@example.com',
                'phone': '+91 98980 12345',
                'address': '14 Navrangpura Society, Ahmedabad',
                'dob': date(1992, 5, 18),
                'gender': 'Male',
                'blood_group': 'B+',
                'emergency_contact': '+91 98980 54321',
                'medical_history': 'Mild seasonal allergies; no known drug allergies.',
            },
            {
                'username': 'patient_ananya',
                'first_name': 'Ananya',
                'last_name': 'Rao',
                'email': 'ananya.rao@example.com',
                'phone': '+91 98790 67890',
                'address': '22 Satellite Road, Ahmedabad',
                'dob': date(1988, 11, 4),
                'gender': 'Female',
                'blood_group': 'O+',
                'emergency_contact': '+91 98790 11111',
                'medical_history': 'History of occasional migraine.',
            },
        ]

        patients = {}
        for p_info in patients_data:
            u, u_created = User.objects.get_or_create(
                username=p_info['username'],
                defaults={
                    'first_name': p_info['first_name'],
                    'last_name': p_info['last_name'],
                    'email': p_info['email'],
                    'phone': p_info['phone'],
                    'address': p_info['address'],
                    'role': User.ROLE_PATIENT,
                },
            )
            if u_created:
                u.set_password('patient123')
                u.save()

            pat_obj, _ = Patient.objects.get_or_create(
                user=u,
                defaults={
                    'date_of_birth': p_info['dob'],
                    'gender': p_info['gender'],
                    'blood_group': p_info['blood_group'],
                    'emergency_contact': p_info['emergency_contact'],
                    'medical_history': p_info['medical_history'],
                },
            )
            patients[p_info['username']] = pat_obj

        # 5. Appointments, Prescriptions & Bills (only if none exist yet)
        if not Appointment.objects.exists():
            today = timezone.localdate()

            apt1 = Appointment.objects.create(
                patient=patients['patient_raj'],
                doctor=doctors['dr_mehta'],
                department=doctors['dr_mehta'].department,
                appointment_date=today - timedelta(days=2),
                appointment_time='10:00 AM',
                symptoms='Mild chest tightness and elevated blood pressure reading at home.',
                status=Appointment.STATUS_COMPLETED,
            )

            rx1 = Prescription.objects.create(
                appointment=apt1,
                patient=patients['patient_raj'],
                doctor=doctors['dr_mehta'],
                diagnosis='Essential Hypertension (Stage 1) - Routine Evaluation',
                notes='Reduce dietary salt intake, monitor BP twice weekly, 30 min brisk walk daily.',
                follow_up_date=today + timedelta(days=14),
            )
            PrescriptionItem.objects.create(
                prescription=rx1,
                medicine_name='Telmisartan 40mg',
                dosage='40 mg',
                frequency='1-0-0 (Once Morning)',
                duration='15 Days',
                instructions='Take in the morning with water',
            )
            PrescriptionItem.objects.create(
                prescription=rx1,
                medicine_name='Atorvastatin 10mg',
                dosage='10 mg',
                frequency='0-0-1 (At Bedtime)',
                duration='15 Days',
                instructions='After dinner',
            )

            Bill.objects.create(
                patient=patients['patient_raj'],
                appointment=apt1,
                consultation_fee=doctors['dr_mehta'].consultation_fee,
                medicine_charges=Decimal('420.00'),
                lab_charges=Decimal('650.00'),
                other_charges=Decimal('0.00'),
                discount=Decimal('70.00'),
                status=Bill.STATUS_PAID,
                payment_method='UPI',
                paid_at=timezone.now(),
                notes='Consultation + ECG + Pharmacy medicines',
            )

            apt2 = Appointment.objects.create(
                patient=patients['patient_raj'],
                doctor=doctors['dr_verma'],
                department=doctors['dr_verma'].department,
                appointment_date=today + timedelta(days=1),
                appointment_time='11:00 AM',
                symptoms='Annual preventive health checkup and vitamin profile review.',
                status=Appointment.STATUS_CONFIRMED,
            )

            Bill.objects.create(
                patient=patients['patient_raj'],
                appointment=apt2,
                consultation_fee=doctors['dr_verma'].consultation_fee,
                medicine_charges=Decimal('0.00'),
                lab_charges=Decimal('900.00'),
                other_charges=Decimal('100.00'),
                discount=Decimal('0.00'),
                status=Bill.STATUS_UNPAID,
                notes='Preventive health checkup lab panel & consultation',
            )

            Appointment.objects.create(
                patient=patients['patient_ananya'],
                doctor=doctors['dr_patel'],
                department=doctors['dr_patel'].department,
                appointment_date=today,
                appointment_time='02:30 PM',
                symptoms='Recurring frontal headache with mild light sensitivity since 3 days.',
                status=Appointment.STATUS_PENDING,
            )

        if not ContactMessage.objects.exists():
            ContactMessage.objects.create(
                name='Vikram Solanki',
                email='vikram.solanki@example.com',
                phone='+91 98251 99001',
                subject='Executive Health Checkup Package Inquiry',
                message='Hello, could you please share the timings and fasting instructions for the full body health checkup?',
            )

        self.stdout.write(self.style.SUCCESS('Successfully seeded Hospital Management System database!'))
