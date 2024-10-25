import heapq
from collections import deque
from dataclasses import dataclass
from typing import Coroutine


@dataclass
class ProcessEvent:
    time: int
    proceso: Coroutine
    priority: int = 0

    def __lt__(self, other):
        return (self.time, self.priority) < (other.time, other.priority)


class Awaitable:
    def __init__(self, x):
        self.x = x

    def __await__(self):
        yield self.x


class StopSimulation(Exception):
    pass


def switch_task(x):
    return Awaitable(x)


class Environment:
    def __init__(self):
        self.reloj = 0
        self.ready = deque()
        self.sleeping = []
        self.current = None

    @property
    def now(self):
        return self.reloj

    async def timeout(self, duration):
        next_time = self.reloj + duration
        heapq.heappush(self.sleeping, ProcessEvent(next_time, self.current))
        self.current = None
        await switch_task(next_time)

    def process(self, task: Coroutine):
        self.ready.append(task)
        return task

    def run(self, until=None):
        if until is not None:
            self.process(self.stop_at(until))
        while self.ready or self.sleeping:
            if not self.ready:
                next_task = heapq.heappop(self.sleeping)
                self.reloj = next_task.time
                self.ready.append(next_task.proceso)
            self.current = self.ready.popleft()
            try:
                x = self.current.send(None)
                print(f"{x=}")
                if self.current:
                    self.ready.append(self.current)
            except StopIteration:
                # print(f"Task {debug_info} finished")
                print(f"No more tasks. Simulation ends at {self.now}")
                pass
            except StopSimulation:
                print(f"Simulation stopped at {self.now}")
                break

    async def stop_at(self, until):
        await self.timeout(until - self.now)
        raise StopSimulation()
