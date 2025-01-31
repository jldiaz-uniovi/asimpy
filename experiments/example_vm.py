import asimpy

class Vm:
    def __init__(self, env):
        self.env = env
        self.containers = []
        self.images = set()

    async def start(self, avg_time:float):
        await self.env.timeout(avg_time)
        print(f"VM started at {self.env.now}")
        esperando = []
        for c in self.containers:
            esperando.append(self.env.process(c.start(self)))
        await asimpy.AllOf(self.env, esperando)
        print(f"VM ready for requests")


    async def stop(self, avg_time:float):
        esperando = []
        for c in self.containers:
            esperando.append(self.env.process(c.stop(self)))
        await asimpy.AllOf(self.env, esperando)
        print(f"VM stopped at {self.env.now}")

class Container:
    def __init__(self, env, image, avg_time):
        self.env = env
        self.image = image
        self.avg_time = avg_time

    async def start(self, vm:Vm):
        if self.image not in vm.images:
            print(f"{self.env.now}: Downloading image {self.image}")
            await self.env.timeout(self.avg_time)
            vm.images.add(self.image)
        print(f"{self.env.now}: Starting container {self.image}")
        await self.env.timeout(1)
        print(f"{self.env.now}: Container {self.image} started at {self.env.now}")

    async def stop(self, vm:Vm):
        print(f"{self.env.now}: Stopping container {self.image}")
        await self.env.timeout(1)
        print(f"{self.env.now}: Container {self.image} stopped at {self.env.now}")


async def vm_manager(vms):
    esperando = []
    for vm in vms:
        esperando.append(env.process(vm.start(5)))
    await asimpy.AllOf(env, esperando)
    await env.timeout(10)
    esperando = []
    for vm in vms:
        esperando.append(env.process(vm.stop(5)))
    await asimpy.AllOf(env, esperando)




env = asimpy.Environment()
vm1 = Vm(env)
c1 = Container(env, "ubuntu", 2)
c2 = Container(env, "nginx", 1)
vm1.containers.extend([c1, c2])

vm2 = Vm(env)
c1 = Container(env, "mariadb", 1)
c2 = Container(env, "redis", 1)
vm2.containers.extend([c1, c2])


env.process(vm_manager([vm1, vm2]))
env.run()