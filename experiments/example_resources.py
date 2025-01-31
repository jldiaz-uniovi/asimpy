import asimpy
from asimpy_tracing import activate_tracing

async def car(env, name, bcs, driving_time, charge_duration):
    # Simulate driving to the BCS
    await env.timeout(driving_time)

    # Request one of its charging spots
    print('%s arriving at %d' % (name, env.now))
    with bcs.request() as req:
        await req

        # Charge the battery
        print('%s starting to charge at %s' % (name, env.now))
        await env.timeout(charge_duration)
        print('%s leaving the bcs at %s' % (name, env.now))


env = asimpy.Environment()
activate_tracing(env, "step")
activate_tracing(env, "schedule")

bcs = asimpy.Resource(env, capacity=2)        
for i in range(4):
    proc = car(env, 'Car %d' % i, bcs, i*2, 5)
    proc.__name__ = f"car_{i}"
    env.process(proc)

env.run()
