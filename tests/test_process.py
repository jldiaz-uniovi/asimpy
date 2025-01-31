"""
Tests for the ``asimpy.events.Process``.

"""

# Pytest gets the parameters "env" and "log" from the *conftest.py* file
import pytest

from asimpy import Interrupt


def test_start_non_process(env):
    """Check that you cannot start a normal function."""

    def foo():
        pass

    with pytest.raises(ValueError, match='is not a coroutine'):
        env.process(foo)


def test_get_state(env):
    """A process is alive until it's generator has not terminated."""

    async def pem_a(env):
        await env.timeout(3)

    async def pem_b(env, pem_a):
        await env.timeout(1)
        assert pem_a.is_alive

        await env.timeout(3)
        assert not pem_a.is_alive

    proc_a = env.process(pem_a(env))
    env.process(pem_b(env, proc_a))
    env.run()


def test_target(env):
    async def pem(env, event):
        await event

    event = env.timeout(5)
    proc = env.process(pem(env, event))

    # Wait until "proc" is initialized and awaited the event
    while env.peek() < 5:
        env.step()
    assert proc.target is event
    proc.interrupt()


def test_wait_for_proc(env):
    """A process can wait until another process finishes."""

    async def finisher(env):
        await env.timeout(5)

    async def waiter(env, finisher):
        proc = env.process(finisher(env))
        await proc  # Waits until "proc" finishes

        assert env.now == 5

    env.process(waiter(env, finisher))
    env.run()


def test_return_value(env):
    """Processes can set a return value."""

    async def child(env):
        await env.timeout(1)
        return env.now

    async def parent(env):
        result1 = await env.process(child(env))
        result2 = await env.process(child(env))

        assert [result1, result2] == [1, 2]

    env.process(parent(env))
    env.run()


def test_child_exception(env):
    """A child catches an exception and sends it to its parent."""

    async def child(env):
        await env.timeout(1)
        return RuntimeError('Onoes!')

    async def parent(env):
        result = await env.process(child(env))
        assert isinstance(result, Exception)

    env.process(parent(env))
    env.run()


def test_interrupted_join(env):
    """Interrupts remove a process from the callbacks of its target."""

    async def interruptor(env, process):
        await env.timeout(1)
        process.interrupt()

    async def child(env):
        await env.timeout(2)

    async def parent(env):
        child_proc = env.process(child(env))
        try:
            await child_proc
            pytest.fail('Did not receive an interrupt.')
        except Interrupt:
            assert env.now == 1
            assert child_proc.is_alive

            # We should not get resumed when child terminates.
            await env.timeout(5)
            assert env.now == 6

    parent_proc = env.process(parent(env))
    env.process(interruptor(env, parent_proc))
    env.run()


def test_interrupted_join_and_rejoin(env):
    """Tests that interrupts are raised while the victim is waiting for
    another process. The victim tries to join again.

    """

    async def interruptor(env, process):
        await env.timeout(1)
        process.interrupt()

    async def child(env):
        await env.timeout(2)

    async def parent(env):
        child_proc = env.process(child(env))
        try:
            await child_proc
            pytest.fail('Did not receive an interrupt.')
        except Interrupt:
            assert env.now == 1
            assert child_proc.is_alive

            await child_proc
            assert env.now == 2

    parent_proc = env.process(parent(env))
    env.process(interruptor(env, parent_proc))
    env.run()


def test_error_and_interrupted_join(env):
    async def child_a(env, process):
        process.interrupt()
        return
        # await  # Dummy await

    async def child_b(env):
        raise AttributeError('spam')
        # await  # Dummy await

    async def parent(env):
        env.process(child_a(env, env.active_process))
        b = env.process(child_b(env))

        try:
            await b
        # This interrupt unregisters me from b so I won't receive its
        # AttributeError
        except Interrupt:
            pass

        await env.timeout(0)

    env.process(parent(env))
    pytest.raises(AttributeError, env.run)
