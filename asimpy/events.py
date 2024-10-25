from __future__ import annotations

from typing import (
    Union,
    NewType,
    Optional,
    Coroutine,
    Any,
    TypeVar,
    Callable,
    TYPE_CHECKING,
)

if TYPE_CHECKING:
    from types import FrameType
    from core2 import Environment, SimTime

from exceptions import Interrupt

# Tipos -----------------------------------------------------------
EventPriority = NewType("EventPriority", int)
ProcessRoutine = Coroutine["Event", Any, Any]

URGENT: EventPriority = EventPriority(0)
NORMAL: EventPriority = EventPriority(1)
PENDING: object = object()  # Truquillo. Se usa un id de un objeto
# como valor único que no puede ser confundido con otro
# se usará para guardarse en _valor, por lo que es importante
# que no pueda confundirse con cualquier valor que pueda retornar
# cualquier función, de modo que elegir un número o cadena concretos
# podría ser peligroso

EventType = TypeVar("EventType", bound="Event")
EventCallback = Callable[[EventType], None]
EventCallbacks = list[EventCallback]


# Eventos ---------------------------------------------------------
class Event:
    # Un evento mantiene información vital para dirigir la simulación
    # En parte se comporta como un "Future"
    #
    # _ok: indica si el evento ha sido procesado correctamente o ha ocurrido
    #      una excepción durante su procesamiento
    # _value: contiene un valor "retornado" por el procesamiento del evento
    #      si terminó correctamente, o la excepción que ocurrió si no
    # _defused: indica si el evento ha sido "desactivado" para que no lance
    #      excepciones aún si es no _ok
    #  callbacks: es la lista de funciones a invocar cuando este evento
    #      sea procesado (extraido de la lista de eventos)
    #  env: es una referencia al motor de simulación

    _ok: bool
    _defused: bool
    _value: Any = PENDING

    def __init__(self, env: "Environment"):
        self.env = env
        self.callbacks: EventCallbacks = []
        # No se inicializa ni _ok ni _defused de momento.

    def trigger(self, event: Event) -> None:
        # Se inicializan _ok y _value con los valores de otro evento
        # y se planifica el evento actual para ser procesado
        self._ok = event._ok
        self._value = event._value
        self.env.schedule(self)

    def __await__(self):
        # MAGIA NEGRA

        # Gracias a este método mágico, un evento es "awaitable"
        # Al hacer `await evento` se termina ejecutando este __await__
        # que como vemos contiene un yield self, que pausa la ejeución
        # en este punto y devuelve el evento (que será recibido por
        # el bucle de eventos).

        # Cuando se quiera reanudar la ejecución de la corutina
        # se le debe hacer un corutina.send(algo). Eso termina
        # llegando a este __await__, al punto en que estaba parado
        # en el yield, y el "algo" será el valor que recibimos
        # del yield y almacenamos en value

        # Finalmente __await__ retorna ese value, y eso será lo
        # que recibirá como resultado la corutina que estaba
        # parada en el a
        value = yield self
        return value

    @property
    def processed(self) -> bool:
        # Cuando un evento se procesa, su lista de callbacks es ejecutada
        # y reemplazada por None
        return self.callbacks is None

    @property
    def ok(self) -> bool:
        # Si ha sido "triggered" tendrá un valor. Si no, lanzará una
        # excepción AttributeError pues __init__ no le ha dado valor
        return self._ok

    @property
    def value(self) -> Optional[Any]:
        # Acceder al _value del evento, si está disponible (ha sido triggered)
        # Si no lo ha sido, tiene el valor por defecto PENDING y eso
        # causará una excepción
        if self._value is PENDING:
            raise AttributeError(f"Value of {self} is not yet available")
        return self._value

    @property
    def triggered(self) -> bool:
        # Utilidad para saber si ha sido "triggered"
        return self._value is not PENDING

    # Las siguientes metodos sirven para marcar el evento como procesado
    # con éxito o con error

    def succeed(self, value: Optional[Any] = None) -> Event:
        # Marca el evento como exitoso y le asigna el valor pasado como parámetro
        if self._value is not PENDING:
            raise RuntimeError(f"{self} has already been triggered")

        self._ok = True
        self._value = value
        self.env.schedule(self)  # Es planificado para ya mismo
        return self

    def fail(self, exception: Exception) -> Event:
        # Marca el evento como fracaso y le asigna la excepción pasada como parámetro
        if self._value is not PENDING:
            raise RuntimeError(f"{self} has already been triggered")
        if not isinstance(exception, BaseException):
            raise TypeError(f"{exception} is not an exception.")
        self._ok = False
        self._value = exception
        self.env.schedule(self)  # y lo planifica para ahora mismo
        return self

    def __repr__(self) -> str:
        return f"<{self._desc()} object at {id(self):#x}>"

    def __str__(self) -> str:
        return self._desc()

    def _debug_desc(self) -> str:
        value = "PENDING" if self._value is PENDING else self._value
        return f"{self._desc()}[{value}]"

    def _desc(self) -> str:
        """Return a string *Event()*."""
        return f"{self.__class__.__name__}()"


class Timeout(Event):
    # Un evento que se autoplanifica para dentro de un tiempo dado
    def __init__(
        self,
        env: "Environment",
        delay: SimTime,
        value: Optional[Any] = None,
    ):
        if delay < 0:
            raise ValueError(f"Negative delay {delay}")

        # Inicializa todos sus atributos, por lo que se considara "triggered"
        self.env = env
        self.callbacks: EventCallbacks = []
        self._value = value
        self._delay = delay  # Específico de este Evento (para depuración)
        self._ok = True
        env.schedule(self, NORMAL, delay)

    def _desc(self) -> str:
        value_str = "" if self._value is None else f", value={self.value}"
        return f"{self.__class__.__name__}({self._delay}{value_str})[{self.callbacks}]"


