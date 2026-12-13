class NotFoundError(Exception):
    def __init__(self, resource: str) -> None:
        self.resource = resource


class ConflictError(Exception):
    def __init__(self, detail: str) -> None:
        self.detail = detail


class BadRequestError(Exception):
    def __init__(self, detail: str) -> None:
        self.detail = detail


class ForbiddenError(Exception):
    def __init__(self, detail: str = "Permission denied.") -> None:
        self.detail = detail


class TransactionCommitError(Exception):
    """A request transaction failed to commit."""
