import os
import warnings
from pathlib import Path
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent.parent

load_dotenv(BASE_DIR / '.env')


def _extra(name):
    """Optional comma-separated additions from the environment."""
    return [v.strip() for v in os.environ.get(name, '').split(',') if v.strip()]


DEBUG = os.environ.get('DEBUG', 'False') == 'True'

# SECRET_KEY: behaviour is unchanged locally. It is only enforced when the
# environment says it is production (DJANGO_SETTINGS_ENV=production or prod).
_INSECURE_KEYS = {'', 'unsafe-default-key', 'changeme'}
_IS_PRODUCTION = os.environ.get('DJANGO_SETTINGS_ENV', '').strip().lower() in ('production', 'prod')

SECRET_KEY = os.environ.get('SECRET_KEY', '').strip()
_weak_key = SECRET_KEY in _INSECURE_KEYS or len(SECRET_KEY) < 32

if _weak_key and _IS_PRODUCTION:
    raise ImproperlyConfigured(
        "Production requires a real SECRET_KEY (32+ characters, not a placeholder)."
    )
if not SECRET_KEY:
    SECRET_KEY = 'unsafe-default-key'   # local fallback so the existing setup keeps working
if _weak_key:
    warnings.warn("SECRET_KEY is missing, short or a placeholder. Fine locally, never in production.")

# Defaults are your current values. EXTRA_ALLOWED_HOSTS adds to them
# without replacing anything.
ALLOWED_HOSTS = ['localhost', '127.0.0.1', '192.168.5.5', '0.0.0.0'] + _extra('EXTRA_ALLOWED_HOSTS')

# One list feeds both CORS and CSRF so the two can no longer drift apart.
FRONTEND_ORIGINS = [
    "http://127.0.0.1:5500",
    "http://localhost:5500",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://192.168.5.4:3000",
    "http://192.168.5.8:5173",
] + _extra('EXTRA_FRONTEND_ORIGINS')

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',

    # Third-party
    'rest_framework',
    'corsheaders',
    'drf_spectacular',

    # Local apps - Phase 1
    'core',
    'apps.users',
    'apps.accounts',
    'apps.farms',
    'apps.catalog',
    'apps.transactions',
    'apps.operations',
    'apps.audit',
    'apps.reports',
    'apps.notifications',
    'apps.forecasts',

    # Local apps - Phase 2
    'apps.suppliers',
    'apps.marketplace',
    'apps.group_orders',
    'apps.banking',
    'apps.reconciliation',
    'apps.credit',
    'apps.ai_adviser',
]

MIDDLEWARE = [
    'corsheaders.middleware.CorsMiddleware',  # Keep first: must run before anything that can return a response
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

ROOT_URLCONF = 'config.urls'
WSGI_APPLICATION = 'config.wsgi.application'

# CORS and CSRF now use the same origin list (credentials = session cookies)
CORS_ALLOWED_ORIGINS = list(FRONTEND_ORIGINS)
CORS_ALLOW_CREDENTIALS = True
CSRF_TRUSTED_ORIGINS = list(FRONTEND_ORIGINS)

CSRF_COOKIE_HTTPONLY = False   # JS must be able to read csrftoken

REST_FRAMEWORK = {
    'DEFAULT_SCHEMA_CLASS': 'drf_spectacular.openapi.AutoSchema',
    'DEFAULT_RENDERER_CLASSES': (
        'rest_framework.renderers.JSONRenderer',
    ),
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'rest_framework.authentication.SessionAuthentication',
    ),
    'EXCEPTION_HANDLER': 'core.exceptions.custom_exception_handler',
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 20,
    'DEFAULT_FILTER_BACKENDS': (
        'rest_framework.filters.OrderingFilter',
    ),
    'DEFAULT_THROTTLE_RATES': {
        'auth': os.environ.get('AUTH_THROTTLE_RATE', '10/min'),
    },
}

