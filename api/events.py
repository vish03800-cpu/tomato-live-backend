import queue, threading
_subscribers = {}
_lock = threading.Lock()
def publish(order_id, payload):
    with _lock:
        queues = list(_subscribers.get(str(order_id), []))
    for q in queues:
        try: q.put_nowait(payload)
        except queue.Full: pass
def subscribe(order_id):
    q=queue.Queue(maxsize=50)
    with _lock: _subscribers.setdefault(str(order_id), []).append(q)
    return q
def unsubscribe(order_id, q):
    with _lock:
        if str(order_id) in _subscribers and q in _subscribers[str(order_id)]:
            _subscribers[str(order_id)].remove(q)
