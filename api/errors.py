from rest_framework.views import exception_handler
def custom_exception_handler(exc, context):
    response = exception_handler(exc, context)
    if response is not None:
        response.data = {"error":{"code":getattr(exc,"default_code","request_error"),
                                  "message":response.data}}
    return response
