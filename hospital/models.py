from decimal import Decimal
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone
from django.utils.text import slugify


class User(AbstractUser):
    ROLE_ADMIN = 'admin'
    ROLE_DOCTOR = 'doctor'
    ROLE_PATIENT = 'patient'
    ROLE_CHOICES = [
        (ROLE_ADMIN, 'Admin'),
        (ROLE_DOCTOR, 'Doctor'),
        (ROLE_PATIENT, 'Patient'),
    ]

    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default=ROLE_PATIENT)
    phone = models.CharField(max_length=20, blank=True)
    address = models.TextField(blank=True)

    @property
    def is_admin_role(self):
        return self.role == self.ROLE_ADMIN or self.is_superuser

    @property
    def is_doctor_role(self):
        return self.role == self.ROLE_DOCTOR

    @property
    def is_patient_role(self):
        return self.role == self.ROLE_PATIENT

    def get_display_name(self):
        full = self.get_full_name().strip()
        return full if full else self.username


class Department(models.Model):
    name = models.CharField(max_length=120, unique=True)
    slug = models.SlugField(max_length=140, unique=True, blank=True)
    description = models.TextField()
    icon = models.CharField(max_length=60, default='bi-hospital')
    floor = models.CharField(max_length=50, default='Ground Floor')
    phone_ext = models.CharField(max_length=20, default='101')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class Doctor(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='doctor_profile')
    department = models.ForeignKey(Department, on_delete=models.SET_NULL, null=True, related_name='doctors')
    specialization = models.CharField(max_length=150)
    qualification = models.CharField(max_length=150)
    experience_years = models.PositiveIntegerField(default=1)
    consultation_fee = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal('500.00'))
    available_days = models.CharField(max_length=120, default='Mon - Sat')
    available_time = models.CharField(max_length=100, default='09:00 AM - 05:00 PM')
    bio = models.TextField(blank=True)
    is_available = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['user__first_name', 'user__username']

    def __str__(self):
        return f"Dr. {self.user.get_display_name()} ({self.specialization})"


class Patient(models.Model):
    GENDER_CHOICES = [
        ('Male', 'Male'),
        ('Female', 'Female'),
        ('Other', 'Other'),
    ]
    BLOOD_GROUP_CHOICES = [
        ('A+', 'A+'), ('A-', 'A-'),
        ('B+', 'B+'), ('B-', 'B-'),
        ('AB+', 'AB+'), ('AB-', 'AB-'),
        ('O+', 'O+'), ('O-', 'O-'),
    ]

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='patient_profile')
    patient_code = models.CharField(max_length=20, unique=True, blank=True)
    date_of_birth = models.DateField(null=True, blank=True)
    gender = models.CharField(max_length=15, choices=GENDER_CHOICES, default='Male')
    blood_group = models.CharField(max_length=5, choices=BLOOD_GROUP_CHOICES, default='O+')
    emergency_contact = models.CharField(max_length=20, blank=True)
    medical_history = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def save(self, *args, **kwargs):
        is_new = self.pk is None
        super().save(*args, **kwargs)
        if is_new and not self.patient_code:
            self.patient_code = f"PAT-{self.pk:04d}"
            Patient.objects.filter(pk=self.pk).update(patient_code=self.patient_code)

    @property
    def age(self):
        if not self.date_of_birth:
            return None
        today = timezone.localdate()
        if self.date_of_birth > today:
            return None
        return today.year - self.date_of_birth.year - (
            (today.month, today.day) < (self.date_of_birth.month, self.date_of_birth.day)
        )

    def __str__(self):
        return f"{self.user.get_display_name()} ({self.patient_code})"


