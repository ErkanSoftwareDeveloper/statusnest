"""Rules for new passwords. Sign-in never applies them to existing accounts."""

MIN_PASSWORD_LENGTH = 12


def check_new_password(password: str, account: str) -> None:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters")
    if len(set(password)) < 5:
        raise ValueError("Password must use at least 5 different characters")
    name = account.split("@")[0].casefold()
    if len(name) >= 4 and name in password.casefold():
        raise ValueError("Password must not contain the account name")
