class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, detail: str | None = None):
        super().__init__(message)
        self.detail = detail  # optional tool output shown to the operator
        self.status = status
        self.code = code
        self.message = message