class Appointment(models.Model):
    STATUS_PENDING = 'Pending'
    STATUS_CONFIRMED = 'Confirmed'
    STATUS_COMPLETED = 'Completed'
    STATUS_CANCELLED = 'Cancelled'
    STATUS_CHOICES = [
        (STATUS_PENDING, 'Pending'),
        (STATUS_CONFIRMED, 'Confirmed'),
        (STATUS_COMPLETED, 'Completed'),
        (STATUS_CANCELLED, 'Cancelled'),
    ]

    TIME_SLOT_CHOICES = [
        ('09:00 AM', '09:00 AM'),
        ('09:30 AM', '09:30 AM'),
        ('10:00 AM', '10:00 AM'),
        ('10:30 AM', '10:30 AM'),
        ('11:00 AM', '11:00 AM'),
        ('11:30 AM', '11:30 AM'),
        ('12:00 PM', '12:00 PM'),
        ('02:00 PM', '02:00 PM'),
        ('02:30 PM', '02:30 PM'),
        ('03:00 PM', '03:00 PM'),
        ('03:30 PM', '03:30 PM'),
        ('04:00 PM', '04:00 PM'),
        ('04:30 PM', '04:30 PM'),
    ]

    appointment_number = models.CharField(max_length=20, unique=True, blank=True)
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='appointments')
    doctor = models.ForeignKey(Doctor, on_delete=models.CASCADE, related_name='appointments')
    department = models.ForeignKey(Department, on_delete=models.SET_NULL, null=True, related_name='appointments')
    appointment_date = models.DateField()
    appointment_time = models.CharField(max_length=20, choices=TIME_SLOT_CHOICES)
    symptoms = models.TextField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-appointment_date', '-created_at']

    def save(self, *args, **kwargs):
        if self.doctor and not self.department:
            self.department = self.doctor.department
        is_new = self.pk is None
        super().save(*args, **kwargs)
        if is_new and not self.appointment_number:
            self.appointment_number = f"APT-{self.pk:04d}"
            Appointment.objects.filter(pk=self.pk).update(appointment_number=self.appointment_number)

    def __str__(self):
        return f"{self.appointment_number} - {self.patient.user.get_display_name()} with Dr. {self.doctor.user.get_display_name()}"


class Prescription(models.Model):
    appointment = models.OneToOneField(Appointment, on_delete=models.CASCADE, related_name='prescription')
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='prescriptions')
    doctor = models.ForeignKey(Doctor, on_delete=models.CASCADE, related_name='prescriptions')
    diagnosis = models.CharField(max_length=255)
    notes = models.TextField(blank=True)
    follow_up_date = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"Prescription #{self.pk} - {self.patient.user.get_display_name()}"


class PrescriptionItem(models.Model):
    prescription = models.ForeignKey(Prescription, on_delete=models.CASCADE, related_name='items')
    medicine_name = models.CharField(max_length=150)
    dosage = models.CharField(max_length=100, help_text='e.g. 500mg')
    frequency = models.CharField(max_length=100, help_text='e.g. 1-0-1 (Twice Daily)')
    duration = models.CharField(max_length=100, help_text='e.g. 5 Days')
    instructions = models.CharField(max_length=200, blank=True, help_text='e.g. After food')

    def __str__(self):
        return f"{self.medicine_name} ({self.dosage})"


class Bill(models.Model):
    STATUS_UNPAID = 'Unpaid'
    STATUS_PAID = 'Paid'
    STATUS_CHOICES = [
        (STATUS_UNPAID, 'Unpaid'),
        (STATUS_PAID, 'Paid'),
    ]

    PAYMENT_METHOD_CHOICES = [
        ('Cash', 'Cash'),
        ('Card', 'Credit / Debit Card'),
        ('UPI', 'UPI'),
        ('NetBanking', 'Net Banking'),
    ]

    bill_number = models.CharField(max_length=20, unique=True, blank=True)
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='bills')
    appointment = models.OneToOneField(Appointment, on_delete=models.SET_NULL, null=True, blank=True, related_name='bill')
    consultation_fee = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))
    medicine_charges = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))
    lab_charges = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))
    other_charges = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))
    discount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))
    total_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_UNPAID)
    payment_method = models.CharField(max_length=30, choices=PAYMENT_METHOD_CHOICES, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def compute_total(self):
        subtotal = (
            (self.consultation_fee or Decimal('0.00'))
            + (self.medicine_charges or Decimal('0.00'))
            + (self.lab_charges or Decimal('0.00'))
            + (self.other_charges or Decimal('0.00'))
        )
        total = subtotal - (self.discount or Decimal('0.00'))
        return max(total, Decimal('0.00'))

    def save(self, *args, **kwargs):
        self.total_amount = self.compute_total()
        if self.status == self.STATUS_PAID and not self.paid_at:
            self.paid_at = timezone.now()
        is_new = self.pk is None
        super().save(*args, **kwargs)
        if is_new and not self.bill_number:
            self.bill_number = f"INV-{self.pk:04d}"
            Bill.objects.filter(pk=self.pk).update(bill_number=self.bill_number)

    def __str__(self):
        return f"{self.bill_number} - {self.patient.user.get_display_name()} (₹{self.total_amount})"


class ContactMessage(models.Model):
    name = models.CharField(max_length=120)
    email = models.EmailField()
    phone = models.CharField(max_length=20, blank=True)
    subject = models.CharField(max_length=200)
    message = models.TextField()
    is_resolved = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.subject} - {self.name}"


