from decimal import Decimal
from django import forms
from django.contrib.auth import authenticate
from django.utils import timezone
from .models import (
    Appointment,
    Bed,
    Bill,
    ContactMessage,
    Department,
    DoctorReview,
    Doctor,
    EmergencyRegistration,
    FollowUpResponse,
    HealthJournalEntry,
    MedicalReport,
    MedicineReminder,
    Patient,
    Prescription,
    User,
)


class FollowUpDoctorChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, doctor):
        doctor_name = doctor.user.get_display_name()
        parts = [
            f'Dr. {doctor_name}',
            doctor.specialization,
        ]

        test_names = [
            test.test_name
            for test in self.patient.lab_orders.all()
            if test.ordered_by_id == doctor.pk
        ]
        report_names = [
            report.title
            for report in self.patient.medical_reports.all()
        ]
        if test_names:
            parts.append(f"Tests: {', '.join(test_names[:3])}")
        if report_names:
            parts.append(f"Reports: {', '.join(report_names[:3])}")
        return ' — '.join(parts)


class BootstrapFormMixin:
    """Applies Bootstrap 5 classes consistently to all form fields."""

    def _apply_bootstrap_classes(self):
        for field_name, field in self.fields.items():
            widget = field.widget
            if isinstance(widget, forms.CheckboxInput):
                widget.attrs['class'] = (widget.attrs.get('class', '') + ' form-check-input').strip()
            elif isinstance(widget, forms.Select):
                widget.attrs['class'] = (widget.attrs.get('class', '') + ' form-select').strip()
            else:
                widget.attrs['class'] = (widget.attrs.get('class', '') + ' form-control').strip()


