"""
Test asynchronous interrupts.

"""

import re

import pytest

import asimpy


def test_interruption(env):
    """Processes can be interrupted while waiting for other events."""

    async def interruptee(env):
        with pytest.raises(asimpy.Interrupt, match='interrupt!'):
            await env.timeout(10)

    async def interruptor(env):
        child_process = env.process(interruptee(env))
        await env.timeout(5)
        child_process.interrupt('interrupt!')

    env.process(interruptor(env))
    env.run()


def test_concurrent_interrupts(env, log):
    """Concurrent interrupts are scheduled in the order in which they
    occurred.

    """

    async def fox(env, log):
        while True:
            try:
                await env.timeout(10)
            except asimpy.Interrupt as interrupt:
                log.append((env.now, interrupt.cause))

    async def farmer(env, name, fox):
        fox.interrupt(name)
        await env.timeout(1)

    fantastic_mr_fox = env.process(fox(env, log))
    for name in ('boggis', 'bunce', 'beans'):
        env.process(farmer(env, name, fantastic_mr_fox))

    env.run(20)
    assert log == [(0, 'boggis'), (0, 'bunce'), (0, 'beans')]


def test_concurrent_interrupts_and_events(env, log):
    """Interrupts interrupt a process while waiting for an event. Even if the
    event has happened concurrently with the interrupt."""

    async def fox(env, coup, log):
        while True:
            try:
                await coup
                log.append(f'coup completed at {env.now}')
            except asimpy.Interrupt:
                log.append(f'coup interrupted at {env.now}')
            else:
                return

    async def master_plan(env, fox, coup):
        await env.timeout(1)
        # Succeed and interrupt concurrently.
        coup.succeed()
        fox.interrupt()

    coup = env.event()
    fantastic_mr_fox = env.process(fox(env, coup, log))
    env.process(master_plan(env, fantastic_mr_fox, coup))

    env.run(5)
    assert log == ['coup interrupted at 1', 'coup completed at 1']


def test_init_interrupt(env):
    """An interrupt should always be executed after the Initialize event at the
    same time."""

    async def child(env):
        try:
            await env.timeout(10)
            pytest.fail('Should have been interrupted.')
        except asimpy.Interrupt:
            assert env.now == 0

    async def root(env):
        child_proc = env.process(child(env))
        child_proc.interrupt()

        await env.timeout(1)

    env.process(root(env))
    env.run()


def test_interrupt_terminated_process(env):
    """Dead processes cannot be interrupted."""

    async def child(env):
        await env.timeout(1)

    async def parent(env):
        child_proc = env.process(child(env))

        # Wait long enough so that child_proc terminates.
        await env.timeout(2)
        ei = pytest.raises(RuntimeError, child_proc.interrupt)
        assert re.match(
            r'<Process\(child\) object at 0x.*> has terminated '
            r'and cannot be interrupted.',
            ei.value.args[0],
        )

        await env.timeout(1)

    env.process(parent(env))
    env.run()


def test_multiple_interrupts(env):
    """Interrupts on dead processes are discarded. If there are multiple
    concurrent interrupts on a process and the latter dies after
    handling the first interrupt, the remaining ones are silently
    ignored.

    """

    async def child(env):
        try:
            await env.timeout(1)
        except asimpy.Interrupt as i:
            return i.cause

    async def parent(env):
        c = env.process(child(env))
        await env.timeout(0)
        c.interrupt(1)
        c.interrupt(2)
        result = await c
        assert result == 1

    env.process(parent(env))
    env.run()


def test_interrupt_self(env):
    """A process should not be able to interrupt itself."""

    async def pem(env):
        pytest.raises(RuntimeError, env.active_process.interrupt)
        await env.timeout(0)

    env.process(pem(env))
    env.run()


def test_immediate_interrupt(env, log):
    """Processes are immediately interruptable."""

    async def child(env, log):
        try:
            await env.event()
        except asimpy.Interrupt:
            log.append(env.now)

    async def parent(env, log):
        child_proc = env.process(child(env, log))
        child_proc.interrupt()
        return
        await env.timeout(0)

    env.process(parent(env, log))
    env.run()

    # Confirm that child has been interrupted immediately at timestep 0.
    assert log == [0]


def test_interrupt_event(env):
    """A process should be interruptable while waiting for an Event."""

    async def child(env):
        try:
            await env.event()
        except asimpy.Interrupt:
            assert env.now == 5

    async def parent(env):
        child_proc = env.process(child(env))
        await env.timeout(5)
        child_proc.interrupt()

    env.process(parent(env))
    env.run()


def test_concurrent_behaviour(env):
    async def proc_a(env):
        timeouts = [env.timeout(0) for i in range(2)]
        while timeouts:
            with pytest.raises(asimpy.Interrupt):
                await timeouts.pop(0)

    async def proc_b(_, proc_a):
        for _ in range(2):
            proc_a.interrupt()
        return
        await env.timeout(0)

    proc_a = env.process(proc_a(env))
    env.process(proc_b(env, proc_a))

    env.run()
