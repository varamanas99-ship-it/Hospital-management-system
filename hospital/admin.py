from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.urls import reverse
from .models import (
    Appointment,
    Bill,
    Bed,
    ContactMessage,
    Department,
    DoctorReview,
    Doctor,
    EmergencyRegistration,
    LabTestOrder,
    MedicineReminder,
    Notification,
    Patient,
    Prescription,
    PrescriptionItem,
    User,
)


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ('username', 'email', 'first_name', 'last_name', 'role', 'is_staff')
    list_filter = ('role', 'is_staff', 'is_active')
    fieldsets = BaseUserAdmin.fieldsets + (
        ('Hospital Role & Contact', {'fields': ('role', 'phone', 'address')}),
    )


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ('name', 'floor', 'phone_ext', 'created_at')
    prepopulated_fields = {'slug': ('name',)}


@admin.register(Doctor)
class DoctorAdmin(admin.ModelAdmin):
    list_display = ('user', 'department', 'specialization', 'consultation_fee', 'is_available')
    list_filter = ('department', 'is_available')
    search_fields = ('user__first_name', 'user__last_name', 'specialization')


@admin.register(Patient)
class PatientAdmin(admin.ModelAdmin):
    list_display = ('patient_code', 'user', 'gender', 'blood_group', 'created_at')
    search_fields = ('patient_code', 'user__first_name', 'user__last_name', 'user__email')


@admin.register(Appointment)
class AppointmentAdmin(admin.ModelAdmin):
    list_display = ('appointment_number', 'patient', 'doctor', 'appointment_date', 'appointment_time', 'status')
    list_filter = ('status', 'department', 'appointment_date')
    search_fields = ('appointment_number', 'patient__user__first_name', 'doctor__user__first_name')


class PrescriptionItemInline(admin.TabularInline):
    model = PrescriptionItem
    extra = 1


@admin.register(Prescription)
class PrescriptionAdmin(admin.ModelAdmin):
    list_display = ('id', 'appointment', 'patient', 'doctor', 'diagnosis', 'created_at')
    inlines = [PrescriptionItemInline]


@admin.register(Bill)
class BillAdmin(admin.ModelAdmin):
    list_display = ('bill_number', 'patient', 'total_amount', 'status', 'payment_method', 'created_at')
    list_filter = ('status', 'payment_method')


@admin.register(ContactMessage)
class ContactMessageAdmin(admin.ModelAdmin):
    list_display = ('subject', 'name', 'email', 'is_resolved', 'created_at')
    list_filter = ('is_resolved',)


@admin.register(MedicineReminder)
class MedicineReminderAdmin(admin.ModelAdmin):
    list_display = ('medicine_name', 'patient', 'reminder_time', 'end_date', 'is_active')
    list_filter = ('is_active', 'reminder_time')
    search_fields = ('medicine_name', 'patient__user__first_name', 'patient__user__last_name')


@admin.register(LabTestOrder)
class LabTestOrderAdmin(admin.ModelAdmin):
    list_display = ('test_name', 'patient', 'ordered_by', 'status', 'ordered_at')
    list_filter = ('status', 'ordered_at')
    search_fields = ('test_name', 'patient__user__first_name', 'patient__user__last_name')

    def save_model(self, request, obj, form, change):
        previous_status = None
        previous_result = None
        if change:
            previous = LabTestOrder.objects.get(pk=obj.pk)
            previous_status = previous.status
            previous_result = previous.result
        super().save_model(request, obj, form, change)
        if not change or previous_status != obj.status or previous_result != obj.result:
            from .models import Notification

            Notification.objects.create(
                user=obj.patient.user,
                message=f'Lab test update: {obj.test_name} is {obj.status}.',
                url=reverse('patient_dashboard'),
            )


@admin.register(EmergencyRegistration)
class EmergencyRegistrationAdmin(admin.ModelAdmin):
    list_display = ('patient_name', 'phone', 'age', 'status', 'registered_at', 'registered_by')
    list_filter = ('status', 'registered_at')
    search_fields = ('patient_name', 'phone')
    readonly_fields = ('registered_at',)


@admin.register(Bed)
class BedAdmin(admin.ModelAdmin):
    list_display = ('bed_number', 'ward', 'status')
    list_filter = ('ward', 'status')
    search_fields = ('bed_number', 'ward')


@admin.register(DoctorReview)
class DoctorReviewAdmin(admin.ModelAdmin):
    list_display = ('doctor', 'patient', 'rating', 'appointment', 'created_at')
    list_filter = ('rating', 'created_at')
    search_fields = ('doctor__user__first_name', 'patient__user__first_name')
    readonly_fields = ('created_at',)


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ('user', 'message', 'is_read', 'created_at')
    list_filter = ('is_read', 'created_at')
    search_fields = ('user__username', 'message')
