"""
Theses test cases demonstrate the API for shared resources.

"""

# Pytest gets the parameters "env" and "log" from the *conftest.py* file
import pytest

import asimpy
from asimpy.resources.resource import Preempted

#
# Tests for Resource
#


def test_resource(env, log):
    """A *resource* is something with a limited numer of slots that need
    to be requested before and released after the usage (e.g., gas pumps
    at a gas station).

    """

    async def pem(env, name, resource, log):
        req = resource.request()
        await req
        assert resource.count == 1

        await env.timeout(1)
        resource.release(req)

        log.append((name, env.now))

    resource = asimpy.Resource(env, capacity=1)
    assert resource.capacity == 1
    assert resource.count == 0
    env.process(pem(env, 'a', resource, log))
    env.process(pem(env, 'b', resource, log))
    env.run()

    assert log == [('a', 1), ('b', 2)]


def test_resource_capacity(env):
    with pytest.raises(ValueError, match=r'"capacity" must be > 0.'):
        asimpy.Resource(env, 0)


def test_resource_context_manager(env, log):
    """The event that ``Resource.request()`` returns can be used as
    Context Manager."""

    async def pem(env, name, resource, log):
        with resource.request() as request:
            await request
            await env.timeout(1)

        log.append((name, env.now))

    resource = asimpy.Resource(env, capacity=1)
    env.process(pem(env, 'a', resource, log))
    env.process(pem(env, 'b', resource, log))
    env.run()

    assert log == [('a', 1), ('b', 2)]


def test_resource_slots(env, log):
    async def pem(env, name, resource, log):
        with resource.request() as req:
            await req
            log.append((name, env.now))
            await env.timeout(1)

    resource = asimpy.Resource(env, capacity=3)
    for i in range(9):
        env.process(pem(env, str(i), resource, log))
    env.run()

    assert log == [
        ('0', 0),
        ('1', 0),
        ('2', 0),
        ('3', 1),
        ('4', 1),
        ('5', 1),
        ('6', 2),
        ('7', 2),
        ('8', 2),
    ]


def test_resource_continue_after_interrupt(env):
    """A process may be interrupted while waiting for a resource but
    should be able to continue waiting afterwards."""

    async def pem(env, res):
        with res.request() as req:
            await req
            await env.timeout(1)

    async def victim(env, res):
        evt = res.request()
        try:
            await evt
            pytest.fail('Should not have gotten the resource.')
        except asimpy.Interrupt:
            await evt
            res.release(evt)
            assert env.now == 1

    async def interruptor(proc):
        proc.interrupt()
        return 0
        # await

    res = asimpy.Resource(env, 1)
    env.process(pem(env, res))
    proc = env.process(victim(env, res))
    env.process(interruptor(proc))
    env.run()


def test_resource_release_after_interrupt(env):
    """A process needs to release a resource, even if it was interrupted
    and does not continue to wait for it."""

    async def blocker(env, res):
        with res.request() as req:
            await req
            await env.timeout(1)

    async def victim(env, res):
        evt = res.request()
        try:
            await evt
            pytest.fail('Should not have gotten the resource.')
        except asimpy.Interrupt:
            # Don't wait for the resource
            res.release(evt)
            assert env.now == 0

    async def interruptor(proc):
        proc.interrupt()
        return 0
        # await

    res = asimpy.Resource(env, 1)
    env.process(blocker(env, res))
    victim_proc = env.process(victim(env, res))
    env.process(interruptor(victim_proc))
    env.run()


def test_resource_immediate_requests(env):
    """A process must not acquire a resource if it releases it and immediately
    requests it again while there are already other requesting processes."""

    async def child(env, res):
        result = []
        for _ in range(3):
            with res.request() as req:
                await req
                result.append(env.now)
                await env.timeout(1)
        return result

    async def parent(env):
        res = asimpy.Resource(env, 1)
        child_a = env.process(child(env, res))
        child_b = env.process(child(env, res))

        a_acquire_times = await child_a
        b_acquire_times = await child_b

        assert a_acquire_times == [0, 2, 4]
        assert b_acquire_times == [1, 3, 5]

    env.process(parent(env))
    env.run()


