"""Why a request is refused. The API layer turns these into HTTP responses."""


class DomainError(Exception):
    code = "error"
    message = "the request failed"


class AuthError(DomainError):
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


class SubmissionLimit(RateLimited):
    message = "you can submit 10 reports an hour; try again later"


class CaseNotFound(DomainError):
    """Absent, or the caller may not view it. The two must look the same."""

    code = "not_found"
    message = "no such case"


class BadCursor(DomainError):
    code = "bad_request"
    message = "invalid cursor"


class DatabaseUnavailable(DomainError):
    code = "unavailable"
    message = "the service is unavailable"


class InvalidState(DomainError):
    """The case is not in a status that allows this, perhaps because someone got there first."""

    code = "invalid_state"
    message = "the case is not in a state that allows this"
