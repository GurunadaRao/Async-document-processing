"""Why a caller is refused. The API layer turns these into HTTP responses."""


class AuthError(Exception):
    code = "forbidden"
    message = "not allowed"


class InvalidToken(AuthError):
    code = "unauthorized"
    message = "invalid or missing token"


class SignInUnavailable(AuthError):
    """A fault on our side or the provider's, never the caller's."""

    code = "unavailable"
    message = "sign-in is unavailable"


class ProviderNotAllowed(AuthError):
    code = "provider_not_allowed"
    message = "sign in with Google"


class EmailUnverified(AuthError):
    code = "email_unverified"
    message = "verify your email address first"


class SecondFactorRequired(AuthError):
    code = "second_factor_required"
    message = "sign in with your authenticator app code"


class SignInTooOld(AuthError):
    code = "sign_in_too_old"
    message = "sign in again to do this"


class Forbidden(AuthError):
    pass


class RateLimited(AuthError):
    code = "rate_limited"
    message = "too many requests"

    def __init__(self, retry_after: int) -> None:
        super().__init__(self.message)
        self.retry_after = retry_after
