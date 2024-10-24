from core import Environment

# Adaptado de https://simpy.readthedocs.io/en/latest/simpy_intro/process_interaction.html#waiting-for-a-process

class Car(object):
    def __init__(self, env):
        self.env = env
        # Start the run process everytime an instance is created.
        self.action = env.process(self.run())

    async def run(self):
        while True:
            print('Start parking and charging at %d' % self.env.now)
            charge_duration = 5
            # Para esperar por otro proceso basta poner await delante
            await self.charge(charge_duration)

            # Finalizada la carga, podemos conducir otra vez
            print('Start driving at %d' % self.env.now)
            trip_duration = 2
            await self.env.timeout(trip_duration)

    async def charge(self, duration):
        await self.env.timeout(duration)

env = Environment()
car = Car(env)
env.run(until=15)