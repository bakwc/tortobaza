from django.contrib import admin

from delivery.models import CourierDevice, CourierLocation, DeliveryTask

admin.site.register(DeliveryTask)
admin.site.register(CourierDevice)
admin.site.register(CourierLocation)