class MedicineReminder(models.Model):
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='medicine_reminders')
    prescription_item = models.ForeignKey(
        PrescriptionItem,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reminders',
    )
    medicine_name = models.CharField(max_length=150)
    dosage = models.CharField(max_length=100, blank=True)
    reminder_time = models.TimeField()
    end_date = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['reminder_time', 'medicine_name']

    def __str__(self):
        return f'{self.medicine_name} reminder for {self.patient}'


class HealthJournalEntry(models.Model):
    MODE_TEXT = 'Text'
    MODE_VOICE = 'Voice'
    MODE_CHOICES = [
        (MODE_TEXT, 'Typed'),
        (MODE_VOICE, 'Voice'),
    ]

    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='health_entries')
    entry_date = models.DateField(default=timezone.localdate)
    entry_text = models.TextField()
    entry_mode = models.CharField(max_length=10, choices=MODE_CHOICES, default=MODE_TEXT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-entry_date', '-created_at']

    def __str__(self):
        return f'Health journal for {self.patient} on {self.entry_date}'


class WeeklyHealthSummary(models.Model):
    METHOD_LOCAL = 'Local summary'
    METHOD_AI = 'AI summary'
    METHOD_CHOICES = [
        (METHOD_LOCAL, 'Local summary'),
        (METHOD_AI, 'AI summary'),
    ]

    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='weekly_summaries')
    week_start = models.DateField()
    summary = models.TextField()
    entry_count = models.PositiveIntegerField(default=0)
    summary_method = models.CharField(max_length=20, choices=METHOD_CHOICES, default=METHOD_LOCAL)
    warning = models.TextField(blank=True)
    generated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-week_start', '-generated_at']
        constraints = [
            models.UniqueConstraint(
                fields=['patient', 'week_start'],
                name='unique_patient_weekly_health_summary',
            ),
        ]

    def __str__(self):
        return f'Weekly summary for {self.patient} ({self.week_start})'


class MedicalReport(models.Model):
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='medical_reports')
    title = models.CharField(max_length=180)
    report_file = models.FileField(upload_to='medical_reports/%Y/%m/')
    extracted_text = models.TextField(blank=True)
    ai_summary = models.TextField()
    analysis_method = models.CharField(max_length=20, default='Local summary')
    analysis_warning = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    analyzed_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.title} for {self.patient}'


class FollowUpResponse(models.Model):
    appointment = models.ForeignKey(
        Appointment,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='follow_ups',
    )
    doctor = models.ForeignKey(
        Doctor,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='follow_up_responses',
    )
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='follow_up_responses')
    health_status = models.TextField()
    medicine_issue = models.TextField(blank=True)
    wants_appointment = models.BooleanField(default=False)
    notes = models.TextField(blank=True)
    ai_response = models.TextField()
    requires_doctor_review = models.BooleanField(default=False)
    doctor_notified_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        appointment_number = self.appointment.appointment_number if self.appointment else 'No appointment'
        return f'Follow-up for {appointment_number}'


class LabTestOrder(models.Model):
    STATUS_ORDERED = 'Ordered'
    STATUS_COLLECTED = 'Sample Collected'
    STATUS_READY = 'Result Ready'
    STATUS_CANCELLED = 'Cancelled'
    STATUS_CHOICES = [
        (STATUS_ORDERED, 'Ordered'),
        (STATUS_COLLECTED, 'Sample Collected'),
        (STATUS_READY, 'Result Ready'),
        (STATUS_CANCELLED, 'Cancelled'),
    ]

    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='lab_orders')
    ordered_by = models.ForeignKey(
        Doctor,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='lab_orders',
    )
    test_name = models.CharField(max_length=150)
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default=STATUS_ORDERED)
    result = models.TextField(blank=True)
    notes = models.TextField(blank=True)
    ordered_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-ordered_at']

    def __str__(self):
        return f'{self.test_name} for {self.patient}'


