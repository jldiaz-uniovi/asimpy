"""
Tests for the utility functions from :mod:`asimpy.util`.

"""

import pytest

from asimpy import Interrupt
from asimpy.events import ConditionValue
from asimpy.util import start_delayed, subscribe_at


def test_start_delayed(env):
    async def pem(env):
        assert env.now == 5
        await env.timeout(1)

    start_delayed(env, pem(env), delay=5)
    env.run()


def test_start_delayed_error(env):
    """Check if delayed() raises an error if you pass a negative dt."""

    async def pem(env):
        await env.timeout(1)

    with pytest.raises(ValueError, match='delay.*must be > 0'):
        start_delayed(env, pem(env), delay=-1)


def test_subscribe(env):
    """Check async. interrupt if a process terminates."""

    async def child(env):
        await env.timeout(3)
        return 'ohai'

    async def parent(env):
        child_proc = env.process(child(env))
        subscribe_at(child_proc)

        try:
            await env.event()
        except Interrupt as interrupt:
            assert interrupt.cause is not None  # noqa: PT017
            assert interrupt.cause[0] is child_proc  # noqa: PT017
            assert interrupt.cause[1] == 'ohai'  # noqa: PT017
            assert env.now == 3

    env.process(parent(env))
    env.run()


def test_subscribe_terminated_proc(env):
    """subscribe() proc should send a signal immediately if
    "other" has already terminated.

    """

    async def child(env):
        await env.timeout(1)

    async def parent(env):
        child_proc = env.process(child(env))
        await env.timeout(2)
        pytest.raises(RuntimeError, subscribe_at, child_proc)

    env.process(parent(env))
    env.run()


def test_subscribe_with_join(env):
    """Test that subscribe() works if a process waits for another one."""

    async def child(env, i):
        await env.timeout(i)

    async def parent(env):
        child_proc1 = env.process(child(env, 1))
        child_proc2 = env.process(child(env, 2))
        try:
            subscribe_at(child_proc1)
            await child_proc2
        except Interrupt as interrupt:
            assert env.now == 1
            assert interrupt.cause is not None  # noqa: PT017
            assert interrupt.cause[0] is child_proc1  # noqa: PT017
            assert child_proc2.is_alive

    env.process(parent(env))
    env.run()


def test_subscribe_at_timeout(env):
    """You should be able to subscribe at arbitrary events."""

    async def pem(env):
        to = env.timeout(2)
        subscribe_at(to)
        try:
            await env.timeout(10)
        except Interrupt as interrupt:
            assert interrupt.cause == (to, None)  # noqa: PT017
            assert env.now == 2

    env.process(pem(env))
    env.run()


def test_subscribe_at_timeout_with_value(env):
    """An event's value should be accessible via the interrupt cause."""

    async def pem(env):
        val = 'ohai'
        to = env.timeout(2, value=val)
        subscribe_at(to)
        try:
            await env.timeout(10)
        except Interrupt as interrupt:
            assert interrupt.cause == (to, val)  # noqa: PT017
            assert env.now == 2

    env.process(pem(env))
    env.run()


def test_all_of(env):
    """Wait for all events to be triggered."""

    async def parent(env):
        # Start 10 events.
        events = [env.timeout(i, value=i) for i in range(10)]
        results = await env.all_of(events)

        assert results == {events[i]: i for i in range(10)}
        assert env.now == 9

    env.process(parent(env))
    env.run()


def test_all_of_generator(env):
    """Conditions also work with generators."""

    async def parent(env):
        # Start 10 events.
        events = (env.timeout(i, value=i) for i in range(10))
        results = await env.all_of(events)

        assert list(results.values()) == list(range(10))
        assert env.now == 9

    env.process(parent(env))
    env.run()


def test_wait_for_all_with_errors(env):
    """On default AllOf should fail immediately if one of its events
    fails."""

    async def child_with_error(env, value):
        await env.timeout(value)
        raise RuntimeError('crashing')

    async def parent(env):
        events = [
            env.timeout(1, value=1),
            env.process(child_with_error(env, 2)),
            env.timeout(3, value=3),
        ]

        condition = env.all_of(events)
        with pytest.raises(RuntimeError, match='crashing'):
            await condition

        # Although the condition has failed, interim values are available.
        assert condition._events[0].value == 1
        assert condition._events[1].value.args[0] == 'crashing'
        # The last child has not terminated yet.
        assert not events[2].processed

    env.process(parent(env))
    env.run()


