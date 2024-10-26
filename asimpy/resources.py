from __future__ import annotations

from typing import (
    TYPE_CHECKING,
    ClassVar,
    ContextManager,
    Generic,
    MutableSequence,
    Optional,
    Type,
    TypeVar,
    Union,
)

from events import Event, Process
from core2 import Environment, SimTime  # ,  BoundClass

if TYPE_CHECKING:
    from types import TracebackType


ResourceType = TypeVar("ResourceType", bound="BaseResource")


# Un recurso es algo a lo que se le pueden solicitar `.put()` y `.get()`
# y que se comporta como una cola de capacidad limitada, de modo que 
# los primeros put() tienen éxito pero cuando se llena, los put()
# siguientes se encolan.
# También podría limitarse la cantidad de .get() permitidos y si se
# intentan más, se encolan también.
#
# Básicamente `recurso.get()` crea un evento Get, y `recurso.put()` crea
# un evento `Put` y no hace nada más. Es el evento quien se "autogestiona"

# Un evento `Get` al ser creado se añade a una cola de gets pendientes
# en un recurso, pero _no es planificado_ hasta que no se haya
# resuelto con éxito, lo que ocurrirá (o no) al invocar el método
# _trigger_get del recurso

# Análogamente un evento `Put` al ser creado se añade a una cola de puts
# pendientes en un recurso, pero _no es planificado_ hasta que no se haya
# resuelto con éxito, lo que ocurrirá (o no) al invocar el método
# _trigger_put del recurso

# En el momento que un evento Get o Put se resuelva (invocando su método
# succeed), eso lo añadirá inmeditamente a la lista de eventos, por lo que
# será el siguiente en el bucle de eventos. Cuando le llegue el turno
# el bucle de eventos ejecutará todos los callbacks del evento, entre
# los cuales típicamente puede haber un Process._resume de un proceso
# que estaba esperando por el recurso.

class Get(Event, ContextManager["Get"], Generic[ResourceType]):
    # Explicación de la declaración anterior
    # En realidad Get es una subclase de Event. El resto de la declaración
    # es para tener un tipado más explícito a la vez que flexible.
    #
    # ContextManager["Get"] indica que Get es un context manager que gestiona
    # eventos de tipo Get. Esto "obliga" a implementar un método __enter__
    # que devuelva un tipo Get, y de no hacerlo así sería un error
    # en tiempo de chequeo de tipos. También hay que implementar un método
    # __exit__ 
    #
    # Generic[ResourceType] indica que Get es un tipo genérico que depende
    # de ResourceType. Esto permite que Get sea una clase que se especializa
    # en un tipo concreto de recurso. `ResourceType` es un tipo que debe ser
    # una subclase de BaseResource, y que parametriza a la clase Get
    # permitiendo especificar cosas como el tipo que debe aceptar __init__

    """Generic event for requesting to get something from the *resource*.

    This event (and all of its subclasses) can act as context manager and can
    be used with the :keyword:`with` statement to automatically cancel the
    request if an exception (like an :class:`asimpy.exceptions.Interrupt` for
    example) occurs:

    .. code-block:: python

        with res.get() as request:
            item = await request

    """

    def __init__(self, resource: ResourceType):
        # Se inicializa la clase base Event con el entorno del recurso
        super().__init__(resource._env)
        # Se guarda una referencia al recurso
        self.resource = resource
        # Se guarda una referencia al proceso activo (el que está siendo 
        # ejecutado en este momento en el bucle de eventos del simulador)
        # No veo para qué se usa, pero puede ser útil tener la referencia
        # o incluso para imprimir información de depuración
        self.proc = self.env.active_process

        # Añadir a la cola de gets del recurso este evento
        # y añadir un callback para que cuando este evento sea procesado
        # se invoque al método _trigger_put del recurso
        resource.get_queue.append(self)  # pyright: ignore

        # Cuando este evento sea procesado con éxito, el bucle de eventos
        # invocará este callback, lo que es una forma de que el recurso
        # pueda procesar puts pendientes.
        self.callbacks.append(resource._trigger_put)

        # Tras esto, invocamos el método _trigger_get del recurso
        # para intentar hacer este get. Si lo consigue, esa función
        # marcará el evento como exitoso, lo que causará su planificación
        # en el bucle de eventos. Si no lo consigue, el evento no 
        # será planificado, pero quedará en la cola `get_queue` del recurso
        resource._trigger_get(None)

    def __enter__(self) -> Get:
        # Esto es para que pueda actuar como un context manager
        # y al salir del mismo se invoque __exit__
        return self

    def __exit__(
        self,
        exc_type: Optional[Type[BaseException]],
        exc_value: Optional[BaseException],
        traceback: Optional[TracebackType],
    ) -> Optional[bool]:
        # Al salir del contexto, se cancela el intento de get
        self.cancel()
        return None

    def cancel(self) -> None:
        """Cancel this get request.

        This method has to be called if the get request must be aborted, for
        example if a process needs to handle an exception like an
        :class:`~simpy.exceptions.Interrupt`.

        If the get request was created in a :keyword:`with` statement, this
        method is called automatically.

        """
        if not self.triggered:
            # Simplemente quitamos el evento de la cola de gets del recurso
            self.resource.get_queue.remove(self)  # pyright: ignore


