class Awaitable:
    def __init__(self, n):
        self.n = n

    def __await__(self):
        x = yield self
        print(f"Resultado del yield: {x}")
        return self.n

async def contador():
    a = Awaitable(0)
    print("Contador empieza a ejecutarse")
    c = 0
    print(f"Contador devuelve {c=}")
    try:
        llegó = await a
    except Exception as e:
        print(f"Contador reanudado, pero con excepción {e=}")
    print(f"Contador reanudado, {llegó=}")
    c += 1
    a.n = c
    llegó = await a
    print(f"Contador reanudado, {llegó=}")
    c += 1
    a.n = c
    return c