class EmergencyRegistration(models.Model):
    STATUS_ARRIVED = 'Arrived'
    STATUS_IN_CARE = 'In Care'
    STATUS_DISCHARGED = 'Discharged'
    STATUS_CHOICES = [
        (STATUS_ARRIVED, 'Arrived'),
        (STATUS_IN_CARE, 'In Care'),
        (STATUS_DISCHARGED, 'Discharged'),
    ]

    patient_name = models.CharField(max_length=120)
    phone = models.CharField(max_length=20, blank=True)
    age = models.PositiveSmallIntegerField(null=True, blank=True)
    symptoms = models.TextField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_ARRIVED)
    registered_at = models.DateTimeField(auto_now_add=True)
    registered_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='emergency_registrations',
    )

    class Meta:
        ordering = ['-registered_at']

    def __str__(self):
        return f'{self.patient_name} - {self.registered_at:%Y-%m-%d %H:%M}'


class Bed(models.Model):
    STATUS_AVAILABLE = 'Available'
    STATUS_OCCUPIED = 'Occupied'
    STATUS_MAINTENANCE = 'Maintenance'
    STATUS_CHOICES = [
        (STATUS_AVAILABLE, 'Available'),
        (STATUS_OCCUPIED, 'Occupied'),
        (STATUS_MAINTENANCE, 'Maintenance'),
    ]

    bed_number = models.CharField(max_length=30, unique=True)
    ward = models.CharField(max_length=100)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_AVAILABLE)

    class Meta:
        ordering = ['ward', 'bed_number']

    def __str__(self):
        return f'{self.bed_number} - {self.ward} ({self.status})'


class DoctorReview(models.Model):
    appointment = models.OneToOneField(
        Appointment,
        on_delete=models.CASCADE,
        related_name='review',
    )
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='doctor_reviews')
    doctor = models.ForeignKey(Doctor, on_delete=models.CASCADE, related_name='reviews')
    rating = models.PositiveSmallIntegerField()
    comment = models.TextField(blank=True, max_length=1000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.CheckConstraint(
                condition=models.Q(rating__gte=1, rating__lte=5),
                name='doctor_review_rating_1_to_5',
            ),
        ]

    def __str__(self):
        return f'{self.rating}/5 for Dr. {self.doctor.user.get_display_name()}'


class Notification(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='notifications')
    message = models.CharField(max_length=255)
    url = models.CharField(max_length=255, blank=True)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.user}: {self.message}'


class PatientDoctorConversation(models.Model):
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='doctor_conversations')
    doctor = models.ForeignKey(Doctor, on_delete=models.CASCADE, related_name='patient_conversations')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at']
        constraints = [
            models.UniqueConstraint(
                fields=['patient', 'doctor'],
                name='unique_patient_doctor_conversation',
            ),
        ]

    def __str__(self):
        return f'{self.patient} with Dr. {self.doctor.user.get_display_name()}'


class ChatMessage(models.Model):
    conversation = models.ForeignKey(
        PatientDoctorConversation,
        on_delete=models.CASCADE,
        related_name='messages',
    )
    sender = models.ForeignKey(User, on_delete=models.CASCADE, related_name='sent_chat_messages')
    content = models.CharField(max_length=2000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']

    def __str__(self):
        return f'Message from {self.sender} in chat {self.conversation_id}'


class AdminPatientConversation(models.Model):
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='admin_conversations')
    admin = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        limit_choices_to={'role': User.ROLE_ADMIN},
        related_name='patient_conversations',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at']
        constraints = [
            models.UniqueConstraint(
                fields=['patient', 'admin'],
                name='unique_admin_patient_conversation',
            ),
        ]

    def __str__(self):
        return f'{self.patient} with {self.admin.get_display_name()}'


class AdminPatientChatMessage(models.Model):
    conversation = models.ForeignKey(
        AdminPatientConversation,
        on_delete=models.CASCADE,
        related_name='messages',
    )
    sender = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='sent_admin_chat_messages',
    )
    content = models.CharField(max_length=2000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']

    def __str__(self):
        return f'Message from {self.sender} in admin chat {self.conversation_id}'
