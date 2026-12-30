from allauth.socialaccount.adapter import DefaultSocialAccountAdapter

from .models import Patient, User


class HospitalSocialAccountAdapter(DefaultSocialAccountAdapter):
    def save_user(self, request, sociallogin, form=None):
        user = super().save_user(request, sociallogin, form=form)
        if user.role == User.ROLE_PATIENT and not hasattr(user, 'patient_profile'):
            Patient.objects.create(user=user)
        return user