class Put(Event, ContextManager["Put"], Generic[ResourceType]):
    # Análogo a la clase Get y en cierto modo simétrico.
    # DOnde Get usaba _trigger_put, Put usa _trigger_get y viceversa
    # y en vez de resource.get_queue se usa resource.put_queue

    """Generic event for requesting to put something into the *resource*.

    This event (and all of its subclasses) can act as context manager and can
    be used with the :keyword:`with` statement to automatically cancel the
    request if an exception (like an :class:`simpy.exceptions.Interrupt` for
    example) occurs:

    .. code-block:: python

        with res.put(item) as request:
            yield request

    """

    def __init__(self, resource: ResourceType):
        super().__init__(resource._env)
        self.resource = resource
        self.proc: Optional[Process] = self.env.active_process

        resource.put_queue.append(self)  # pyright: ignore
        self.callbacks.append(resource._trigger_get)
        resource._trigger_put(None)

    def __enter__(self) -> Put:
        return self

    def __exit__(
        self,
        exc_type: Optional[Type[BaseException]],
        exc_value: Optional[BaseException],
        traceback: Optional[TracebackType],
    ) -> Optional[bool]:
        self.cancel()
        return None

    def cancel(self) -> None:
        """Cancel this put request.

        This method has to be called if the put request must be aborted, for
        example if a process needs to handle an exception like an
        :class:`~simpy.exceptions.Interrupt`.

        If the put request was created in a :keyword:`with` statement, this
        method is called automatically.

        """
        if not self.triggered:
            self.resource.put_queue.remove(self)  # pyright: ignore


PutType = TypeVar("PutType", bound=Put)
GetType = TypeVar("GetType", bound=Get)


