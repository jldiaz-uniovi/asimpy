from core2 import Environment

# Adaptado de https://simpy.readthedocs.io/en/latest/simpy_intro/basic_concepts.html#our-first-process


async def car(env):
    while True:
        print("Start parking at %d" % env.now)
        parking_duration = 5
        await env.timeout(parking_duration)

        print("Start driving at %d" % env.now)
        trip_duration = 2
        await env.timeout(trip_duration)


env = Environment()
env.process(car(env))

env.run(until=15)
