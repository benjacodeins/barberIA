from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import Tenant, User

@admin.register(Tenant)
class TenantAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'whatsapp_phone_number_id', 'is_active', 'created_at')
    search_fields = ('name', 'slug', 'whatsapp_phone_number_id')
    prepopulated_fields = {'slug': ('name',)}

@admin.register(User)
class CustomUserAdmin(UserAdmin):
    list_display = ('username', 'email', 'tenant', 'is_staff', 'is_superuser')
    search_fields = ('username', 'email', 'tenant__name')
    list_filter = ('tenant', 'is_staff', 'is_superuser', 'is_active')
    
 
    fieldsets = UserAdmin.fieldsets + (
        ('Información de Negocio', {'fields': ('tenant',)}),
    )
    
