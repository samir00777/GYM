from apps.accounts.forms import SignUpForm


class GoogleSignUpForm(SignUpForm):
    """What Google does not tell: phone, birthday and the agreement to the terms."""

    password1 = None
    password2 = None

    class Meta(SignUpForm.Meta):
        fields = []

    def __init__(self, *args, email, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.email = email
        self.instance.is_email_verified = True

    def set_password_and_save(self, user, *args, commit=True, **kwargs):
        """No password. The person can choose one later in the account settings."""
        user.set_unusable_password()
        if commit:
            user.save()
        return user
