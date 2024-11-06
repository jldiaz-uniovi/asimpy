from functools import  wraps
from typing import Any
import re
from hashlib import sha1
import simpy
from simpy.events import NORMAL, URGENT
from simpy.core import SimTime, StopSimulation
import simpy.events
from rich.console import Console
console = Console(force_terminal=True)
print = console.print

"""Monkeupatches simpy to print info when an event is scheduled or executed.

When scheduled it prints:

    > sche: <Event>, prio=X, delay=0

When executed it prints:

    - step: t=CLOCK, prio=X eid=N, <Event>, (ok=BOOL), callbacks = [...]

These messages are sanitized to remove unuseful information
"""

def trace_step(env, callback):
    def get_wrapper(env_step, callback):
        """Generate the wrapper for env.step()."""
        @wraps(env_step)
        def tracing_step():
            if len(env._queue):
                t, prio, eid, event = env._queue[0]
                callback(t, prio, eid, event)
            return env_step()
        return tracing_step
    env.step = get_wrapper(env.step, callback)

def trace_schedule(env, callback):
    def get_wrapper(env_schedule, callback):
        """Generate the wrapper for env.step()."""
        @wraps(env_schedule)
        def tracing_schedule(*args, **kwargs):
            callback(*args, **kwargs)
            return env_schedule(*args, **kwargs)
        return tracing_schedule
    env.schedule = get_wrapper(env.schedule, callback)


def mini_hash(hex_value):
    return sha1(hex_value.encode()).hexdigest()[:4]

def monitor_step(t, prio, eid, event):
    msg = f"  - step: {t=}, {prio=}, {eid=}, {event}, callbacks = [blue]{event.callbacks}[/blue]"
    # remove "object at 0x...." part
    msg = re.sub(r' object at 0x([0-9a-f]+)', lambda m: f'_{mini_hash(m.group(1))}', msg)
    # remove "bound method"
    msg = re.sub(r'bound method ', '', msg)
    # Remmove simpy submodules names and leave only the class name, 
    # eg: <simpy.events.Event> is replaced by <Event>
    msg = re.sub(r"<(?:\w+\.)+(\w+)>", r"<\1>",  msg)    
    print(msg)

def monitor_schedule(event, prio=NORMAL, delay=0):
    msg = f"  [red]> sche[/red]: {event}, {prio=}, {delay=}"
    # remove "object at 0x...." part
    msg = re.sub(r' object at 0x([0-9a-f]+)',  lambda m: f'_{mini_hash(m.group(1))}', msg)
    print(msg)


class Initialize(simpy.Event):
    # Simpy Initialize class does not store the process, so we modifiy it
    # to provide in the trace the name of the coroutine being started
    def __init__(self, env: simpy.Environment, process: simpy.Process):
        self.env = env
        self.callbacks: simpy.EventCallbacks = [process._resume]
        self._value: Any = None
        self._ok = True
        self.process = process
        env.schedule(self, URGENT)

    def _desc(self):
        return f'{self.__class__.__name__}({self.process._coroutine.__name__})'

simpy.events.Initialize = Initialize

cases = {
    "step": (trace_step, monitor_step),
    "schedule": (trace_schedule, monitor_schedule),
}

def activate_tracing(env, *what):
    for w in what:
        if w not in cases:
            continue
        decorator, monitor = cases[w]
        decorator(env, monitor)


# Utility class to generate a end of simulation event
# which can be identified as such in the trace
# (instead of the generic Event simpy uses for that)
class SimulationEnd(simpy.Event):
    def __init__(self, env: simpy.Environment, delay: SimTime):
        super().__init__(env)
        self._value: Any = None
        self._ok = True
        self._delay = delay
        env.schedule(self, URGENT, delay)
    
    def _desc(self):
        return f'{self.__class__.__name__}({self._delay})'
    
# Utility decorator to delay the start of a coroutine
def delay_start(delay):
    def wrapper(f):
        @wraps(f)
        async def wait_then_start(env, *args, **kwargs):
            await env.timeout(delay)
            return await f(env, *args, **kwargs)
        return wait_then_start
    return wrapper
