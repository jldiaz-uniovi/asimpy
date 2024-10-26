from __future__ import annotations

import re
from heapq import heappop, heappush
from itertools import count
from typing import Any, Optional, Union

from events import (
    NORMAL,
    URGENT,
    Event,
    EventPriority,
    Process,
    ProcessRoutine,
    Timeout,
)

SimTime = Union[int, float]


# Excepciones -----------------------------------------------------


class EmptySchedule(Exception):
    """Thrown by an :class:`Environment` if there are no further events to be
    processed."""


class StopSimulation(Exception):
    """Indicates that the simulation should stop now."""

    @classmethod
    def callback(cls, event: Event) -> None:
        # Este método se añadirá como callback al evento que marca el fin de la simulación,
        # de modo que cuando ese evento se procese, se ejecutará este códigp
        if event.ok:
            raise cls(
                event.value
            )  # Caso bien, elevamos StopSimulation con el valor del evento
        else:
            raise event._value  # Hubo problemas, en _value tenemos la excepción a elevar


# Motor de simulación --------------------------------------------
class Environment:
    def __init__(self, initial_time: SimTime = 0, debug: bool = False):
        self._now = initial_time
        self._debug = debug
        self._queue: list[tuple[SimTime, EventPriority, int, Event]] = (
            []
        )  # The list of all currently scheduled events.
        self._eid = count()  # Counter for event IDs
        self._active_proc: Optional[Process] = None

    @property
    def now(self) -> SimTime:
        return self._now

    @property
    def active_process(self) -> Optional[Process]:
        return self._active_proc

    def process(self, generator: ProcessRoutine) -> Process:
        return Process(self, generator)

    def timeout(self, delay: SimTime = 0, value: Optional[Any] = None) -> Timeout:
        return Timeout(self, delay, value)

    def schedule(
        self,
        event: Event,
        priority: EventPriority = NORMAL,
        delay: SimTime = 0,
    ) -> None:
        heappush(self._queue, (self._now + delay, priority, next(self._eid), event))

    def step(self) -> None:
        # Avanzar un paso de simulación
        # Esto supone sacar el evento más próximo de la cola y llamar a todos sus callbacks
        try:
            self._now, _, _, event = heappop(self._queue)
        except IndexError:
            raise EmptySchedule from None  # From None elimina información de excepciones anidadas
            # (en este caso, el IndexError)

        # Sacar todos los callbacks del evento (dejando la lista  None) y procesarlos
        callbacks, event.callbacks = event.callbacks, None  # type: ignore
        if self._debug:
            self.print_debug(event, callbacks)
        try:
            for callback in callbacks:
                callback(event)
        # quizás, al procesar alguno de los callbacks ha ocurrido una excepción
        except StopSimulation:
            # Esta excepción indica que hay que parar la simulación. Pero antes de pararla
            # queremos ejecutar el resto de callbacks del evento actual.
            # Para ello, volvemos a poner los callbacks restantes en el evento y lo planificamos de nuevo
            event.callbacks = callbacks[callbacks.index(callback) + 1 :]
            self.schedule(event, EventPriority(-1))
            raise  # Esto eleva StopSimulation al bucle en run()
            # No acabo de entender esta parte, no sé cuándo se ejecutarían los callbacks restantes

        # Hemos terminado de procesar todos los callbacks del evento. Quizás un callback
        # ha marcado el evento como "no ok", lo que indica que ocurrio un error por lo que
        # debemos elevar una excepción a menos que el evento haya sido "defused"
        if not event._ok and not hasattr(event, "_defused"):
            # En event._value tenemos la excepción a elevar, así que la elevamos
            exc = type(event._value)(*event._value.args)
            exc.__cause__ = event._value
            raise exc

    def run(self, until: Optional[Union[SimTime, Event]] = None) -> Optional[Any]:
        # Bucle de simulación. Es un bucle infinito de llamadas a self.step()
        #
        # Lo que ocurre es que antes de entrar a ese bucle infinito, se
        # planifica el evento de final de simulación, que viene a través del
        # parámetro until
        #
        # Este puede ser un número (el timestamp en que hay que parar)
        # o un evento (el que señalará que hay que parar cuando se procese)
        #
        # Si until es none, no se planifica final de la simulación. Aún así
        # esta finalizará cuando no haya más eventos en la cola
        if until is not None:
            if not isinstance(until, Event):
                # Si until es un timestamp, lo convertimos a un evento
                # que marcará el fin de la simulación.
                at: SimTime = until if isinstance(until, int) else float(until)

                if at <= self.now:
                    raise ValueError(
                        f"until ({at}) must be greater than the current simulation time"
                    )

                # Es un evento "dummy" al que se añadirá luego un callback
                until = Event(self)
                until._ok = True
                until._value = (
                    None  # Valor a retornar cuando termine el bucle de simulación
                )
                self.schedule(until, URGENT, at - self.now)

            elif until.processed:
                # Si until se ha procesado ya, run termina sin entrar siquiera al bucle de eventos
                return until.value

            # Ya sea un evento que hemos recibido como parámetro, o el "dummy" que hemos
            # creado, este evento cuando llegue terminará la simulación. Para ello le añadimos
            # un callback que se ocupará de lanzar la excepción StopSimulation al ser ejecutado
            until.callbacks.append(StopSimulation.callback)

        # Y ahora el verdadero bucle de ejecución de eventos
        try:
            while True:
                self.step()  # Se llama a step() hasta que ocurra una excepción

        except StopSimulation as exc:
            # En este caso el bucle retorna sin errores. Lo que retorna es el valor de la excepción,
            # el cual ha sido asignado en StopSimulation.callback como el valor del evento que marca
            # el final de la simulación (es None en el caso de que la simulación termine en un
            # instante dado como parámetro a run)
            return exc.args[0]  # == until.value

        except EmptySchedule:
            # Este caso es que se han terminado los eventos. Se verifica que el evento until, si lo había, haya sido
            # procesado porque si no sería un error interno (si se acabaron los eventos, éste debería haber
            # sido procesado)
            if until is not None:
                assert not until.triggered
                raise RuntimeError(
                    f'No scheduled events left but "until" event was not '
                    f"triggered: {until}"
                ) from None
        # Esta línea se alcanza si se acabó la lista de eventos y no había until o fue procesado.
        return None

    def print_debug(self, event: Event, callbacks: list[Event]) -> None:
        first_line = f"DEBUG: {self.now:04d}: {event} callbacks=[{', '.join(str(c) for c in callbacks)}]"
        second_line = f"           : _queue = {', '.join('(%s, %s, %s, %s)' % x for x in sorted(self._queue))}"
        resultado = re.sub(r" object at 0x[0-9a-fA-F]+", "", f"{first_line}\n{second_line}")
        print(resultado)
