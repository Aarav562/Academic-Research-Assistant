class SpeechError(Exception):
    """Carries a message for the user. ``retryable`` is False when the recording itself is the problem."""

    def __init__(self, message: str, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable
