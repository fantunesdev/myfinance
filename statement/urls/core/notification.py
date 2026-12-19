from django.contrib.auth.decorators import user_passes_test
from django.urls import path

from statement.views.core.notification import NotificationView

notification_view = NotificationView()

# Decorator que verifica se o usuário é staff.
staff_required = user_passes_test(lambda u: u.is_staff)

urlpatterns = [
    path('', notification_view.get_all, name='get_all_notification'),
    path('<int:id>/marcar-lida/', notification_view.mark_read, name='mark_notification_read'),
    path('cadastrar/', staff_required(notification_view.create), name='create_notification'),
    path('detalhe/<int:id>/', notification_view.detail, name='detail_notification'),
    path('editar/<int:id>/', staff_required(notification_view.update), name='update_notification'),
    path('remover/<int:id>/', staff_required(notification_view.delete), name='delete_notification'),
]
