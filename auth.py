"""Session helpers for authenticated accounts."""

from accounts import lookup_account

SESSION_KEY = 'authenticated'
SESSION_USERNAME_KEY = 'username'
SESSION_ACCOUNT_ID_KEY = 'account_id'
SESSION_PERSON_ID_KEY = 'person_id'
SESSION_IS_ADMIN_KEY = 'is_admin'
SESSION_DISPLAY_NAME_KEY = 'display_name'


def sync_session_account(session: dict) -> dict | None:
    """Load account from DB and refresh session fields (handles pre-migration cookies)."""
    if not is_authenticated(session):
        return None
    account_id = session.get(SESSION_ACCOUNT_ID_KEY)
    username = session.get(SESSION_USERNAME_KEY)
    account = None
    if account_id is not None:
        account = lookup_account(account_id=account_id)
    if account is None and username:
        account = lookup_account(username=username)
    if account:
        login_session(session, account)
    return account


def login_session(session: dict, account: dict) -> None:
    session[SESSION_KEY] = True
    session[SESSION_USERNAME_KEY] = account['username']
    session[SESSION_ACCOUNT_ID_KEY] = account['id']
    session[SESSION_PERSON_ID_KEY] = account.get('person_id')
    session[SESSION_IS_ADMIN_KEY] = bool(account.get('is_admin'))
    session[SESSION_DISPLAY_NAME_KEY] = account.get('display_name') or account['username']


def logout_session(session: dict) -> None:
    for key in (
        SESSION_KEY,
        SESSION_USERNAME_KEY,
        SESSION_ACCOUNT_ID_KEY,
        SESSION_PERSON_ID_KEY,
        SESSION_IS_ADMIN_KEY,
        SESSION_DISPLAY_NAME_KEY,
    ):
        session.pop(key, None)


def is_authenticated(session: dict) -> bool:
    return bool(session.get(SESSION_KEY))


def session_username(session: dict) -> str | None:
    return session.get(SESSION_USERNAME_KEY)


def session_display_name(session: dict) -> str | None:
    return session.get(SESSION_DISPLAY_NAME_KEY)


def session_is_admin(session: dict) -> bool:
    if SESSION_IS_ADMIN_KEY not in session:
        account = sync_session_account(session)
        return bool(account and account.get('is_admin'))
    return bool(session.get(SESSION_IS_ADMIN_KEY))


def secret_key() -> str:
    import os
    key = os.environ.get('CHORE_SECRET_KEY')
    if key:
        return key
    return 'dev-only-change-me-in-production'
