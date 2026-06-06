from django.urls import path
from . import views

app_name = 'dashboard'

urlpatterns = [
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('onboarding/', views.onboarding_wizard, name='onboarding'),
    
    path('', views.dashboard_overview, name='overview'),
    path('menu/', views.menu_management, name='menu'),
    
    path('menu/category/add/', views.category_add, name='category_add'),
    path('menu/category/edit/<int:pk>/', views.category_edit, name='category_edit'),
    path('menu/category/delete/<int:pk>/', views.category_delete, name='category_delete'),
    
    path('menu/product/add/', views.product_add, name='product_add'),
    path('menu/product/edit/<int:pk>/', views.product_edit, name='product_edit'),
    path('menu/product/delete/<int:pk>/', views.product_delete, name='product_delete'),
    
    path('settings/', views.business_settings, name='settings'),
    path('settings/upload-sample/', views.upload_sample, name='upload_sample'),
    
    path('orders/', views.order_list, name='orders'),
    path('orders/<int:pk>/', views.order_detail, name='order_detail'),
    path('orders/<int:pk>/update/', views.order_update_status, name='order_update_status'),
    
    # CRM Chat Console
    path('chats/', views.chat_console, name='chat_console'),
    path('chats/<int:session_id>/', views.chat_console, name='chat_console_detail'),
    path('chats/<int:session_id>/messages/', views.get_chat_messages, name='get_chat_messages'),
    path('chats/<int:session_id>/toggle-ai/', views.toggle_chat_ai, name='toggle_chat_ai'),
    path('chats/<int:session_id>/send/', views.send_manual_message, name='send_manual_message'),
]
