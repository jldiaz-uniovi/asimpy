"""
A collection of utility functions:

.. autosummary::
   start_delayed

"""

from typing import Coroutine
from functools import wraps

from asimpy.core import Environment, SimTime
from asimpy.events import Event, Process, ProcessCoroutine


def start_delayed(
    env: Environment, coroutine: ProcessCoroutine, delay: SimTime
) -> Process:
    """Return a helper process that starts another process for *generator*
    after a certain *delay*.

    :meth:`~asimpy.core.Environment.process()` starts a process at the current
    simulation time. This helper allows you to start a process after a delay of
    *delay* simulation time units::

        >>> from asimpy import Environment
        >>> from asimpy.util import start_delayed
        >>> def my_process(env, x):
        ...     print(f'{env.now}, {x}')
        ...     await env.timeout(1)
        ...
        >>> env = Environment()
        >>> proc = start_delayed(env, my_process(env, 3), 5)
        >>> env.run()
        5, 3

    Raise a :exc:`ValueError` if ``delay <= 0``.

    """
    if delay <= 0:
        raise ValueError(f'delay(={delay}) must be > 0.')

    async def starter() -> Process:
        await env.timeout(delay)
        proc = env.process(coroutine)
        return proc

    return env.process(starter())

# Same idea, but as decorator
def delay_start(delay: SimTime):
    def wrapper(f):
        @wraps(f)
        async def wait_then_start(env: Environment, *args, **kwargs):
            await env.timeout(delay)
            return await f(env, *args, **kwargs)
        return wait_then_start
    return wrapper


def subscribe_at(event: Event) -> None:
    """Register at the *event* to receive an interrupt when it occurs.

    The most common use case for this is to pass
    a :class:`~asimpy.events.Process` to get notified when it terminates.

    Raise a :exc:`RuntimeError` if ``event`` has already occurred.

    """
    env = event.env
    assert env.active_process is not None
    subscriber = env.active_process

    async def signaller(signaller: Event, receiver: Process) -> None:
        result = await signaller
        if receiver.is_alive:
            receiver.interrupt((signaller, result))

    if event.callbacks is not None:
        env.process(signaller(event, subscriber))
    else:
        raise RuntimeError(f'{event} has already terminated.')
