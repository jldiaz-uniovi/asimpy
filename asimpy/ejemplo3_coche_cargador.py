from core2 import Environment

# Adaptado de https://simpy.readthedocs.io/en/latest/simpy_intro/process_interaction.html#waiting-for-a-process


class Car(object):
    def __init__(self, env):
        self.env = env
        # Start the run process everytime an instance is created.
        self.action = env.process(self.run())

    async def run(self):
        while True:
            print("Start parking and charging at %d" % self.env.now)
            charge_duration = 5
            # Para esperar por otro proceso basta poner await delante
            # O bien convertirlo en proceso
            # Esperar por un proceso es lo mismo que esperar por una corutina
            # pero con la posibilidad de tener un "handle" para interrumpirlo
            proceso_carga = self.env.process(self.charge(charge_duration))
            x = await proceso_carga
            print(f"  run: {x=}")

            # Finalizada la carga, podemos conducir otra vez
            print("Start driving at %d" % self.env.now)
            trip_duration = 2
            await self.env.timeout(trip_duration)

    async def charge(self, duration):
        x = await self.env.timeout(duration)
        print(f"  charge: {x=}")
        return "Cargado!"


env = Environment()
car = Car(env)
env.run(until=15)
