
from django.shortcuts import redirect


class AdminOnlyPortalMiddleware:
    """
    Separate Admin, Doctor and Patient portals.
    Users cannot access another role's portal.
    """

    ADMIN_ALLOWED_PREFIXES = (
        '/dashboard/admin/',
        '/appointments/',
        '/api/doctors-by-department/',
        '/api/assistant/',
        '/prescriptions/',
        '/bills/',
        '/logout/',
        '/django-admin/',
        '/static/',
        '/media/',
    )

    DOCTOR_ALLOWED_PREFIXES = (
        '/dashboard/doctor/',
        '/appointments/',
        '/api/doctors-by-department/',
        '/api/assistant/',
        '/prescriptions/',
        '/logout/',
        '/static/',
        '/media/',
    )

    PATIENT_ALLOWED_PREFIXES = (
        '/dashboard/patient/',
        '/appointments/',
        '/api/doctors-by-department/',
        '/api/assistant/',
        '/prescriptions/',
        '/bills/',
        '/logout/',
        '/static/',
        '/media/',
    )

    PUBLIC_PATHS = ('/', '/about/', '/departments/', '/doctors/', '/contact/')
    ADMIN_BLOCKED_PATHS = (
        '/about/',
        '/departments/',
        '/doctors/',
        '/contact/',
        '/appointments/book/',
        '/api/doctors-by-department/',
    )
    DOCTOR_BLOCKED_PATHS = PUBLIC_PATHS + (
        '/appointments/book/',
        '/api/doctors-by-department/',
    )
    DASHBOARD_PATH = '/dashboard/'

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):

        user = getattr(request, 'user', None)

        if user and user.is_authenticated:

            path = request.path

            # ADMIN PORTAL
            if user.is_admin_role:

                allowed = (
                    path == '/'
                    or (
                        path not in self.ADMIN_BLOCKED_PATHS
                        and (
                            path == self.DASHBOARD_PATH
                            or any(
                                path.startswith(prefix)
                                for prefix in self.ADMIN_ALLOWED_PREFIXES
                            )
                        )
                    )
                )

                if not allowed:
                    return redirect('admin_dashboard')

            # DOCTOR PORTAL
            elif user.is_doctor_role:

                allowed = (
                    path == '/'
                    or (
                        path not in self.DOCTOR_BLOCKED_PATHS
                        and (
                            path == self.DASHBOARD_PATH
                            or any(
                                path.startswith(prefix)
                                for prefix in self.DOCTOR_ALLOWED_PREFIXES
                            )
                        )
                    )
                )

                if not allowed:
                    return redirect('doctor_dashboard')

            # PATIENT PORTAL
            elif user.is_patient_role:

                allowed = (
                    path in self.PUBLIC_PATHS
                    or path == self.DASHBOARD_PATH
                    or any(
                        path.startswith(prefix)
                        for prefix in self.PATIENT_ALLOWED_PREFIXES
                    )
                )

                if not allowed:
                    return redirect('patient_dashboard')

        return self.get_response(request)
