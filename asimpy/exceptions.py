from typing import Any, Optional

class AsimPyException(Exception):
    "Asimpy base class for Exceptions"
    
class Interrupt(AsimPyException):
    def __init__(self, cause: Optional[Any]):
        super().__init__(cause)

    def __str__(self) -> str:
        return f'{self.__class__.__name__}({self.cause!r})'

    @property
    def cause(self) -> Optional[Any]:
        return self.args[0]

