from rest_framework.views import exception_handler
from rest_framework.exceptions import ValidationError


def custom_exception_handler(exc, context):
    """
    Custom exception handler to match the API Conventions (S1-15).
    Format:
    {
        "error": {
            "code": "validation_error",
            "message": "Please correct the highlighted fields.",
            "fields": { ... }
        }
    }
    """
    response = exception_handler(exc, context)

    if response is not None:
        if isinstance(exc, ValidationError):
            response.data = {
                "error": {
                    "code": "validation_error",
                    "message": "Please correct the highlighted fields.",
                    "fields": response.data
                }
            }
        else:
            data = response.data
            message = data.get('detail', 'An error occurred.') if isinstance(data, dict) else 'An error occurred.'
            response.data = {
                "error": {
                    "code": response.status_code,
                    "message": str(message)
                }
            }

    return response