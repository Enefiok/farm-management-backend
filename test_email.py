import os
import django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()
from django.conf import settings
from django.core.mail import send_mail

print("PORT:", settings.EMAIL_PORT, "| TLS:", settings.EMAIL_USE_TLS, "| SSL:", settings.EMAIL_USE_SSL)
print("PW last char:", repr(settings.EMAIL_HOST_PASSWORD[-1:] if settings.EMAIL_HOST_PASSWORD else "EMPTY"))

try:
    send_mail("AgroFlow Test", "If you see this, Hostinger SMTP is working perfectly!", settings.DEFAULT_FROM_EMAIL, ["enefiokvictor123@gmail.com"], fail_silently=False)
    print("RESULT: ? SENT OK")
except Exception as e:
    print("RESULT: ?", type(e).__name__, e)
