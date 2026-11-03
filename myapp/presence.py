"""Redis-backed presence, rate limiting and duplicate-send protection for chat.

Presence is crash-safe: every open tab is a member of a sorted set scored by its
last heartbeat. A user is online if any tab checked in within PRESENCE_TTL, so a
tab that dies without saying goodbye simply ages out.

    presence:<uid>            sorted set  {channel name: last heartbeat}
    chat:rate:<uid>:<window>  counter     messages sent in the current window
    chat:sent:<uid>:<client>  string      message id already stored for that client id
"""
import time

import redis
import redis.asyncio as aioredis
from django.conf import settings
from firebase_admin import db

PRESENCE_TTL = 70            # seconds; clients heartbeat every 25 s
RATE_LIMIT = 20              # messages
RATE_WINDOW = 10             # per this many seconds
DEDUPE_TTL = 600             # seconds a client message id is remembered

_async_client = None
_sync_client = None


def _aio():
    global _async_client
    if _async_client is None:
        _async_client = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
    return _async_client


def _sync():
    global _sync_client
    if _sync_client is None:
        _sync_client = redis.from_url(settings.REDIS_URL, decode_responses=True, socket_timeout=2)
    return _sync_client


async def _count_live(r, key, now):
    await r.zremrangebyscore(key, "-inf", now - PRESENCE_TTL)
    return await r.zcard(key)


async def tab_connected(uid, channel_name):
    """Returns True if this tab made the user go from offline to online."""
    r, now, key = _aio(), time.time(), f"presence:{uid}"
    was_live = await _count_live(r, key, now)
    await r.zadd(key, {channel_name: now})
    await r.expire(key, PRESENCE_TTL * 2)
    return was_live == 0


async def heartbeat(uid, channel_name):
    r, key = _aio(), f"presence:{uid}"
    await r.zadd(key, {channel_name: time.time()})
    await r.expire(key, PRESENCE_TTL * 2)


async def tab_disconnected(uid, channel_name):
    """Returns True if this was the user's last open tab."""
    r, key = _aio(), f"presence:{uid}"
    await r.zrem(key, channel_name)
    return await _count_live(r, key, time.time()) == 0


def is_online(uid):
    try:
        r, key = _sync(), f"presence:{uid}"
        return r.zcount(key, time.time() - PRESENCE_TTL, "+inf") > 0
    except redis.RedisError:
        return False


def last_seen(uid):
    return int(db.reference(f"presence/{uid}/last_seen").get() or 0)


def set_last_seen(uid, ms):
    db.reference(f"presence/{uid}").update({"last_seen": ms})


async def allow_message(uid):
    """Fixed-window rate limit: RATE_LIMIT messages per RATE_WINDOW seconds per user."""
    r = _aio()
    key = f"chat:rate:{uid}:{int(time.time() // RATE_WINDOW)}"
    count = await r.incr(key)
    if count == 1:
        await r.expire(key, RATE_WINDOW * 2)
    return count <= RATE_LIMIT


async def claim_client_id(uid, client_id):
    """True the first time a client message id is seen; False for a retry of the same message."""
    if not client_id:
        return True
    return bool(await _aio().set(f"chat:sent:{uid}:{client_id}", "1", nx=True, ex=DEDUPE_TTL))
