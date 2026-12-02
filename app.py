import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from flask import Flask, flash, redirect, render_template, request, url_for


BASE_DIR = Path(__file__).resolve().parent
ALLOWED_GENDERS = {"Female", "Male", "Other"}
APPOINTMENT_STATUSES = ("Pending", "Approved", "Completed", "Cancelled")

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get(
    "SECRET_KEY", "dev-only-change-this-secret-key"
)
app.config["DATABASE"] = str(BASE_DIR / "database.db")


@contextmanager
def get_db_connection():
    """Open one SQLite connection and always close it after use."""
    connection = sqlite3.connect(app.config["DATABASE"])
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def init_db(database_path=None):
    """Create the database tables when they do not already exist."""
    path = Path(database_path or app.config["DATABASE"])
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS patients (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL,
                age INTEGER NOT NULL CHECK (age BETWEEN 0 AND 130),
                gender TEXT NOT NULL CHECK (gender IN ('Female', 'Male', 'Other')),
                phone TEXT NOT NULL,
                address TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS doctors (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                specialization TEXT NOT NULL,
                phone TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE
            );

            CREATE TABLE IF NOT EXISTS appointments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                patient_id INTEGER NOT NULL,
                doctor_id INTEGER NOT NULL,
                appointment_date TEXT NOT NULL,
                appointment_time TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'Pending'
                    CHECK (status IN ('Pending', 'Approved', 'Completed', 'Cancelled')),
                FOREIGN KEY (patient_id) REFERENCES patients (id) ON DELETE RESTRICT,
                FOREIGN KEY (doctor_id) REFERENCES doctors (id) ON DELETE RESTRICT
            );
            """
        )


def validate_patient_form():
    full_name = request.form.get("full_name", "").strip()
    age_text = request.form.get("age", "").strip()
    gender = request.form.get("gender", "").strip()
    phone = request.form.get("phone", "").strip()
    address = request.form.get("address", "").strip()

    if not all((full_name, age_text, gender, phone, address)):
        return None, "Please complete every patient field."
    try:
        age = int(age_text)
    except ValueError:
        return None, "Age must be a whole number."
    if not 0 <= age <= 130:
        return None, "Age must be between 0 and 130."
    if gender not in ALLOWED_GENDERS:
        return None, "Choose a valid gender."
    if len(full_name) > 100 or len(phone) > 30 or len(address) > 300:
        return None, "Please shorten the name, phone number, or address."

    return {
        "full_name": full_name,
        "age": age,
        "gender": gender,
        "phone": phone,
        "address": address,
    }, None


def validate_doctor_form():
    name = request.form.get("name", "").strip()
    specialization = request.form.get("specialization", "").strip()
    phone = request.form.get("phone", "").strip()
    email = request.form.get("email", "").strip().lower()

    if not all((name, specialization, phone, email)):
        return None, "Please complete every doctor field."
    if len(name) > 100 or len(specialization) > 100 or len(phone) > 30:
        return None, "Please shorten the name, department, or phone number."
    if len(email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        return None, "Enter a valid email address."

    return {
        "name": name,
        "specialization": specialization,
        "phone": phone,
        "email": email,
    }, None


def validate_appointment_form():
    patient_id_text = request.form.get("patient_id", "").strip()
    doctor_id_text = request.form.get("doctor_id", "").strip()
    appointment_date = request.form.get("appointment_date", "").strip()
    appointment_time = request.form.get("appointment_time", "").strip()

    if not all((patient_id_text, doctor_id_text, appointment_date, appointment_time)):
        return None, "Please complete every appointment field."
    try:
        patient_id = int(patient_id_text)
        doctor_id = int(doctor_id_text)
        parsed_date = datetime.strptime(appointment_date, "%Y-%m-%d")
        parsed_time = datetime.strptime(appointment_time, "%H:%M")
    except ValueError:
        return None, "Choose a valid patient, doctor, date, and time."
    if (
        parsed_date.strftime("%Y-%m-%d") != appointment_date
        or parsed_time.strftime("%H:%M") != appointment_time
    ):
        return None, "Choose a valid patient, doctor, date, and time."
    if patient_id < 1 or doctor_id < 1:
        return None, "Choose a valid patient and doctor."

    return {
        "patient_id": patient_id,
        "doctor_id": doctor_id,
        "appointment_date": appointment_date,
        "appointment_time": appointment_time,
    }, None


@app.route("/")
def dashboard():
    with get_db_connection() as connection:
        patient_count = connection.execute(
            "SELECT COUNT(*) FROM patients"
        ).fetchone()[0]
        doctor_count = connection.execute(
            "SELECT COUNT(*) FROM doctors"
        ).fetchone()[0]
        appointment_count = connection.execute(
            "SELECT COUNT(*) FROM appointments"
        ).fetchone()[0]
        recent_appointments = connection.execute(
            """
            SELECT a.id, a.appointment_date, a.appointment_time, a.status,
                   p.full_name AS patient_name, d.name AS doctor_name,
                   d.specialization
            FROM appointments AS a
            JOIN patients AS p ON p.id = a.patient_id
            JOIN doctors AS d ON d.id = a.doctor_id
            ORDER BY a.appointment_date DESC, a.appointment_time DESC, a.id DESC
            LIMIT 5
            """
        ).fetchall()
    return render_template(
        "index.html",
        patient_count=patient_count,
        doctor_count=doctor_count,
        appointment_count=appointment_count,
        recent_appointments=recent_appointments,
    )


@app.route("/patients")
def patients():
    search = request.args.get("search", "").strip()
    with get_db_connection() as connection:
        if search:
            patient_rows = connection.execute(
                """
                SELECT * FROM patients
                WHERE full_name LIKE ? ESCAPE '\\'
                ORDER BY full_name COLLATE NOCASE
                """,
                ("%" + search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%",),
            ).fetchall()
        else:
            patient_rows = connection.execute(
                "SELECT * FROM patients ORDER BY full_name COLLATE NOCASE"
            ).fetchall()
    return render_template("patients.html", patients=patient_rows, search=search)


@app.route("/patients/add", methods=["GET", "POST"])
def add_patient():
    if request.method == "POST":
        patient, error = validate_patient_form()
        if error:
            flash(error, "danger")
            return render_template("add_patient.html", form=request.form)
        with get_db_connection() as connection:
            connection.execute(
                """
                INSERT INTO patients (full_name, age, gender, phone, address)
                VALUES (:full_name, :age, :gender, :phone, :address)
                """,
                patient,
            )
        flash("Patient added successfully.", "success")
        return redirect(url_for("patients"))
    return render_template("add_patient.html", form={})


@app.route("/patients/<int:patient_id>/edit", methods=["GET", "POST"])
def edit_patient(patient_id):
    with get_db_connection() as connection:
        patient = connection.execute(
            "SELECT * FROM patients WHERE id = ?", (patient_id,)
        ).fetchone()
        if patient is None:
            flash("Patient record was not found.", "danger")
            return redirect(url_for("patients"))

        if request.method == "POST":
            updated_patient, error = validate_patient_form()
            if error:
                flash(error, "danger")
                return render_template(
                    "edit_patient.html", patient=patient, form=request.form
                )
            connection.execute(
                """
                UPDATE patients
                SET full_name = :full_name, age = :age, gender = :gender,
                    phone = :phone, address = :address
                WHERE id = :id
                """,
                {**updated_patient, "id": patient_id},
            )
        else:
            return render_template(
                "edit_patient.html", patient=patient, form=dict(patient)
            )
    flash("Patient information updated.", "success")
    return redirect(url_for("patients"))


@app.route("/patients/<int:patient_id>/delete", methods=["POST"])
def delete_patient(patient_id):
    try:
        with get_db_connection() as connection:
            cursor = connection.execute(
                "DELETE FROM patients WHERE id = ?", (patient_id,)
            )
            if cursor.rowcount == 0:
                flash("Patient record was not found.", "danger")
            else:
                flash("Patient deleted successfully.", "success")
    except sqlite3.IntegrityError:
        flash(
            "This patient has appointments. Delete those appointments before deleting the patient.",
            "danger",
        )
    return redirect(url_for("patients"))


@app.route("/doctors")
def doctors():
    with get_db_connection() as connection:
        doctor_rows = connection.execute(
            "SELECT * FROM doctors ORDER BY name COLLATE NOCASE"
        ).fetchall()
    return render_template("doctors.html", doctors=doctor_rows)


@app.route("/doctors/add", methods=["GET", "POST"])
def add_doctor():
    if request.method == "POST":
        doctor, error = validate_doctor_form()
        if error:
            flash(error, "danger")
            return render_template("add_doctor.html", form=request.form)
        try:
            with get_db_connection() as connection:
                connection.execute(
                    """
                    INSERT INTO doctors (name, specialization, phone, email)
                    VALUES (:name, :specialization, :phone, :email)
                    """,
                    doctor,
                )
        except sqlite3.IntegrityError:
            flash("A doctor with that email address already exists.", "danger")
            return render_template("add_doctor.html", form=request.form)
        flash("Doctor added successfully.", "success")
        return redirect(url_for("doctors"))
    return render_template("add_doctor.html", form={})


@app.route("/doctors/<int:doctor_id>/edit", methods=["GET", "POST"])
def edit_doctor(doctor_id):
    with get_db_connection() as connection:
        doctor = connection.execute(
            "SELECT * FROM doctors WHERE id = ?", (doctor_id,)
        ).fetchone()
        if doctor is None:
            flash("Doctor record was not found.", "danger")
            return redirect(url_for("doctors"))

        if request.method == "POST":
            updated_doctor, error = validate_doctor_form()
            if error:
                flash(error, "danger")
                return render_template(
                    "edit_doctor.html", doctor=doctor, form=request.form
                )
            try:
                connection.execute(
                    """
                    UPDATE doctors
                    SET name = :name, specialization = :specialization,
                        phone = :phone, email = :email
                    WHERE id = :id
                    """,
                    {**updated_doctor, "id": doctor_id},
                )
            except sqlite3.IntegrityError:
                flash("A doctor with that email address already exists.", "danger")
                return render_template(
                    "edit_doctor.html", doctor=doctor, form=request.form
                )
        else:
            return render_template(
                "edit_doctor.html", doctor=doctor, form=dict(doctor)
            )
    flash("Doctor information updated.", "success")
    return redirect(url_for("doctors"))


@app.route("/doctors/<int:doctor_id>/delete", methods=["POST"])
def delete_doctor(doctor_id):
    try:
        with get_db_connection() as connection:
            cursor = connection.execute(
                "DELETE FROM doctors WHERE id = ?", (doctor_id,)
            )
            if cursor.rowcount == 0:
                flash("Doctor record was not found.", "danger")
            else:
                flash("Doctor deleted successfully.", "success")
    except sqlite3.IntegrityError:
        flash(
            "This doctor has appointments. Delete those appointments before deleting the doctor.",
            "danger",
        )
    return redirect(url_for("doctors"))


@app.route("/appointments")
def appointments():
    with get_db_connection() as connection:
        appointment_rows = connection.execute(
            """
            SELECT a.*, p.full_name AS patient_name, d.name AS doctor_name,
                   d.specialization
            FROM appointments AS a
            JOIN patients AS p ON p.id = a.patient_id
            JOIN doctors AS d ON d.id = a.doctor_id
            ORDER BY a.appointment_date DESC, a.appointment_time DESC, a.id DESC
            """
        ).fetchall()
    return render_template(
        "appointments.html",
        appointments=appointment_rows,
        statuses=APPOINTMENT_STATUSES,
    )


@app.route("/appointments/add", methods=["GET", "POST"])
def add_appointment():
    if request.method == "POST":
        appointment, error = validate_appointment_form()
        if error:
            flash(error, "danger")
            return _render_appointment_form(request.form)
        try:
            with get_db_connection() as connection:
                connection.execute(
                    """
                    INSERT INTO appointments
                        (patient_id, doctor_id, appointment_date, appointment_time)
                    VALUES
                        (:patient_id, :doctor_id, :appointment_date, :appointment_time)
                    """,
                    appointment,
                )
        except sqlite3.IntegrityError:
            flash("Select a patient and doctor that still exist.", "danger")
            return _render_appointment_form(request.form)
        flash("Appointment booked successfully.", "success")
        return redirect(url_for("appointments"))
    return _render_appointment_form({})


def _render_appointment_form(form):
    with get_db_connection() as connection:
        patient_rows = connection.execute(
            "SELECT id, full_name FROM patients ORDER BY full_name COLLATE NOCASE"
        ).fetchall()
        doctor_rows = connection.execute(
            "SELECT id, name, specialization FROM doctors ORDER BY name COLLATE NOCASE"
        ).fetchall()
    return render_template(
        "add_appointment.html",
        patients=patient_rows,
        doctors=doctor_rows,
        form=form,
    )


@app.route("/appointments/<int:appointment_id>/status", methods=["POST"])
def update_appointment_status(appointment_id):
    status = request.form.get("status", "").strip()
    if status not in APPOINTMENT_STATUSES:
        flash("Choose a valid appointment status.", "danger")
        return redirect(url_for("appointments"))
    with get_db_connection() as connection:
        cursor = connection.execute(
            "UPDATE appointments SET status = ? WHERE id = ?",
            (status, appointment_id),
        )
        if cursor.rowcount == 0:
            flash("Appointment was not found.", "danger")
        else:
            flash("Appointment status updated.", "success")
    return redirect(url_for("appointments"))


@app.route("/appointments/<int:appointment_id>/delete", methods=["POST"])
def delete_appointment(appointment_id):
    with get_db_connection() as connection:
        cursor = connection.execute(
            "DELETE FROM appointments WHERE id = ?", (appointment_id,)
        )
        if cursor.rowcount == 0:
            flash("Appointment was not found.", "danger")
        else:
            flash("Appointment deleted successfully.", "success")
    return redirect(url_for("appointments"))


with app.app_context():
    init_db()


if __name__ == "__main__":
    app.run(debug=True)
