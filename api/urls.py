from django.urls import path

from . import views

app_name = "api"

urlpatterns = [
    path("auth/login/", views.LoginView.as_view(), name="login"),
    path("auth/signup/", views.SignupView.as_view(), name="signup"),
    path("auth/logout/", views.LogoutView.as_view(), name="logout"),
    path("me/", views.MeView.as_view(), name="me"),
    path("overview/", views.OverviewView.as_view(), name="overview"),
    path("sales/", views.SalesView.as_view(), name="sales"),
    path("live/", views.LiveView.as_view(), name="live"),
    path("routers/", views.RoutersView.as_view(), name="routers"),
    path("routers/<int:pk>/", views.RouterDetailView.as_view(), name="router_detail"),
    path("routers/<int:pk>/action/", views.RouterActionView.as_view(), name="router_action"),
    path("packages/", views.PackagesView.as_view(), name="packages"),
    path("packages/<int:pk>/", views.PackageDetailView.as_view(), name="package_detail"),
    path("vouchers/", views.VouchersView.as_view(), name="vouchers"),
    path("vouchers/<str:batch>/pdf/", views.VoucherPdfView.as_view(), name="voucher_pdf"),
    path("wallet/", views.WalletView.as_view(), name="wallet"),
    path("wallet/withdraw/", views.WithdrawView.as_view(), name="withdraw"),
    path("devices/", views.DeviceView.as_view(), name="devices"),
    path("app/version/", views.AppVersionView.as_view(), name="app_version"),
    path("app/announce/", views.AppAnnounceView.as_view(), name="app_announce"),
]
