import asimpy

class Inyector:
    def __init__(self, env, _id, periodo):
        self.env = env
        self.periodo = periodo
        self._id = _id
        self.env.process(self.inject())

    async def inject(self):
        while True:
            print(f'Inyector {self._id} inyectando en {self.env.now}')
            await self.env.timeout(self.periodo)
        
env = asimpy.Environment()
for _id, period in enumerate([3, 5, 7]):
    Inyector(env, _id, period)

env.run(until=40)