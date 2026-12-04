from django.contrib import admin
from django.db import models
from . import models as app_models

# This loop finds every model in the app and registers it automatically
for name in dir(app_models):
    obj = getattr(app_models, name)
    if isinstance(obj, type) and issubclass(obj, models.Model) and obj is not models.Model:
        try:
            admin.site.register(obj)
        except admin.sites.AlreadyRegistered:
            pass