def test_all_of_chaining(env):
    """If a wait_for_all condition A is chained to a wait_for_all condition B,
    B will be merged into A."""

    async def parent(env):
        condition_a = env.all_of([env.timeout(i, value=i) for i in range(2)])
        condition_b = env.all_of([env.timeout(i, value=i) for i in range(2)])

        condition_a &= condition_b

        results = await condition_a
        assert list(results.values()) == [0, 1, 0, 1]

    env.process(parent(env))
    env.run()


def test_all_of_chaining_intermediate_results(env):
    """If a wait_for_all condition A with intermediate results is merged into
    another wait_for_all condition B, the results are copied into condition
    A."""

    async def parent(env):
        condition_a = env.all_of([env.timeout(i, value=i) for i in range(2)])
        condition_b = env.all_of([env.timeout(i, value=i) for i in range(2)])

        await env.timeout(0)

        condition = condition_a & condition_b
        result = ConditionValue()
        condition._populate_value(result)
        assert list(result.values()) == [0, 0]

        results = await condition
        assert list(results.values()) == [0, 1, 0, 1]

    env.process(parent(env))
    env.run()


def test_all_of_with_triggered_events(env):
    """Processed events can be added to a condition. Confirm this with
    all_of."""

    async def parent(env):
        events = [env.timeout(0, value='spam'), env.timeout(1, value='eggs')]
        await env.timeout(2)

        values = list((await env.all_of(events)).values())
        assert values == ['spam', 'eggs']

    env.process(parent(env))
    env.run()


def test_any_of(env):
    """Wait for any event to be triggered."""

    async def parent(env):
        # Start 10 events.
        events = [env.timeout(i, value=i) for i in range(10)]
        results = await env.any_of(events)

        assert results == {events[0]: 0}
        assert env.now == 0

    env.process(parent(env))
    env.run()


def test_any_of_with_errors(env):
    """On default any_of should fail if the event has failed too."""

    async def child_with_error(env, value):
        await env.timeout(value)
        raise RuntimeError('crashing')

    async def parent(env):
        events = [env.process(child_with_error(env, 1)), env.timeout(2, value=2)]
        condition = env.any_of(events)
        with pytest.raises(RuntimeError, match='crashing'):
            await condition

        assert condition._events[0].value.args[0] == 'crashing'
        # The last event has not terminated yet.
        assert not events[1].processed

    env.process(parent(env))
    env.run()


def test_any_of_chaining(env):
    """If a any_of condition A is chained to a any_of condition B,
    B will be merged into A."""

    async def parent(env):
        condition_a = env.any_of([env.timeout(2, value='a')])
        condition_b = env.any_of([env.timeout(1, value='b')])

        condition_a |= condition_b

        results = await condition_a
        assert list(results.values()) == ['b']

    env.process(parent(env))
    env.run()


def test_any_of_with_triggered_events(env):
    """Processed events can be added to a condition. Confirm this with
    all_of."""

    async def parent(env):
        events = [env.timeout(0, value='spam'), env.timeout(1, value='eggs')]
        await env.timeout(2)

        values = list((await env.any_of(events)).values())
        assert values == ['spam', 'eggs']

    env.process(parent(env))
    env.run()


def test_empty_any_of(env):
    """AnyOf will trigger immediately if there are no events."""

    async def parent(env):
        results = await env.any_of([])
        assert results == {}

    env.process(parent(env))
    env.run()


def test_empty_all_of(env):
    """AllOf will trigger immediately if there are no events."""

    async def parent(env):
        results = await env.all_of([])
        assert results == {}

    env.process(parent(env))
    env.run()


def test_all_of_expansion(env):
    """The result of AllOf is an OrderedDict, which allows to expand its values
    directly into variables."""

    async def p(env):
        timeouts = [env.timeout(d, d) for d in [3, 2, 1]]
        a, b, c = (await env.all_of(timeouts)).values()
        assert a == 3
        assert b == 2
        assert c == 1

    env.process(p(env))
    env.run()