def test_resource_cm_exception(env, log):
    """Resource with context manager receives an exception."""

    async def process(env, resource, log, raise_):
        with resource.request() as req:
            await req
            await env.timeout(1)
            log.append(env.now)
            if raise_:
                with pytest.raises(ValueError, match='Foo'):
                    raise ValueError('Foo')

    resource = asimpy.Resource(env, 1)
    env.process(process(env, resource, log, True))
    # The second process is used to check if it was able to access the
    # resource:
    env.process(process(env, resource, log, False))
    env.run()

    assert log == [1, 2]


def test_resource_with_condition(env):
    async def process(env, resource):
        with resource.request() as res_event:
            result = await (res_event | env.timeout(1))
            assert res_event in result

    resource = asimpy.Resource(env, 1)
    env.process(process(env, resource))
    env.run()


def test_resource_with_priority_queue(env):
    async def process(env, delay, resource, priority, res_time):
        await env.timeout(delay)
        req = resource.request(priority=priority)
        await req
        assert env.now == res_time
        await env.timeout(5)
        resource.release(req)

    resource = asimpy.PriorityResource(env, capacity=1)
    env.process(process(env, 0, resource, 2, 0))
    env.process(process(env, 2, resource, 3, 10))
    env.process(process(env, 2, resource, 3, 15))  # Test equal priority
    env.process(process(env, 4, resource, 1, 5))
    env.run()


def test_sorted_queue_maxlen(env):
    """Requests must fail if more than *maxlen* requests happen
    concurrently."""
    resource = asimpy.PriorityResource(env, capacity=1)
    resource.put_queue.maxlen = 1  # pyright: ignore

    async def process(env, resource):
        # The first request immediately triggered and does not enter the queue.
        resource.request(priority=1)
        # The second request is enqueued.
        resource.request(priority=1)
        with pytest.raises(RuntimeError, match='Cannot append event. Queue is full.'):
            # The third request will now fail.
            resource.request(priority=1)
        await env.timeout(0)

    env.process(process(env, resource))
    env.run()


def test_get_users(env):
    async def process(env, resource):
        with resource.request() as req:
            await req
            await env.timeout(1)

    resource = asimpy.Resource(env, 1)
    procs = [env.process(process(env, resource)) for _ in range(3)]
    env.run(until=1)
    assert [evt.proc for evt in resource.users] == procs[0:1]
    assert [evt.proc for evt in resource.queue] == procs[1:]

    env.run(until=2)
    assert [evt.proc for evt in resource.users] == procs[1:2]
    assert [evt.proc for evt in resource.queue] == procs[2:]


#
# Tests for PreemptiveResource
#
def test_preemptive_resource(env):
    """Processes with a higher priority may preempt requests of lower priority
    processes. Note that higher priorities are indicated by a lower number
    value."""

    async def proc_a(_, resource, prio):
        try:
            with resource.request(priority=prio) as req:
                await req
                pytest.fail('Should have received an interrupt/preemption.')
        except asimpy.Interrupt:
            pass

    async def proc_b(_, resource, prio):
        with resource.request(priority=prio) as req:
            await req

    resource = asimpy.PreemptiveResource(env, 1)
    env.process(proc_a(env, resource, 1))
    env.process(proc_b(env, resource, 0))

    env.run()


def test_preemptive_resource_timeout_0(env):
    async def proc_a(env, resource, prio):
        with resource.request(priority=prio) as req:
            try:
                await req
                await env.timeout(1)
                pytest.fail('Should have received an interrupt/preemption.')
            except asimpy.Interrupt:
                pass
        await env.event()

    async def proc_b(_, resource, prio):
        with resource.request(priority=prio) as req:
            await req

    resource = asimpy.PreemptiveResource(env, 1)
    env.process(proc_a(env, resource, 1))
    env.process(proc_b(env, resource, 0))

    env.run()