# Ahora viene la implementación del recurso en sí, el cual no es 
# un evento, pero procesa eventos Get y Put. En realidad no los
# procesa porque es una clase abstracta. Luego se especializará
# en diferentes tipos de recursos que dan diferentes capacidades
# de sincronización entre procesos.
class BaseResource(Generic[PutType, GetType]):
    """Abstract base class for a shared resource.

    You can :meth:`put()` something into the resources or :meth:`get()`
    something out of it. Both methods return an event that is triggered once
    the operation is completed. If a :meth:`put()` request cannot complete
    immediately (for example if the resource has reached a capacity limit) it
    is enqueued in the :attr:`put_queue` for later processing. Likewise for
    :meth:`get()` requests.

    Subclasses can customize the resource by:

    - providing custom :attr:`PutQueue` and :attr:`GetQueue` types,
    - providing custom :class:`Put` respectively :class:`Get` events,
    - and implementing the request processing behaviour through the methods
      ``_do_get()`` and ``_do_put()``.

    """

    # Se necesita un par de colas donde meter los eventos Get y Put
    # pero cómo implementarlas es configurable. Por defecto son listas

    # ClassVar marca `PutQueue` y `GetQueue` como variables de clase
    # lo que impedirá (dará error con un chequeador de tipo) el que
    # se intente asignar vía `self`
    PutQueue: ClassVar[Type[MutableSequence]] = list
    """The type to be used for the :attr:`put_queue`. It is a plain
    :class:`list` by default. The type must support index access (e.g.
    ``__getitem__()`` and ``__len__()``) as well as provide ``append()`` and
    ``pop()`` operations."""

    GetQueue: ClassVar[Type[MutableSequence]] = list
    """The type to be used for the :attr:`get_queue`. It is a plain
    :class:`list` by default. The type must support index access (e.g.
    ``__getitem__()`` and ``__len__()``) as well as provide ``append()`` and
    ``pop()`` operations."""

    def __init__(self, env: Environment, capacity: Union[float, int]):
        self._env = env
        self._capacity = capacity

        # Lo que si son variables de instancia son las colas de eventos
        # put_queue y get_queue, que son del tipo especificado en PutQueue
        # y GetQueue respectivamente
        #
        # Por defecto serán simples listas vacías
        self.put_queue: MutableSequence[PutType] = self.PutQueue()
        """Queue of pending *put* requests."""
        self.get_queue: MutableSequence[GetType] = self.GetQueue()
        """Queue of pending *get* requests."""

        # Bind event constructors as methods
        # BoundClass.bind_early(self)

    @property
    def capacity(self) -> Union[float, int]:
        """Maximum capacity of the resource."""
        return self._capacity

    # if TYPE_CHECKING:

    def put(self) -> Put:
        """Request to put something into the resource and return a
        :class:`Put` event, which gets triggered once the request
        succeeds."""
        # Se planifica un evento Put instantáneamente y se retorna
        return Put(self)

    def get(self) -> Get:
        """Request to get something from the resource and return a
        :class:`Get` event, which gets triggered once the request
        succeeds."""
        # Se planifica un evento Get instantáneamente y se retorna
        return Get(self)

    # else:
    #     put = BoundClass(Put)
    #     get = BoundClass(Get)

    # Lo que sigue (_do_put y _do_get) son las funciones que realmente harán algo
    # cuando el evento Put o Get respectivamente sea procesado
    # por el bucle de eventos e invoque los callbacks _trigger_put
    # o _trigger_get respectivamente

    # Ya que estamos escribiendo una clase abstracta no implementamos
    # realmente los métodos _do_put y _do_get,

    # En cuanto a los métodos _trigger_put y _trigger_get, sí que se
    # implementan y son básicamente idénticos cambiando put por get
    def _do_put(self, event: PutType) -> Optional[bool]:
        """Perform the *put* operation.

        This method needs to be implemented by subclasses. If the conditions
        for the put *event* are met, the method must trigger the event (e.g.
        call :meth:`Event.succeed()` with an appropriate value).

        This method is called by :meth:`_trigger_put` for every event in the
        :attr:`put_queue`, as long as the return value does not evaluate
        ``False``.
        """
        raise NotImplementedError(self)

    # Este es el callback que se asociará con el evento Put
    def _trigger_put(self, get_event: Optional[GetType]) -> None:
        """This method is called once a new put event has been created or a get
        event has been processed.

        The method iterates over all put events in the :attr:`put_queue` and
        calls :meth:`_do_put` to check if the conditions for the event are met.
        If :meth:`_do_put` returns ``False``, the iteration is stopped early.
        """

        # Maintain queue invariant: All put requests must be untriggered.
        # This code is not very pythonic because the queue interface should be
        # simple (only append(), pop(), __getitem__() and __len__() are
        # required).
        

        # Si tuvieramos garantías de que put_queue es una list, se podría
        # escribir más pythonicamente así:
        #
        # for put_event in self.put_queue[:]:
        #    proceed = self._do_put(put_event)
        #    if put_event.triggered:
        #       self.put_queue.remove(put_event)
        #    if not proceed:
        #       break
          
        idx = 0
        while idx < len(self.put_queue):
            put_event = self.put_queue[idx]
            proceed = self._do_put(put_event)
            if not put_event.triggered:
                idx += 1
            elif self.put_queue.pop(idx) != put_event:
                raise RuntimeError("Put queue invariant violated")

            if not proceed:
                break

    def _do_get(self, event: GetType) -> Optional[bool]:
        """Perform the *get* operation.

        This method needs to be implemented by subclasses. If the conditions
        for the get *event* are met, the method must trigger the event (e.g.
        call :meth:`Event.succeed()` with an appropriate value).

        This method is called by :meth:`_trigger_get` for every event in the
        :attr:`get_queue`, as long as the return value does not evaluate
        ``False``.
        """
        raise NotImplementedError(self)

    def _trigger_get(self, put_event: Optional[PutType]) -> None:
        """Trigger get events.

        This method is called once a new get event has been created or a put
        event has been processed.

        The method iterates over all get events in the :attr:`get_queue` and
        calls :meth:`_do_get` to check if the conditions for the event are met.
        If :meth:`_do_get` returns ``False``, the iteration is stopped early.
        """

        # Maintain queue invariant: All get requests must be untriggered.
        # This code is not very pythonic because the queue interface should be
        # simple (only append(), pop(), __getitem__() and __len__() are
        # required).
        idx = 0
        while idx < len(self.get_queue):
            get_event = self.get_queue[idx]
            proceed = self._do_get(get_event)
            if not get_event.triggered:
                idx += 1
            elif self.get_queue.pop(idx) != get_event:
                raise RuntimeError("Get queue invariant violated")

            if not proceed:
                break


