from django.urls import path

from delivery.courier_views import (
    CourierDeviceView,
    CourierLocationsView,
    CourierLoginView,
    CourierResolveYandexAddressView,
    CourierTaskDeliveredView,
    CourierTaskInDeliveryView,
    CourierTaskListView,
    CourierTaskPaymentView,
)
from delivery.views import (
    DeliveryCourierListView,
    DeliveryOrderAssignView,
    DeliveryTaskDetailView,
    DeliveryTaskListView,
)

urlpatterns = [
    path("delivery/courier/login/", CourierLoginView.as_view(), name="delivery-courier-login"),
    path("delivery/courier/device/", CourierDeviceView.as_view(), name="delivery-courier-device"),
    path("delivery/courier/tasks/", CourierTaskListView.as_view(), name="delivery-courier-tasks"),
    path(
        "delivery/courier/tasks/<int:pk>/in_delivery/",
        CourierTaskInDeliveryView.as_view(),
        name="delivery-courier-in-delivery",
    ),
    path(
        "delivery/courier/tasks/<int:pk>/delivered/",
        CourierTaskDeliveredView.as_view(),
        name="delivery-courier-delivered",
    ),
    path(
        "delivery/courier/tasks/<int:pk>/payment/",
        CourierTaskPaymentView.as_view(),
        name="delivery-courier-payment",
    ),
    path(
        "delivery/courier/locations/",
        CourierLocationsView.as_view(),
        name="delivery-courier-locations",
    ),
    path(
        "delivery/courier/resolve-yandex-address/",
        CourierResolveYandexAddressView.as_view(),
        name="delivery-courier-resolve-yandex-address",
    ),
    path("delivery/tasks/", DeliveryTaskListView.as_view(), name="delivery-tasks"),
    path("delivery/tasks/<int:pk>/", DeliveryTaskDetailView.as_view(), name="delivery-task-detail"),
    path(
        "delivery/orders/<int:order_id>/assign/",
        DeliveryOrderAssignView.as_view(),
        name="delivery-order-assign",
    ),
    path("delivery/couriers/", DeliveryCourierListView.as_view(), name="delivery-couriers"),
]