class PatientRegistrationForm(BootstrapFormMixin, forms.Form):
    first_name = forms.CharField(max_length=80, widget=forms.TextInput(attrs={'placeholder': 'Enter first name'}))
    last_name = forms.CharField(max_length=80, widget=forms.TextInput(attrs={'placeholder': 'Enter last name'}))
    username = forms.CharField(max_length=80, widget=forms.TextInput(attrs={'placeholder': 'Choose a username'}))
    email = forms.EmailField(widget=forms.EmailInput(attrs={'placeholder': 'name@example.com'}))
    phone = forms.CharField(max_length=20, widget=forms.TextInput(attrs={'placeholder': '+91 98765 43210'}))
    date_of_birth = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={'type': 'date'}),
    )
    gender = forms.ChoiceField(choices=Patient.GENDER_CHOICES)
    blood_group = forms.ChoiceField(choices=Patient.BLOOD_GROUP_CHOICES)
    emergency_contact = forms.CharField(
        max_length=20,
        required=False,
        widget=forms.TextInput(attrs={'placeholder': 'Emergency phone number'}),
    )
    address = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={'rows': 2, 'placeholder': 'Residential address'}),
    )
    medical_history = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={'rows': 2, 'placeholder': 'Allergies, chronic conditions, past surgeries (optional)'}),
    )
    password = forms.CharField(widget=forms.PasswordInput(attrs={'placeholder': 'Create a strong password'}))
    confirm_password = forms.CharField(widget=forms.PasswordInput(attrs={'placeholder': 'Re-enter password'}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap_classes()

    def clean_username(self):
        username = self.cleaned_data['username'].strip()
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError('This username is already taken.')
        return username

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('An account with this email already exists.')
        return email

    def clean(self):
        cleaned = super().clean()
        pw = cleaned.get('password')
        cpw = cleaned.get('confirm_password')
        if pw and cpw and pw != cpw:
            self.add_error('confirm_password', 'Passwords do not match.')
        if pw and len(pw) < 6:
            self.add_error('password', 'Password must be at least 6 characters long.')
        return cleaned


class LoginForm(BootstrapFormMixin, forms.Form):
    role = forms.ChoiceField(
        choices=[
            ('patient', 'Patient'),
            ('doctor', 'Doctor'),
            ('admin', 'Admin'),
        ],
        initial='patient',
        widget=forms.HiddenInput(),
    )
    username = forms.CharField(
        max_length=120,
        widget=forms.TextInput(attrs={'placeholder': 'Username or Email'}),
    )
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={'placeholder': 'Enter your password'}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap_classes()
        self.user_cache = None

    def clean(self):
        cleaned = super().clean()
        identifier = cleaned.get('username', '').strip()
        password = cleaned.get('password')
        selected_role = cleaned.get('role')

        if identifier and password:
            # Allow login by username or email
            lookup_username = identifier
            if '@' in identifier:
                matched = User.objects.filter(email__iexact=identifier).first()
                if matched:
                    lookup_username = matched.username

            user = authenticate(username=lookup_username, password=password)
            if user is None:
                raise forms.ValidationError('Invalid username/email or password.')
            if not user.is_active:
                raise forms.ValidationError('This account is inactive. Please contact hospital admin.')

            actual_role = 'admin' if user.is_admin_role else user.role
            if selected_role and actual_role != selected_role:
                raise forms.ValidationError(
                    f'This account is registered as {actual_role.title()}, not {selected_role.title()}. Please select the {actual_role.title()} tab.'
                )
            self.user_cache = user
        return cleaned


class AppointmentBookingForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Appointment
        fields = ['department', 'doctor', 'appointment_date', 'appointment_time', 'symptoms']
        widgets = {
            'appointment_date': forms.DateInput(attrs={'type': 'date'}),
            'symptoms': forms.Textarea(attrs={'rows': 3, 'placeholder': 'Describe your symptoms or reason for visit'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['department'].empty_label = '-- Select Department --'
        self.fields['doctor'].empty_label = '-- Select Doctor --'
        self.fields['doctor'].queryset = Doctor.objects.filter(is_available=True).select_related('user', 'department')
        self.fields['appointment_date'].widget.attrs['min'] = timezone.localdate().isoformat()
        self._apply_bootstrap_classes()

    def clean_appointment_date(self):
        dt = self.cleaned_data['appointment_date']
        if dt < timezone.localdate():
            raise forms.ValidationError('Appointment date cannot be in the past.')
        return dt


class DepartmentForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Department
        fields = ['name', 'icon', 'floor', 'phone_ext', 'description']
        widgets = {
            'description': forms.Textarea(attrs={'rows': 3, 'placeholder': 'Department overview & services'}),
            'icon': forms.TextInput(attrs={'placeholder': 'e.g. bi-heart-pulse'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap_classes()


class BedForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Bed
        fields = ['bed_number', 'ward', 'status']
        widgets = {
            'bed_number': forms.TextInput(attrs={'placeholder': 'e.g. A-101'}),
            'ward': forms.TextInput(attrs={'placeholder': 'e.g. General Ward'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap_classes()


class DoctorAdminForm(BootstrapFormMixin, forms.Form):
    first_name = forms.CharField(max_length=80)
    last_name = forms.CharField(max_length=80)
    username = forms.CharField(max_length=80)
    email = forms.EmailField()
    phone = forms.CharField(max_length=20, required=False)
    password = forms.CharField(
        required=False,
        widget=forms.PasswordInput(attrs={'placeholder': 'Leave blank to keep existing password (on edit)'}),
    )
    department = forms.ModelChoiceField(queryset=Department.objects.all())
    specialization = forms.CharField(max_length=150)
    qualification = forms.CharField(max_length=150)
    experience_years = forms.IntegerField(min_value=0, initial=5)
    consultation_fee = forms.DecimalField(max_digits=8, decimal_places=2, min_value=0, initial=Decimal('500.00'))
    available_days = forms.CharField(max_length=120, initial='Mon - Sat')
    available_time = forms.CharField(max_length=100, initial='09:00 AM - 05:00 PM')
    bio = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 2}))
    is_available = forms.BooleanField(required=False, initial=True)

    def __init__(self, *args, instance=None, **kwargs):
        self.instance = instance
        super().__init__(*args, **kwargs)
        if instance:
            self.fields['first_name'].initial = instance.user.first_name
            self.fields['last_name'].initial = instance.user.last_name
            self.fields['username'].initial = instance.user.username
            self.fields['email'].initial = instance.user.email
            self.fields['phone'].initial = instance.user.phone
            self.fields['department'].initial = instance.department
            self.fields['specialization'].initial = instance.specialization
            self.fields['qualification'].initial = instance.qualification
            self.fields['experience_years'].initial = instance.experience_years
            self.fields['consultation_fee'].initial = instance.consultation_fee
            self.fields['available_days'].initial = instance.available_days
            self.fields['available_time'].initial = instance.available_time
            self.fields['bio'].initial = instance.bio
            self.fields['is_available'].initial = instance.is_available
        self._apply_bootstrap_classes()

    def clean_username(self):
        username = self.cleaned_data['username'].strip()
        qs = User.objects.filter(username__iexact=username)
        if self.instance:
            qs = qs.exclude(pk=self.instance.user.pk)
        if qs.exists():
            raise forms.ValidationError('Username is already in use.')
        return username

    def clean_password(self):
        pw = self.cleaned_data.get('password', '')
        if not self.instance and not pw:
            raise forms.ValidationError('Password is required when creating a new doctor.')
        if pw and len(pw) < 6:
            raise forms.ValidationError('Password must be at least 6 characters.')
        return pw


class PatientAdminForm(BootstrapFormMixin, forms.Form):
    first_name = forms.CharField(max_length=80)
    last_name = forms.CharField(max_length=80)
    username = forms.CharField(max_length=80)
    email = forms.EmailField()
    phone = forms.CharField(max_length=20, required=False)
    password = forms.CharField(
        required=False,
        widget=forms.PasswordInput(attrs={'placeholder': 'Leave blank to keep existing password (on edit)'}),
    )
    date_of_birth = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    gender = forms.ChoiceField(choices=Patient.GENDER_CHOICES)
    blood_group = forms.ChoiceField(choices=Patient.BLOOD_GROUP_CHOICES)
    emergency_contact = forms.CharField(max_length=20, required=False)
    address = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 2}))
    medical_history = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 2}))

    def __init__(self, *args, instance=None, **kwargs):
        self.instance = instance
        super().__init__(*args, **kwargs)
        if instance:
            self.fields['first_name'].initial = instance.user.first_name
            self.fields['last_name'].initial = instance.user.last_name
            self.fields['username'].initial = instance.user.username
            self.fields['email'].initial = instance.user.email
            self.fields['phone'].initial = instance.user.phone
            self.fields['address'].initial = instance.user.address
            self.fields['date_of_birth'].initial = instance.date_of_birth
            self.fields['gender'].initial = instance.gender
            self.fields['blood_group'].initial = instance.blood_group
            self.fields['emergency_contact'].initial = instance.emergency_contact
            self.fields['medical_history'].initial = instance.medical_history
        self._apply_bootstrap_classes()

    def clean_username(self):
        username = self.cleaned_data['username'].strip()
        qs = User.objects.filter(username__iexact=username)
        if self.instance:
            qs = qs.exclude(pk=self.instance.user.pk)
        if qs.exists():
            raise forms.ValidationError('Username is already in use.')
        return username

    def clean_password(self):
        pw = self.cleaned_data.get('password', '')
        if not self.instance and not pw:
            raise forms.ValidationError('Password is required when creating a new patient.')
        if pw and len(pw) < 6:
            raise forms.ValidationError('Password must be at least 6 characters.')
        return pw


class PrescriptionForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Prescription
        fields = ['diagnosis', 'notes', 'follow_up_date']
        widgets = {
            'diagnosis': forms.TextInput(attrs={'placeholder': 'Primary diagnosis'}),
            'notes': forms.Textarea(attrs={'rows': 2, 'placeholder': 'Dietary advice, lifestyle notes, tests recommended'}),
            'follow_up_date': forms.DateInput(attrs={'type': 'date'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap_classes()


class BillForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Bill
        fields = [
            'patient',
            'appointment',
            'consultation_fee',
            'medicine_charges',
            'lab_charges',
            'other_charges',
            'discount',
            'notes',
        ]
        widgets = {
            'notes': forms.Textarea(attrs={'rows': 2, 'placeholder': 'Billing remarks or item breakdown'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['appointment'].required = False
        self.fields['appointment'].empty_label = '-- Optional Appointment --'
        self._apply_bootstrap_classes()


class MedicineReminderForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = MedicineReminder
        fields = ['medicine_name', 'dosage', 'reminder_time', 'end_date']
        widgets = {
            'reminder_time': forms.TimeInput(attrs={'type': 'time'}),
            'end_date': forms.DateInput(attrs={'type': 'date'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['end_date'].required = False
        self._apply_bootstrap_classes()


class HealthJournalEntryForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = HealthJournalEntry
        fields = ['entry_date', 'entry_text', 'entry_mode']
        widgets = {
            'entry_date': forms.DateInput(attrs={'type': 'date'}),
            'entry_text': forms.Textarea(attrs={
                'rows': 3,
                'placeholder': 'Example: I had a fever today and did not sleep well.',
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap_classes()


class MedicalReportUploadForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = MedicalReport
        fields = ['title', 'report_file']
        widgets = {
            'title': forms.TextInput(attrs={'placeholder': 'Example: CBC Report'}),
            'report_file': forms.ClearableFileInput(attrs={'accept': 'application/pdf,.pdf'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap_classes()

    def clean_report_file(self):
        report_file = self.cleaned_data.get('report_file')
        if not report_file:
            return report_file
        if not report_file.name.lower().endswith('.pdf'):
            raise forms.ValidationError('Please upload a PDF report.')
        if report_file.size > 10 * 1024 * 1024:
            raise forms.ValidationError('PDF report must be 10 MB or smaller.')
        return report_file


class FollowUpForm(BootstrapFormMixin, forms.ModelForm):
    doctor = FollowUpDoctorChoiceField(
        queryset=Doctor.objects.select_related('user').order_by(
            'user__first_name',
            'user__username',
        ),
        empty_label='Select a doctor',
    )

    class Meta:
        model = FollowUpResponse
        fields = ['doctor', 'health_status', 'medicine_issue', 'wants_appointment', 'notes']
        widgets = {
            'health_status': forms.Textarea(attrs={
                'rows': 2,
                'placeholder': 'How are you feeling now?',
            }),
            'medicine_issue': forms.Textarea(attrs={
                'rows': 2,
                'placeholder': 'Are you having any problems with your medicine?',
            }),
            'notes': forms.Textarea(attrs={'rows': 2}),
        }

    def __init__(self, *args, **kwargs):
        patient = kwargs.pop('patient', None)
        super().__init__(*args, **kwargs)
        if patient:
            self.fields['doctor'].patient = patient
            self.fields['doctor'].queryset = Doctor.objects.select_related(
                'user',
            ).order_by('user__first_name', 'user__username')
        self.fields['doctor'].label = 'Doctor'
        self.fields['doctor'].required = True
        self.fields['wants_appointment'].label = 'Do you want to book another appointment?'
        self.fields['notes'].required = False
        self._apply_bootstrap_classes()


class EmergencyRegistrationForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = EmergencyRegistration
        fields = ['patient_name', 'phone', 'age', 'symptoms']
        widgets = {
            'symptoms': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['age'].required = False
        self.fields['age'].widget.attrs.update({'min': 0, 'max': 120})
        self._apply_bootstrap_classes()

    def clean_age(self):
        age = self.cleaned_data.get('age')
        if age is not None and age > 120:
            raise forms.ValidationError('Age must be 120 or below.')
        return age


class DoctorReviewForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = DoctorReview
        fields = ['rating', 'comment']
        widgets = {
            'rating': forms.Select(choices=[(value, f'{value} / 5') for value in range(1, 6)]),
            'comment': forms.Textarea(attrs={'rows': 2, 'maxlength': 1000}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap_classes()


class ContactForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = ContactMessage
        fields = ['name', 'email', 'phone', 'subject', 'message']
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': 'Your Full Name'}),
            'email': forms.EmailInput(attrs={'placeholder': 'Your Email Address'}),
            'phone': forms.TextInput(attrs={'placeholder': 'Phone Number (Optional)'}),
            'subject': forms.TextInput(attrs={'placeholder': 'Subject of Inquiry'}),
            'message': forms.Textarea(attrs={'rows': 4, 'placeholder': 'Write your message or query here...'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap_classes()


class AnalyticsFilterForm(BootstrapFormMixin, forms.Form):
    start_date = forms.DateField(
        label='From',
        widget=forms.DateInput(attrs={'type': 'date'}),
    )
    end_date = forms.DateField(
        label='To',
        widget=forms.DateInput(attrs={'type': 'date'}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap_classes()

    def clean(self):
        cleaned = super().clean()
        start_date = cleaned.get('start_date')
        end_date = cleaned.get('end_date')
        if start_date and end_date and start_date > end_date:
            self.add_error('end_date', 'End date must be on or after the start date.')
        return cleaned