class StartCoroutine(Event):
    def __init__(self, env: Environment, process: Process):
        self.env = env
        self.callbacks: EventCallbacks = [process._resume]
        self._value: Any = None
        self._process = process

        self._ok = True
        env.schedule(self, URGENT)

    def _desc(self) -> str:
        return f"{self.__class__.__name__}({self._process.name})"


class Interruption(Event):
    # Cuando se procesa un evento Interruption, se debe interrumpir
    # el proceso (en realidad, enviarle una excepción Interrupt a la
    # corutina que estaba ejecutando)

    def __init__(self, process: Process, cause: Optional[Any]):
        self.env = process.env
        self.callbacks: EventCallbacks = [self._interrupt]
        self._value = Interrupt(cause)
        self._ok = False
        self._defused = True  # Para que el bucle de eventos no eleve la excepción

        if process._value is not PENDING:
            raise RuntimeError(f'{process} has terminated and cannot be interrupted.')

        if process is self.env.active_process:
            raise RuntimeError('A process is not allowed to interrupt itself.')

        self.process = process
        self.env.schedule(self, URGENT)

    def _interrupt(self, event: Event) -> None:
        # Si el proceso ya había terminado, ignoramos la interrupción
        if self.process._value is not PENDING:
            return

        # El proceso que va a ser interrumpido estaba esperando por un evento `_target`
        # pero ya que lo vamos a matar, debemos quitarlo de la lista de callbacks
        self.process._target.callbacks.remove(self.process._resume)

        # Y ahora reanudamos ese proceso, pasando este evento interrupcióm
        # con lo que la interrupción llegará a la corutina que estaba ejecutando
        self.process._resume(self)


class Process(Event):
    def __init__(
        self, env: "Environment", coroutine: ProcessRoutine, debug: bool = False
    ):
        self.env = env
        self._coroutine = coroutine
        self._debug = debug
        self.callbacks: EventCallbacks = []

        # Un proceso está esperando por un evento para continuar su await
        # el evento por que espera se guarda en _target. Inicialmente
        # espera al arranque de la corutina. Después esperará al que
        # devuelva mediante await
        self._target: Event = StartCoroutine(env, self)

    @property
    def target(self) -> Event:
        # Este es el evento por que espera
        return self._target

    def print_debug(self, method, event: Event, prefix=">>>") -> None:
        if self._debug:
            if event is not None:
                print(
                    f"{prefix}   {method} self={self._debug_desc()} event={event._debug_desc()}"
                )
            else:
                print(f"{prefix}   {method} self={self._debug_desc()} event=None")

    def _resume(self, event: Event) -> None:
        # Reanuda la corutina pasándole como parámetro el evento que recibimos como parámetro
        self.env._active_proc = self
        self.print_debug("_resume", event)

        while True:
            try:
                if event._ok:
                    if self._debug:
                        print(
                            f"  Enviando event={event._debug_desc()} a {self._coroutine}"
                        )
                    event = self._coroutine.send(event._value)
                    if self._debug:
                        print(
                            f"  Recibido event={event._debug_desc()} desde {self._coroutine}"
                        )
                else:
                    # The process has no choice but to handle the failed event
                    # (or fail itself).
                    event._defused = True

                    # Create an exclusive copy of the exception for this
                    # process to prevent traceback modifications by other
                    # processes.
                    exc = type(event._value)(*event._value.args)
                    exc.__cause__ = event._value
                    event = self._coroutine.throw(exc)
            except StopIteration as e:
                # Process has terminated.
                event = None  # type: ignore
                self._ok = True
                self._value = e.args[0] if len(e.args) else None
                if self._debug:
                    print(f"  --- ENDED {self=} {self._value=}")
                self.env.schedule(self)
                break
            except BaseException as e:
                # Process has failed.
                event = None  # type: ignore
                self._ok = False
                # Strip the frame of this function from the traceback as it
                # does not add any useful information.
                e.__traceback__ = e.__traceback__.tb_next  # type: ignore
                self._value = e
                self.env.schedule(self)
                break

            # Process returned another event to wait upon.
            try:
                # Be optimistic and blindly access the callbacks attribute.
                if event.callbacks is not None:
                    # The event has not yet been triggered. Register callback
                    # to resume the process if that happens.
                    event.callbacks.append(self._resume)
                    break
            except AttributeError:
                # Our optimism didn't work out, figure out what went wrong and
                # inform the user.
                raise
                if hasattr(event, "callbacks"):
                    raise

                msg = f'Invalid yield value "{event}"'
                descr = _describe_frame(self._coroutine.cr_frame)
                raise RuntimeError(f"\n{descr}{msg}") from None

        self._target = event
        self.env._active_proc = None
        self.print_debug("_resume", event, "<<<")

    def interrupt(self, cause: Optional[Any] = None) -> None:
        # Simplemente se planifica un evento interrupción inmediatamente
        Interruption(self, cause)

    @property
    def name(self) -> str:
        """Name of the function used to start the process."""
        return self._coroutine.__name__  # type: ignore

    def _desc(self) -> str:
        return f"{self.__class__.__name__}({self.name})"


# Funciones auxiliares -------------------------------------------
def _describe_frame(frame: FrameType) -> str:
    """Print filename, line number and function name of a stack frame."""
    filename, name = frame.f_code.co_filename, frame.f_code.co_name
    lineno = frame.f_lineno

    with open(filename) as f:
        for no, line in enumerate(f):
            if no + 1 == lineno:
                return (
                    f'  File "{filename}", line {lineno}, in {name}\n'
                    f"    {line.strip()}\n"
                )
        return f'  File "{filename}", line {lineno}, in {name}\n'
