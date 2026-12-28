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
    message = "sign in with Google, or with email and password"


class EmailUnverified(AuthError):
    code = "email_unverified"
    message = "verify your email address first"


class SecondFactorRequired(AuthError):
    code = "second_factor_required"
    message = "sign in with your authenticator app code"


class WrongCode(AuthError):
    code = "wrong_code"
    message = "that code was not accepted; try the next one"


class SecondFactorUnavailable(AuthError):
    code = "unavailable"
    message = "authenticator codes are not set up on the server"


class AlreadyEnrolled(AuthError):
    code = "already_enrolled"
    message = "this account already has an authenticator app"


class NotEnrolled(AuthError):
    code = "not_enrolled"
    message = "set up an authenticator app first"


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


class TooManyCodes(RateLimited):
    message = "too many wrong codes; wait 15 minutes"


class SubmissionLimit(RateLimited):
    message = "you can submit 10 reports an hour; try again later"


class CaseNotFound(DomainError):
    """Absent, or the caller may not view it. The two must look the same."""

    code = "not_found"
    message = "no such case"


class ReportNotFound(DomainError):
    code = "not_found"
    message = "no such report on this case"


class PrecedentNotFound(DomainError):
    code = "not_found"
    message = "no such precedent"


class CopiedText(DomainError):
    code = "copied_text"
    message = "write it in your own words; it repeats a report on this case"


class ContactDetail(DomainError):
    code = "contact_detail"
    message = "remove the phone number or email address"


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


class StaleDraft(DomainError):
    code = "stale_draft"
    message = "the draft cites a retired document; check the answer and confirm"


class DocumentNotFound(DomainError):
    code = "not_found"
    message = "no such document"


class DocumentState(InvalidState):
    message = "the document is not in a state that allows this"


class DuplicateDocument(DomainError):
    code = "duplicate_document"
    message = "this file is already uploaded, or that document is already being replaced"


class FileTooLarge(DomainError):
    code = "file_too_large"
    message = "the file is over 10 MB"


class UnsupportedType(DomainError):
    code = "unsupported_type"
    message = "upload a PDF or DOCX file"


class UnsupportedPhoto(UnsupportedType):
    message = "upload a JPEG, PNG or WebP photo, at most 40 megapixels"


class UploadNotFound(DomainError):
    code = "not_found"
    message = "upload the file first; the upload may have expired"


class StorageUnavailable(DomainError):
    code = "unavailable"
    message = "file storage is unavailable"


class PhotoNotFound(DomainError):
    code = "not_found"
    message = "no such photo"


class InvalidFilename(DomainError):
    code = "validation_failed"
    message = "the file name must be 1 to 255 characters"


class UnreadableDocument(DomainError):
    """The message is stored on the document for the admin, so it never holds internal detail."""

    message = "the file could not be read"

    def __init__(self, message: str | None = None) -> None:
        self.message = message or self.message
        super().__init__(self.message)


class ProviderBusy(DomainError):
    """The AI provider is rate limiting or overloaded. Not the document's fault."""

    message = "the AI provider is busy"


class ProviderFailed(DomainError):
    message = "the AI provider refused the request"


class SearchUnavailable(DomainError):
    """AI is off, or the provider cannot answer now. Cases still work without it."""

    code = "unavailable"
    message = "document search is unavailable"


class NotificationNotFound(DomainError):
    code = "not_found"
    message = "no such notification"
