document.addEventListener('DOMContentLoaded', () => {
    // Auto-dismiss alerts after 5 seconds
    const alerts = document.querySelectorAll('.alert-dismissible');
    alerts.forEach((alertEl) => {
        setTimeout(() => {
            if (window.bootstrap && bootstrap.Alert) {
                const instance = bootstrap.Alert.getOrCreateInstance(alertEl);
                instance.close();
            }
        }, 5500);
    });

    // Dynamic Department -> Doctor dropdown filtering on Appointment Booking page
    const deptSelect = document.getElementById('id_department');
    const docSelect = document.getElementById('id_doctor');
    const docInfoCard = document.getElementById('doctor-preview-card');

    if (deptSelect && docSelect && docSelect.dataset.apiUrl) {
        const updateDoctorPreview = (doctors) => {
            if (!docInfoCard) return;
            const selectedId = docSelect.value;
            const match = doctors.find((d) => String(d.id) === String(selectedId));
            if (match) {
                docInfoCard.classList.remove('d-none');
                docInfoCard.innerHTML = `
                    <div class="d-flex justify-content-between align-items-start flex-wrap gap-2">
                        <div>
                            <h6 class="mb-1 fw-bold text-primary">${match.name}</h6>
                            <div class="small text-muted">${match.specialization} &bull; ${match.department_name}</div>
                            <div class="small mt-1"><i class="bi bi-clock me-1"></i>${match.available_days} (${match.available_time})</div>
                        </div>
                        <span class="badge bg-success-subtle text-success fs-6">Fee: ₹${match.fee}</span>
                    </div>
                `;
            } else {
                docInfoCard.classList.add('d-none');
            }
        };

        let cachedDoctors = [];

        const loadDoctors = async (preserveSelected = false) => {
            const deptId = deptSelect.value;
            const currentDocId = preserveSelected ? docSelect.value : '';
            try {
                const url = `${docSelect.dataset.apiUrl}?department_id=${encodeURIComponent(deptId)}`;
                const res = await fetch(url);
                const payload = await res.json();
                cachedDoctors = payload.doctors || [];

                docSelect.innerHTML = '<option value="">-- Select Doctor --</option>';
                cachedDoctors.forEach((doc) => {
                    const opt = document.createElement('option');
                    opt.value = doc.id;
                    opt.textContent = `${doc.name} (${doc.specialization}) - ₹${doc.fee}`;
                    if (String(doc.id) === String(currentDocId)) {
                        opt.selected = true;
                    }
                    docSelect.appendChild(opt);
                });
                updateDoctorPreview(cachedDoctors);
            } catch (err) {
                console.error('Failed to load doctors:', err);
            }
        };

        deptSelect.addEventListener('change', () => loadDoctors(false));
        docSelect.addEventListener('change', () => updateDoctorPreview(cachedDoctors));
        loadDoctors(true);
    }

    // Live Bill Total Calculation on Admin Billing Form
    const billFields = ['id_consultation_fee', 'id_medicine_charges', 'id_lab_charges', 'id_other_charges', 'id_discount'];
    const totalPreview = document.getElementById('bill-total-preview');
    if (totalPreview) {
        const recalcBill = () => {
            const val = (id) => parseFloat(document.getElementById(id)?.value || '0') || 0;
            const subtotal = val('id_consultation_fee') + val('id_medicine_charges') + val('id_lab_charges') + val('id_other_charges');
            const total = Math.max(0, subtotal - val('id_discount'));
            totalPreview.textContent = `₹${total.toFixed(2)}`;
        };
        billFields.forEach((id) => {
            const el = document.getElementById(id);
            if (el) el.addEventListener('input', recalcBill);
        });
        recalcBill();
    }
});