def test_mixed_preemption(env, log):
    async def p(id, env, res, delay, prio, preempt, log):
        await env.timeout(delay)
        with res.request(priority=prio, preempt=preempt) as req:
            try:
                await req
                await env.timeout(2)
                log.append((env.now, id))
            except asimpy.Interrupt as ir:
                assert ir is not None  # noqa: PT017
                assert isinstance(ir.cause, Preempted)  # noqa: PT017
                log.append((env.now, id, (ir.cause.by, ir.cause.usage_since)))

    res = asimpy.PreemptiveResource(env, 1)
    # p0: First user:
    env.process(p(0, env, res, delay=0, prio=2, preempt=True, log=log))
    # p1: Waits (cannot preempt):
    env.process(p(1, env, res, delay=0, prio=2, preempt=True, log=log))
    # p2: Waits later, but has a higher prio:
    env.process(p(2, env, res, delay=1, prio=1, preempt=False, log=log))
    # p3: Preempt the above proc:
    p3 = env.process(p(3, env, res, delay=3, prio=0, preempt=True, log=log))
    # p4: Wait again:
    env.process(p(4, env, res, delay=4, prio=3, preempt=True, log=log))

    env.run()

    assert log == [
        (2, 0),  # p0 done
        (3, 2, (p3, 2)),  # p2 got it next, but got interrupted by p3
        (5, 3),  # p3 done
        (7, 1),  # p1 done (finally got the resource)
        (9, 4),  # p4 done
    ]


def test_nested_preemption(env, log):
    async def process(id, env, res, delay, prio, preempt, log):
        await env.timeout(delay)
        with res.request(priority=prio, preempt=preempt) as req:
            try:
                await req
                await env.timeout(5)
                log.append((env.now, id))
            except asimpy.Interrupt as ir:
                assert isinstance(ir.cause, Preempted)  # noqa: PT017
                log.append((env.now, id, (ir.cause.by, ir.cause.usage_since)))

    async def process2(id, env, res0, res1, delay, prio, preempt, log):
        await env.timeout(delay)
        with res0.request(priority=prio, preempt=preempt) as req0:
            try:
                await req0
                with res1.request(priority=prio, preempt=preempt) as req1:
                    try:
                        await req1
                        await env.timeout(5)
                        log.append((env.now, id))
                    except asimpy.Interrupt as ir:
                        assert isinstance(ir.cause, Preempted)  # noqa: PT017
                        log.append(
                            (
                                env.now,
                                id,
                                (ir.cause.by, ir.cause.usage_since, ir.cause.resource),
                            )
                        )
            except asimpy.Interrupt as ir:
                assert isinstance(ir.cause, Preempted)  # noqa: PT017
                log.append(
                    (
                        env.now,
                        id,
                        (ir.cause.by, ir.cause.usage_since, ir.cause.resource),
                    )
                )

    res0 = asimpy.PreemptiveResource(env, 1)
    res1 = asimpy.PreemptiveResource(env, 1)

    env.process(process2(0, env, res0, res1, 0, -1, True, log))
    p1 = env.process(process(1, env, res1, 1, -2, True, log))

    env.process(process2(2, env, res0, res1, 20, -1, True, log))
    p3 = env.process(process(3, env, res0, 21, -2, True, log))

    env.process(process2(4, env, res0, res1, 21, -1, True, log))

    env.run()

    assert log == [
        (1, 0, (p1, 0, res1)),
        (6, 1),
        (21, 2, (p3, 20, res0)),
        (26, 3),
        (31, 4),
    ]


#
# Tests for Container
#


def test_container(env, log):
    """A *container* is a resource (of optionally limited capacity) where
    you can put in our take-out a discrete or continuous amount of
    things (e.g., a box of lump sugar or a can of milk).  The *put* and
    *get* operations block if the buffer is to full or to empty. If they
    return, the process knows that the *put* or *get* operation was
    successful.

    """

    async def putter(env, buf, log):
        await env.timeout(1)
        while True:
            await buf.put(2)
            log.append(('p', env.now))
            await env.timeout(1)

    async def getter(env, buf, log):
        await buf.get(1)
        log.append(('g', env.now))

        await env.timeout(1)
        await buf.get(1)
        log.append(('g', env.now))

    buf = asimpy.Container(env, init=0, capacity=2)
    env.process(putter(env, buf, log))
    env.process(getter(env, buf, log))
    env.run(until=5)

    assert log == [('p', 1), ('g', 1), ('g', 2), ('p', 2)]


