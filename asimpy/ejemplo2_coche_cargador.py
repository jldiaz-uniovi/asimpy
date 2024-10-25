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
            # (se puede también convertir en un proceso antes,
            # usando self.env.process() y esperar por el proceso)
            # Esperar por el proceso sería más correcto, porque si ese
            # proceso espera por otro evento, la lista de callbacks
            # de ese evento contendrá al proceso que espera, mientras
            # que si lo invocamos directamente con await, es como
            # si el evento retornado por la otra corutina, fuera
            # devuelta directamente por la corutina actual, y será
            # por tanto el proceso actual el que esté en la lista
            # de callbacks. Desde el punto de vista del funcionamiento
            # es equivalente pero desde un punto de vista lógico
            # parece más correcto que la lista de callbacks contenga
            # al proceso que está cargando el coche, en vez de el proceso run
            # Esto lo implemento "bien" en ejemplo3_coche_cargador.py
            x = await self.charge(charge_duration)
            print(f"  run: {x=}")

            # Por otro lado, usando un await directo, puedo recibir
            # en x el valor retornado por la corutina charge
            # y usando el Proceso en cambio recibo None no sé por qué.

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
