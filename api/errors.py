from rest_framework.views import exception_handler

def custom_exception_handler(exc, context):
    response = exception_handler(exc, context)
    if response is not None:
        response.data = {"error":{"code":getattr(exc,"default_code","request_error"),"message":response.data}}
    return response

class ErrorFormatMiddleware:
    """Adds a code to hand-written error responses so every error looks the same."""
    CODES = {400:"invalid",401:"not_authenticated",403:"permission_denied",404:"not_found",405:"method_not_allowed",409:"conflict"}
    def __init__(self, get_response): self.get_response = get_response
    def __call__(self, request):
        response = self.get_response(request)
        data = getattr(response,"data",None)
        if response.status_code >= 400 and isinstance(data,dict) and "error" in data and "code" not in data["error"]:
            data["error"] = {"code":self.CODES.get(response.status_code,"error"),**data["error"]}
            response.content = response.rendered_content
        return response