def test_container_get_queued(env):
    async def proc(env, wait, container, what):
        await env.timeout(wait)
        with getattr(container, what)(1) as req:
            await req

    container = asimpy.Container(env, 1)
    p0 = env.process(proc(env, 0, container, 'get'))
    env.process(proc(env, 1, container, 'put'))
    env.process(proc(env, 1, container, 'put'))
    p3 = env.process(proc(env, 1, container, 'put'))

    env.run(until=1)
    assert [ev.proc for ev in container.put_queue] == []
    assert [ev.proc for ev in container.get_queue] == [p0]

    env.run(until=2)
    assert [ev.proc for ev in container.put_queue] == [p3]
    assert [ev.proc for ev in container.get_queue] == []


def test_initial_container_capacity(env):
    container = asimpy.Container(env)
    assert container.capacity == float('inf')


def test_container_get_put_bounds(env):
    container = asimpy.Container(env)
    with pytest.raises(ValueError, match='amount.*must be > 0'):
        container.get(-13)
    with pytest.raises(ValueError, match='amount.*must be > 0'):
        container.put(-13)


@pytest.mark.parametrize(
    ('error', 'args'),
    [
        (None, [2, 1]),  # normal case
        (None, [1, 1]),  # init == capacity should be valid
        (None, [1, 0]),  # init == 0 should be valid
        (ValueError, [1, 2]),  # init > capacity
        (ValueError, [0]),  # capacity == 0
        (ValueError, [-1]),  # capacity < 0
        (ValueError, [1, -1]),  # init < 0
    ],
)
def test_container_init_capacity(env, error, args):
    args.insert(0, env)
    if error:
        pytest.raises(error, asimpy.Container, *args)
    else:
        asimpy.Container(*args)


#
# Tests fore Store
#


def test_store(env):
    """A store models the production and consumption of concrete python
    objects (in contrast to containers, where you only now if the *put*
    or *get* operations were successful but don't get concrete
    objects).

    """

    async def putter(_, store, item):
        await store.put(item)

    async def getter(_, store, orig_item):
        item = await store.get()
        assert item is orig_item

    store = asimpy.Store(env, capacity=2)
    item = object()

    # NOTE: Does the start order matter? Need to test this.
    env.process(putter(env, store, item))
    env.process(getter(env, store, item))
    env.run()


@pytest.mark.parametrize(
    'store_type',
    [
        asimpy.Store,
        asimpy.FilterStore,
    ],
)
def test_initial_store_capacity(env, store_type):
    store = store_type(env)
    assert store.capacity == float('inf')


def test_store_capacity(env):
    with pytest.raises(ValueError, match='"capacity" must be > 0'):
        asimpy.Store(env, 0)
    with pytest.raises(ValueError, match='"capacity" must be > 0'):
        asimpy.Store(env, -1)

    capacity = 2
    store = asimpy.Store(env, capacity)
    env.process(store.put(i) for i in range(capacity + 1))
    env.run()

    # Ensure store is filled to capacity
    assert len(store.items) == capacity


def test_store_cancel(env):
    store = asimpy.Store(env, capacity=1)

    async def acquire_implicit_cancel():
        with store.get():
            await env.timeout(1)
            # implicit cancel() when exiting with-block

    env.process(acquire_implicit_cancel())
    env.run()


def test_priority_store_item_priority(env):
    pstore = asimpy.PriorityStore(env, 3)
    log = []

    async def getter(wait):
        await env.timeout(wait)
        item = await pstore.get()
        log.append(item)

    # Do not specify priority; the items themselves will be compared to
    # determine priority.
    env.process(pstore.put(s) for s in 'bcadefg')
    env.process(getter(1))
    env.process(getter(2))
    env.process(getter(3))
    env.run()
    assert log == ['a', 'b', 'c']


