class X4GoodError(Exception):
    """Erro de domínio; a API traduz cada subclasse para um status HTTP."""


class NotFound(X4GoodError):
    pass


class Forbidden(X4GoodError):
    pass


class Conflict(X4GoodError):
    pass


class InvalidInput(X4GoodError):
    pass


class Unavailable(X4GoodError):
    pass
