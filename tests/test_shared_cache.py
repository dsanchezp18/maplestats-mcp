from __future__ import annotations

import asyncio

import pytest

from maplestats_mcp.shared import cache as cache_module
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.http import recording


async def test_cached_fetch_calls_fetcher_once_on_repeat_calls():
    calls = 0

    async def fetcher():
        nonlocal calls
        calls += 1
        return {"n": calls}

    data1, cached1 = await cached_fetch("shared-cache-test-key", ttl=60, fetcher=fetcher)
    data2, cached2 = await cached_fetch("shared-cache-test-key", ttl=60, fetcher=fetcher)

    assert cached1 is False
    assert cached2 is True
    assert data1 == data2 == {"n": 1}
    assert calls == 1


async def test_cached_fetch_does_not_cache_a_failed_fetch():
    calls = 0

    async def flaky_fetcher():
        nonlocal calls
        calls += 1
        if calls == 1:
            raise ValueError("transient")
        return "ok"

    try:
        await cached_fetch("shared-cache-flaky-key", ttl=60, fetcher=flaky_fetcher)
    except ValueError:
        pass

    data, was_cached = await cached_fetch("shared-cache-flaky-key", ttl=60, fetcher=flaky_fetcher)
    assert data == "ok"
    assert was_cached is False
    assert calls == 2


async def test_cache_bucket_is_bounded_by_max_entries(monkeypatch):
    """Some cache keys (e.g. WDS's getDataFromVectorsAndLatestNPeriods,
    keyed on an arbitrary list of vector ids) encode an effectively
    unbounded combination of caller input rather than a small, reused
    resource id — the per-ttl bucket must cap total entries rather than
    growing forever as new combinations are queried."""
    monkeypatch.setattr(cache_module.config, "get_cache_max_entries", lambda: 3)

    async def fetcher():
        return "value"

    # A ttl unused by any other test/module, so this exercises a fresh bucket.
    unique_ttl = 3600123
    for i in range(10):
        await cached_fetch(f"bounded-test-key-{i}", ttl=unique_ttl, fetcher=fetcher)

    assert len(cache_module._caches[unique_ttl]) <= 3


async def test_byte_total_follows_entry_count_eviction_and_expiry(monkeypatch):
    # The running byte total must follow entries TTLCache drops on its own,
    # or the budget would fill with bytes of entries that are long gone.
    monkeypatch.setattr(cache_module.config, "get_cache_max_entries", lambda: 2)
    ttl = 3600124

    for index in range(5):

        async def fetcher(index=index):
            return "v" * (1000 * (index + 1))

        await cached_fetch(f"sized-key-{index}", ttl=ttl, fetcher=fetcher)

    bucket = cache_module._caches[ttl]
    assert set(bucket.sizes) == {"sized-key-3", "sized-key-4"}
    assert bucket.total_bytes == sum(bucket.sizes.values())
    assert bucket.total_bytes == cache_module.approx_size("v" * 4000) + cache_module.approx_size(
        "v" * 5000
    )

    cache_module.forget("sized-key-3")
    assert bucket.total_bytes == cache_module.approx_size("v" * 5000)

    bucket.expire(bucket.timer() + ttl + 1)
    assert len(bucket) == 0
    assert bucket.sizes == {} and bucket.total_bytes == 0


async def test_concurrent_misses_share_one_fetch():
    calls = 0
    release = asyncio.Event()

    async def slow_fetcher():
        nonlocal calls
        calls += 1
        await release.wait()
        return {"n": calls}

    tasks = [
        asyncio.create_task(cached_fetch("single-flight-key", ttl=60, fetcher=slow_fetcher))
        for _ in range(5)
    ]
    await asyncio.sleep(0)
    release.set()
    results = await asyncio.gather(*tasks)

    assert calls == 1
    assert all(data is results[0][0] for data, _ in results)
    assert not cache_module._inflight


