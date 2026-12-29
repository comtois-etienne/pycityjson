class TypedCityError(Exception):
    """Raised when an operation on a typed city is invalid. `status` is the matching HTTP status."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message = message
        self.status = status