SPECTACULAR_SETTINGS = {
    'TITLE': 'Farm Management Platform API',
    'DESCRIPTION': 'Initial focus: Layer poultry and egg production',
    'VERSION': '2.0.0',
}

LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Africa/Lagos'
USE_I18N = True
USE_TZ = True

STATIC_URL = 'static/'
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# CRITICAL: Custom User Model (Must be set before first migration)
AUTH_USER_MODEL = 'users.User'


# =========================================================================
# EMAIL CONFIGURATION (Hostinger SMTP)
# Values are pulled from .env to keep sensitive data secure.
# =========================================================================
EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
EMAIL_HOST = os.environ.get('EMAIL_HOST', 'smtp.hostinger.com')
EMAIL_PORT = int(os.environ.get('EMAIL_PORT', 465))
EMAIL_USE_TLS = os.environ.get('EMAIL_USE_TLS', 'False') == 'True'
EMAIL_USE_SSL = os.environ.get('EMAIL_USE_SSL', 'True') == 'True'
EMAIL_HOST_USER = os.environ.get('EMAIL_HOST_USER', 'agroflow@pihubng.com')
EMAIL_HOST_PASSWORD = os.environ.get('EMAIL_HOST_PASSWORD', '')
DEFAULT_FROM_EMAIL = os.environ.get('DEFAULT_FROM_EMAIL', 'agroflow@pihubng.com')

# The base URL of your frontend (used for generating invite links)
FRONTEND_BASE_URL = os.environ.get('FRONTEND_BASE_URL', 'http://127.0.0.1:5500')


# =========================================================================
# PHASE 2: EXTERNAL PROVIDER KEYS
# All sensitive keys are loaded from .env. Leave blank if provider not ready.
# =========================================================================

# Open Banking Provider (e.g., Okra, Mono, Stitch)
OPEN_BANKING_PROVIDER = os.environ.get('OPEN_BANKING_PROVIDER', '')  # 'okra', 'mono', 'stitch'
OPEN_BANKING_API_KEY = os.environ.get('OPEN_BANKING_API_KEY', '')
OPEN_BANKING_SECRET_KEY = os.environ.get('OPEN_BANKING_SECRET_KEY', '')
OPEN_BANKING_WEBHOOK_SECRET = os.environ.get('OPEN_BANKING_WEBHOOK_SECRET', '')
OPEN_BANKING_ENVIRONMENT = os.environ.get('OPEN_BANKING_ENVIRONMENT', 'sandbox')  # 'sandbox' or 'production'

# AI Provider (OpenAI, Anthropic, etc.)
AI_PROVIDER = os.environ.get('AI_PROVIDER', 'openai')  # 'openai', 'anthropic'
AI_API_KEY = os.environ.get('AI_API_KEY', '')
AI_MODEL = os.environ.get('AI_MODEL', 'gpt-4o-mini')
AI_MAX_TOKENS = int(os.environ.get('AI_MAX_TOKENS', '1024'))
AI_BUDGET_MONTHLY = float(os.environ.get('AI_BUDGET_MONTHLY', '50.00'))  # USD

# Payment Gateway (Paystack, Flutterwave, etc.)
PAYMENT_PROVIDER = os.environ.get('PAYMENT_PROVIDER', '')  # 'paystack', 'flutterwave'
PAYMENT_SECRET_KEY = os.environ.get('PAYMENT_SECRET_KEY', '')
PAYMENT_PUBLIC_KEY = os.environ.get('PAYMENT_PUBLIC_KEY', '')
PAYMENT_WEBHOOK_SECRET = os.environ.get('PAYMENT_WEBHOOK_SECRET', '')

# Credit Scoring (Internal or External)
CREDIT_SCORING_ENABLED = os.environ.get('CREDIT_SCORING_ENABLED', 'False') == 'True'
CREDIT_SCORE_METHOD = os.environ.get('CREDIT_SCORE_METHOD', 'internal')  # 'internal' or 'external'