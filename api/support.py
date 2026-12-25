"""Support agent: fixed tools read the database; answers are built only from their output."""
from .services import tracking_info

def get_order(order):
    info = tracking_info(order)
    return {"status":order.status,"total":str(order.total),"paid":order.payment_succeeded,
            "rider_assigned":bool(order.assigned_rider_id),**info}

def classify_delay(order):
    if order.status == "CANCELLED": return "CANCELLED","The order was cancelled."
    if order.status == "DELIVERED": return "NONE","The order has been delivered."
    if order.status == "PLACED":
        if not order.payment_succeeded: return "PAYMENT_PENDING","Payment has not been confirmed yet."
        return "RESTAURANT_NOT_ACCEPTED","The restaurant has not accepted the order yet."
    if order.status == "ACCEPTED": return "KITCHEN_PREPARING","The restaurant is still preparing the food."
    if order.status == "READY":
        if order.assigned_rider_id: return "AWAITING_PICKUP","A rider is assigned but has not picked up the order yet."
        if order.offers.filter(status="PENDING").exists(): return "AWAITING_RIDER_ACCEPT","Waiting for a rider to accept."
        return "NO_RIDER_AVAILABLE","No rider has been assigned yet."
    if tracking_info(order)["rider_location"] is None: return "RIDER_OFFLINE","The rider's location is not updating."
    return "IN_TRANSIT","The rider is on the way."

def answer(order, question):
    facts = get_order(order)
    tools = ["get_order"]
    text = f"Your order status is {facts['status']}."
    if any(w in question for w in ("late","delay","why","long")):
        code, reason = classify_delay(order)
        tools.append("classify_delay"); facts["delay_reason"] = code
        text += " " + reason
    if facts["eta_minutes"]: text += f" Estimated arrival in about {facts['eta_minutes']} minutes."
    return {"answer":text,"tools_called":tools,"facts":facts}
