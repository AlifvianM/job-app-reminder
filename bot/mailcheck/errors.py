class MailCheckError(Exception):
    """A mail check failed in a way worth telling the user about (message is user-facing)."""
