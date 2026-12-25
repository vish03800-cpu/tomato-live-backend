"""Order events. Redis Pub/Sub when REDIS_URL is set (works across processes), else in memory."""
import json, queue, threading
from django.conf import settings
from django.db import transaction

_subscribers = {}
_lock = threading.Lock()

def _redis():
    import redis
    return redis.Redis.from_url(settings.EVENTS_REDIS_URL)

def publish(order_id, payload):
    transaction.on_commit(lambda: _send(str(order_id), payload))

def _send(order_id, payload):
    if settings.EVENTS_REDIS_URL:
        _redis().publish("order:"+order_id, json.dumps(payload))
        return
    with _lock:
        queues = list(_subscribers.get(order_id, []))
    for q in queues:
        try: q.put_nowait(payload)
        except queue.Full: pass

class Subscription:
    def __init__(self, order_id):
        self.order_id = str(order_id)
        if settings.EVENTS_REDIS_URL:
            self.pubsub = _redis().pubsub(ignore_subscribe_messages=True)
            self.pubsub.subscribe("order:"+self.order_id)
        else:
            self.pubsub = None
            self.queue = queue.Queue(maxsize=50)
            with _lock: _subscribers.setdefault(self.order_id, []).append(self.queue)

    def get(self, timeout):
        """Next event, or None if nothing arrived in time."""
        if self.pubsub:
            message = self.pubsub.get_message(timeout=timeout)
            return json.loads(message["data"]) if message else None
        try: return self.queue.get(timeout=timeout)
        except queue.Empty: return None

    def close(self):
        if self.pubsub:
            self.pubsub.close()
            return
        with _lock:
            if self.queue in _subscribers.get(self.order_id, []):
                _subscribers[self.order_id].remove(self.queue)