# Particularización de todo lo anterior a una clase Resource
# que es un pool de recursos finitos.
#
# El evento Put genérico se especializa en un evento Request
# El evento Get genérico se especializa en un evento Release
# El BaseResource genérico se especializa en un Resource
#
# NOTA: Es confuso lo anterior... Request no debería ser Get en
# lugar de Put? y Release no debería ser Put en lugar de Get?
#
# No, porque el  BasicResource era en el fondo una cola
# de capacidad limitada, que empezaba vacía. Por tanto
# aqui se está modelando la Request al revés. Cada vez que se hace
# un Request se mete en esa cola, y cuando se hace un Release se saca
# así si la cola se llena, no se pueden hacer más Request lo que 
# de algún modo significa que no hay recursos.
#
# Además, la cola mantiene a quiénes han solicitado (y obtenido) recursos
# lo que puede ser útil para depuración o para implementar políticas
class Request(Put):
    """Request usage of the *resource*. The event is triggered once access is
    granted. Subclass of :class:`simpy.resources.base.Put`.

    If the maximum capacity of users has not yet been reached, the request is
    triggered immediately. If the maximum capacity has been
    reached, the request is triggered once an earlier usage request on the
    resource is released.

    The request is automatically released when the request was created within
    a :keyword:`with` statement.

    """

    resource: Resource

    #: The time at which the request succeeded.
    usage_since: Optional[SimTime] = None

    def __exit__(
        self,
        exc_type: Optional[Type[BaseException]],
        exc_value: Optional[BaseException],
        traceback: Optional[TracebackType],
    ) -> Optional[bool]:
        super().__exit__(exc_type, exc_value, traceback)
        # Don't release the resource on generator cleanups. This seems to
        # create un-claimable circular references otherwise.
        if exc_type is not GeneratorExit:
            self.resource.release(self)
        return None


class Release(Get):
    """Releases the usage of *resource* granted by *request*. This event is
    triggered immediately. Subclass of :class:`simpy.resources.base.Get`.

    """

    def __init__(self, resource: Resource, request: Request):
        self.request = request
        """The request (:class:`Request`) that is to be released."""
        super().__init__(resource)


class Resource(BaseResource):
    """Resource with *capacity* of usage slots that can be requested by
    processes.

    If all slots are taken, requests are enqueued. Once a usage request is
    released, a pending request will be triggered.

    The *env* parameter is the :class:`~simpy.core.Environment` instance the
    resource is bound to.

    """

    def __init__(self, env: Environment, capacity: int = 1):
        if capacity <= 0:
            raise ValueError('"capacity" must be > 0.')

        super().__init__(env, capacity)

        self.users: list[Request] = []
        """List of :class:`Request` events for the processes that are currently
        using the resource."""
        self.queue = self.put_queue
        """Queue of pending :class:`Request` events. Alias of
        :attr:`~simpy.resources.base.BaseResource.put_queue`.
        """

    @property
    def count(self) -> int:
        """Number of users currently using the resource."""
        return len(self.users)

    # if TYPE_CHECKING:

    def request(self) -> Request:
        """Request a usage slot."""
        return Request(self)

    def release(self, request: Request) -> Release:
        """Release a usage slot."""
        return Release(self, request)

    # else:
    #     request = BoundClass(Request)
    #     release = BoundClass(Release)

    def _do_put(self, event: Request) -> None:
        # Verdadero intento de obtener un recurso
        # si no se puede (No cabe el put), no se hace nada
        # en caso contrario, se mete el Request en la lista de usuarios
        # **y se marca como succeeded** la Request, lo que la planificará
        # en el bucle de eventos y causará en general que "despierte" 
        # la corutina, entre los callbacks de la Request estará
        # Process._resume (fue metido ahi por el bucle de eventos
        # cuando la rutina devuelve el control por un await)
        if len(self.users) < self.capacity:
            self.users.append(event)
            event.usage_since = self._env.now
            event.succeed()

    def _do_get(self, event: Release) -> None:
        # Esta no tiene misterio. Nunca puede fracasar un get
        # en este tipo de recurso
        try:
            self.users.remove(event.request)  # type: ignore
        except ValueError:
            pass
        event.succeed()
