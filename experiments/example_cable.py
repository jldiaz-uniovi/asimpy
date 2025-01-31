import asimpy
from functools import wraps
from asimpy_tracing import activate_tracing, SimulationEnd


SIM_DURATION = 100

class Cable:
    """This class represents the propagation through a cable."""

    def __init__(self, env, delay):
        self.env = env
        self.delay = delay
        self.store = asimpy.Store(env)

    async def latency(self, value):
        await self.env.timeout(self.delay)
        self.store.put(value)

    def put(self, value):
        self.env.process(self.latency(value))

    def get(self):
        return self.store.get()


async def sender(env, cable):
    """A process which randomly generates messages."""
    while True:
        # wait for next transmission
        await env.timeout(5)
        cable.put(f'Sender sent this at {env.now}')


async def receiver(env, cable):
    """A process which consumes messages."""
    while True:
        # Get event for message pipe
        msg = await cable.get()
        print(f'Received this at {env.now} while {msg}')


# Setup and start the simulation
print('Event Latency')
env = asimpy.Environment()


# activate_tracing(env, "schedule", "step")

cable = Cable(env, 10)
env.process(sender(env, cable))
env.process(receiver(env, cable))

END = SimulationEnd(env, delay=SIM_DURATION)
env.run(until=END)