async def test_concurrent_failure_reaches_every_waiter_and_is_not_cached():
    calls = 0
    release = asyncio.Event()

    async def failing_fetcher():
        nonlocal calls
        calls += 1
        await release.wait()
        raise ValueError("upstream down")

    tasks = [
        asyncio.create_task(cached_fetch("single-flight-fail", ttl=60, fetcher=failing_fetcher))
        for _ in range(3)
    ]
    await asyncio.sleep(0)
    release.set()
    results = await asyncio.gather(*tasks, return_exceptions=True)

    assert calls == 1
    assert all(isinstance(r, ValueError) for r in results)
    assert not cache_module._inflight

    async def ok_fetcher():
        return "ok"

    assert await cached_fetch("single-flight-fail", ttl=60, fetcher=ok_fetcher) == ("ok", False)


async def test_cancelled_owner_does_not_strand_waiters():
    started = asyncio.Event()

    async def hanging_fetcher():
        started.set()
        await asyncio.Event().wait()

    owner = asyncio.create_task(
        cached_fetch("single-flight-cancel", ttl=60, fetcher=hanging_fetcher)
    )
    await started.wait()

    async def ok_fetcher():
        return "ok"

    waiter = asyncio.create_task(cached_fetch("single-flight-cancel", ttl=60, fetcher=ok_fetcher))
    await asyncio.sleep(0)
    owner.cancel()
    with pytest.raises(asyncio.CancelledError):
        await owner
    # The waiter retries with its own fetcher rather than inheriting the
    # owner's cancellation.
    assert await waiter == ("ok", False)
    assert not cache_module._inflight


async def test_waiter_cancelled_as_the_owner_is_cancelled_stays_cancelled():
    started = asyncio.Event()
    calls = 0

    async def fetcher():
        nonlocal calls
        calls += 1
        if calls == 1:
            started.set()
            await asyncio.Event().wait()
        return "late"

    owner = asyncio.create_task(cached_fetch("single-flight-both", ttl=60, fetcher=fetcher))
    await started.wait()
    waiter = asyncio.create_task(cached_fetch("single-flight-both", ttl=60, fetcher=fetcher))
    await asyncio.sleep(0)
    # Both cancellations land in one loop turn, owner first, so the waiter finds the
    # shared fetch cancelled too. It must not mistake its own cancellation for it.
    owner.cancel()
    waiter.cancel()
    done, _ = await asyncio.wait({owner, waiter}, timeout=2)
    assert done == {owner, waiter}
    assert owner.cancelled()
    assert waiter.cancelled()
    assert calls == 1
    assert not cache_module._inflight


async def test_recording_reads_through_the_cache():
    calls = 0

    async def fetcher():
        nonlocal calls
        calls += 1
        return calls

    await cached_fetch("single-flight-recording", ttl=60, fetcher=fetcher)
    with recording():
        data, was_cached = await cached_fetch("single-flight-recording", ttl=60, fetcher=fetcher)
    assert (data, was_cached) == (2, False)
    assert calls == 2


# Last good copy: a refresh answered with a bot check serves the previous result.
# Idea from vrraiv/sixfigures PR #105 (keeps the last table on a 403, carried_over).


def _challenge():
    from maplestats_mcp.shared.errors import CloudflareChallenge

    return CloudflareChallenge("www150.statcan.gc.ca is behind a Cloudflare bot challenge")


async def _expired_then(raise_exc):
    async def first():
        return {"rows": [1, 2]}

    await cached_fetch("k", 60, first)
    cache_module._caches.clear()  # the TTL ran out

    async def refresh():
        raise raise_exc

    return refresh


async def test_a_bot_check_on_refresh_serves_the_last_good_copy():
    refresh = await _expired_then(_challenge())
    with cache_module.watching_last_good() as served:
        data, was_cached = await cached_fetch("k", 60, refresh)
    assert data == {"rows": [1, 2]} and was_cached
    assert len(served) == 1
    note = cache_module.last_good_note(served, "en")
    assert "last good copy, fetched" in note and "UTC" in note
    assert "dernière copie valide" in cache_module.last_good_note(served, "fr")


