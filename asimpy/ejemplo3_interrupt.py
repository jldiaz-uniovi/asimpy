# Adaptado de https://simpy.readthedocs.io/en/latest/simpy_intro/process_interaction.html#interrupting-another-process

import asimpy


async def driver(env, car):
    await env.timeout(3)
    car.action.interrupt()


class Car(object):
    def __init__(self, env):
        self.env = env
        self.action = env.process(self.run())

    async def run(self):
        while True:
            print("Start parking and charging at %d" % self.env.now)
            charge_duration = 5
            # We may get interrupted while charging the battery
            try:
                await self.env.process(self.charge(charge_duration))
            except asimpy.Interrupt:
                # When we received an interrupt, we stop charging and
                # switch to the "driving" state
                print("Was interrupted. Hope, the battery is full enough ...")

            print("Start driving at %d" % self.env.now)
            trip_duration = 2
            await self.env.timeout(trip_duration)

    async def charge(self, duration):
        await self.env.timeout(duration)


env = asimpy.Environment()
car = Car(env)
env.process(driver(env, car))
env.run(until=15)
