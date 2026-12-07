import re

from flask_wtf import FlaskForm
from wtforms import BooleanField, PasswordField, SelectField, StringField, SubmitField
from wtforms.validators import DataRequired, Email, EqualTo, Length, ValidationError

from app.models import SUPPORTED_CURRENCIES


def strong_password_validator(_form, field):
    """Enforce uppercase, lowercase, numeric digit, and special character."""
    pw = field.data or ""
    missing = []
    if len(pw) < 8:
        missing.append("at least 8 characters")
    if not re.search(r"[A-Z]", pw):
        missing.append("an uppercase letter")
    if not re.search(r"[a-z]", pw):
        missing.append("a lowercase letter")
    if not re.search(r"\d", pw):
        missing.append("a number")
    if not re.search(r"[^A-Za-z0-9]", pw):
        missing.append("a special character")
    if missing:
        raise ValidationError("Password must include " + ", ".join(missing) + ".")


class RegisterForm(FlaskForm):
    full_name = StringField(
        "Full Name",
        validators=[
            DataRequired(message="Full name is required."),
            Length(min=2, max=120, message="Name must be between 2 and 120 characters."),
        ],
    )
    email = StringField(
        "Email Address",
        validators=[
            DataRequired(message="Email is required."),
            Email(message="Please enter a valid email address."),
            Length(max=150),
        ],
    )
    password = PasswordField(
        "Password",
        validators=[
            DataRequired(message="Password is required."),
            Length(min=8, max=128, message="Password must be at least 8 characters."),
            strong_password_validator,
        ],
    )
    confirm_password = PasswordField(
        "Confirm Password",
        validators=[
            DataRequired(message="Please confirm your password."),
            EqualTo("password", message="Passwords do not match."),
        ],
    )
    submit = SubmitField("Create Account")


class LoginForm(FlaskForm):
    email = StringField(
        "Email Address",
        validators=[
            DataRequired(message="Email is required."),
            Email(message="Please enter a valid email address."),
        ],
    )
    password = PasswordField(
        "Password",
        validators=[DataRequired(message="Password is required.")],
    )
    remember_me = BooleanField("Keep me signed in for 7 days")
    submit = SubmitField("Sign In")


class ForgotPasswordForm(FlaskForm):
    email = StringField(
        "Email Address",
        validators=[
            DataRequired(message="Email is required."),
            Email(message="Please enter a valid email address."),
        ],
    )
    submit = SubmitField("Generate Reset Link")


class ResetPasswordForm(FlaskForm):
    password = PasswordField(
        "New Password",
        validators=[
            DataRequired(message="New password is required."),
            Length(min=8, max=128),
            strong_password_validator,
        ],
    )
    confirm_password = PasswordField(
        "Confirm New Password",
        validators=[
            DataRequired(message="Please confirm your new password."),
            EqualTo("password", message="Passwords do not match."),
        ],
    )
    submit = SubmitField("Reset Password")


class ProfileForm(FlaskForm):
    full_name = StringField(
        "Full Name",
        validators=[DataRequired(message="Full name is required."), Length(min=2, max=120)],
    )
    email = StringField(
        "Email Address",
        validators=[
            DataRequired(message="Email is required."),
            Email(message="Please enter a valid email address."),
            Length(max=150),
        ],
    )
    submit = SubmitField("Save Profile")


class PreferencesForm(FlaskForm):
    preferred_currency = SelectField(
        "Default Currency",
        choices=[(c, c) for c in SUPPORTED_CURRENCIES],
        validators=[DataRequired()],
    )
    date_format = SelectField(
        "Date Format",
        choices=[
            ("%d %b %Y", "DD Mon YYYY (e.g., 07 Dec 2026)"),
            ("%Y-%m-%d", "YYYY-MM-DD (e.g., 2026-12-07)"),
            ("%d/%m/%Y", "DD/MM/YYYY (e.g., 07/12/2026)"),
        ],
        validators=[DataRequired()],
    )
    theme = SelectField(
        "Default Theme",
        choices=[("light", "Light Mode"), ("dark", "Dark Mode")],
        validators=[DataRequired()],
    )
    email_alerts = BooleanField("Email alert notifications")
    budget_alerts = BooleanField("Budget utilization alerts (50% / 80% / 100%)")
    bill_reminders = BooleanField("Upcoming bill & EMI reminders")
    submit = SubmitField("Save Preferences")


class PasswordChangeForm(FlaskForm):
    current_password = PasswordField(
        "Current Password",
        validators=[DataRequired(message="Current password is required.")],
    )
    new_password = PasswordField(
        "New Password",
        validators=[
            DataRequired(message="New password is required."),
            Length(min=8, max=128),
            strong_password_validator,
        ],
    )
    confirm_new_password = PasswordField(
        "Confirm New Password",
        validators=[
            DataRequired(message="Please confirm your new password."),
            EqualTo("new_password", message="New passwords do not match."),
        ],
    )
    submit = SubmitField("Update Password")


class CategoryForm(FlaskForm):
    name = StringField(
        "Category Name",
        validators=[DataRequired(message="Category name is required."), Length(min=2, max=80)],
    )
    type = SelectField(
        "Type",
        choices=[("expense", "Expense"), ("income", "Income")],
        validators=[DataRequired()],
    )
    submit = SubmitField("Add Category")