async def test_waiters_on_a_bot_checked_refresh_get_the_last_good_caveat_too():
    async def first():
        return {"rows": [1, 2]}

    await cached_fetch("k-shared", 60, first)
    cache_module._caches.clear()  # the TTL ran out
    release = asyncio.Event()
    calls = 0

    async def refresh():
        nonlocal calls
        calls += 1
        await release.wait()
        raise _challenge()

    async def one_call():
        # Each concurrent tool call watches its own list, as the middleware does.
        with cache_module.watching_last_good() as served:
            data, was_cached = await cached_fetch("k-shared", 60, refresh)
        return data, was_cached, served

    tasks = [asyncio.create_task(one_call()) for _ in range(3)]
    await asyncio.sleep(0)
    release.set()
    results = await asyncio.gather(*tasks)
    assert calls == 1
    for data, was_cached, served in results:
        # The owner and every waiter: a stale copy, labelled as one.
        assert data == {"rows": [1, 2]} and was_cached
        assert len(served) == 1
    assert not cache_module._inflight


async def test_without_a_last_good_copy_the_bot_check_is_raised():
    from maplestats_mcp.shared.errors import CloudflareChallenge

    async def refresh():
        raise _challenge()

    with pytest.raises(CloudflareChallenge):
        await cached_fetch("never-fetched", 60, refresh)


async def test_other_failures_never_serve_the_last_good_copy():
    refresh = await _expired_then(RuntimeError("timeout"))
    with pytest.raises(RuntimeError):
        await cached_fetch("k", 60, refresh)


async def test_the_last_good_store_keeps_to_its_budget(monkeypatch):
    monkeypatch.setenv("MAPLE_LAST_GOOD_MB", "0.001")  # about 1 KB

    async def big():
        return "x" * 5000

    await cached_fetch("big", 60, big)
    assert "big" not in {key for _, key in cache_module._last_good}
    monkeypatch.setenv("MAPLE_LAST_GOOD_MB", "0")

    async def small():
        return "x"

    await cached_fetch("small", 60, small)
    assert not cache_module._last_good


async def test_forget_drops_the_last_good_copy_too():
    from maplestats_mcp.shared.errors import CloudflareChallenge

    refresh = await _expired_then(_challenge())
    cache_module.forget("k")
    assert cache_module._last_good_bytes == 0
    with pytest.raises(CloudflareChallenge):
        await cached_fetch("k", 60, refresh)


async def test_a_result_built_from_a_last_good_copy_is_not_stored_as_fresh():
    refresh = await _expired_then(_challenge())

    async def outer():
        data, _ = await cached_fetch("k", 60, refresh)
        return len(data["rows"])

    async def unrelated():
        return "fresh"

    for _ in range(2):  # the second call used to be a plain hit, with no caveat
        with cache_module.watching_last_good() as served:
            data, was_cached = await cached_fetch("outer", 3600, outer)
            await cached_fetch("unrelated", 3600, unrelated)
        assert (data, was_cached) == (2, True)
        assert len(served) == 1
    # Another fetch of the same call, not built from the stale copy, is stored.
    assert "unrelated" in cache_module._caches[3600]


async def test_concurrent_callers_get_a_shared_failure_in_their_own_language():
    from maplestats_mcp.shared import i18n
    from maplestats_mcp.shared.errors import NotFound
    from maplestats_mcp.shared.fr_typography import call_error

    async def fails():
        await asyncio.sleep(0)
        raise call_error(NotFound, "no such table", "tableau introuvable")

    async def fetched():
        return 1

    async def one_call(lang: str) -> str:
        i18n.set_call_lang(lang)
        with pytest.raises(NotFound) as caught:
            await cached_fetch("missing", 60, fails)
        return str(caught.value)

    # gather runs each call in its own task, so set_call_lang stays inside it.
    french, english = await asyncio.gather(one_call("fr"), one_call("en"))
    assert "tableau introuvable" in french
    assert "no such table" in english
    # The stored result is still shared by both languages.
    await cached_fetch("found", 60, fetched)
    token = i18n.set_call_lang("fr")
    try:
        assert await cached_fetch("found", 60, fetched) == (1, True)
    finally:
        i18n.reset_call_lang(token)