def test_priority_store_stable_order(env):
    pstore = asimpy.PriorityStore(env, 3)
    log = []

    async def getter(wait):
        await env.timeout(wait)
        _, item = await pstore.get()
        log.append(item)

    items = [object() for _ in range(3)]

    # Unorderable items are inserted with same priority.
    env.process(pstore.put(asimpy.PriorityItem(0, item)) for item in items)
    env.process(getter(1))
    env.process(getter(2))
    env.process(getter(3))
    env.run()

    # Since the priorities were the same for all items, ensure that items are
    # retrieved in insertion order.
    assert log == items


def test_filter_store(env):
    async def pem(env):
        store = asimpy.FilterStore(env, capacity=2)

        get_event = store.get(lambda item: item == 'b')
        await store.put('a')
        assert not get_event.triggered
        await store.put('b')
        assert get_event.triggered

    env.process(pem(env))
    env.run()


def test_filter_store_get_after_mismatch(env):
    """Regression test for issue #49.

    Triggering get-events after a put in FilterStore wrongly breaks after the
    first mismatch.

    """

    async def putter(env, store):
        # The order of putting 'spam' before 'eggs' is important here.
        await store.put('spam')
        await env.timeout(1)
        await store.put('eggs')

    async def getter(store):
        # The order of requesting 'eggs' before 'spam' is important here.
        eggs = store.get(lambda i: i == 'eggs')
        spam = store.get(lambda i: i == 'spam')

        ret = await (spam | eggs)
        assert spam in ret
        assert eggs not in ret
        assert env.now == 0

        await eggs
        assert env.now == 1

    store = asimpy.FilterStore(env, capacity=2)
    env.process(getter(store))
    env.process(putter(env, store))
    env.run()


def test_filter_calls_best_case(env):
    """The filter function is called every item in the store until a match is
    found. In the best case the first item already matches."""
    log = []

    def log_filter(item):
        log.append(f'check {item}')
        return True

    store = asimpy.FilterStore(env)
    store.items = [1, 2, 3]

    async def getter(store):
        log.append(f'get {await store.get(log_filter)}')
        log.append(f'get {await store.get(log_filter)}')
        log.append(f'get {await store.get(log_filter)}')

    env.process(getter(store))
    env.run()

    assert log == ['check 1', 'get 1', 'check 2', 'get 2', 'check 3', 'get 3']


def test_filter_calls_worst_case(env):
    """In the worst case the filter function is being called for items multiple
    times."""

    log = []
    store = asimpy.FilterStore(env)

    async def putter(store):
        for i in range(4):
            log.append(f'put {i}')
            await store.put(i)

    def log_filter(item):
        log.append(f'check {item}')
        return item >= 3

    async def getter(store):
        log.append(f'get {await store.get(log_filter)}')

    env.process(getter(store))
    env.process(putter(store))
    env.run()

    # The filter function is repeatedly called for every item in the store
    # until a match is found.
    # fmt: off
    assert log == [
        'put 0', 'check 0',
        'put 1', 'check 0', 'check 1',
        'put 2', 'check 0', 'check 1', 'check 2',
        'put 3', 'check 0', 'check 1', 'check 2', 'check 3', 'get 3',
    ]
    # fmt: on


def test_immediate_put_request(env):
    """Put requests that can be fulfilled immediately do not enter the put
    queue."""
    resource = asimpy.Resource(env, capacity=1)
    assert len(resource.users) == 0
    assert len(resource.queue) == 0

    # The resource is empty, the first request will succeed immediately without
    # entering the queue.
    request = resource.request()
    assert request.triggered
    assert len(resource.users) == 1
    assert len(resource.queue) == 0

    # A second request will get enqueued however.
    request = resource.request()
    assert not request.triggered
    assert len(resource.users) == 1
    assert len(resource.queue) == 1


def test_immediate_get_request(env):
    """Get requests that can be fulfilled immediately do not enter the get
    queue."""
    container = asimpy.Container(env)
    # Put something in the container, this request is triggered immediately
    # without entering the queue.
    request = container.put(1)
    assert request.triggered
    assert container.level == 1
    assert len(container.put_queue) == 0

    # The first get request will succeed immediately without entering the
    # queue.
    request = container.get(1)
    assert request.triggered
    assert container.level == 0
    assert len(container.get_queue) == 0

    # A second get request will get enqueued.
    request = container.get(1)
    assert not request.triggered
    assert len(container.get_queue) == 1
