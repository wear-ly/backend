from rest_framework.routers import DefaultRouter

from .views import CheckoutSessionViewSet, OrderViewSet

router = DefaultRouter()
router.register(
    "checkout-sessions",
    CheckoutSessionViewSet,
    basename="checkout-sessions",
)
router.register("", OrderViewSet, basename="orders")

urlpatterns = router.urls
