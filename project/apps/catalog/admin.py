from django.contrib import admin
from .models import Category, Product

@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'tenant', 'is_active', 'sort_order')
    list_filter = ('tenant', 'is_active')
    search_fields = ('name', 'tenant__name')
    ordering = ('tenant', 'sort_order', 'name')

@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ('name', 'tenant', 'category', 'price', 'is_available', 'stock')
    list_filter = ('tenant', 'category', 'is_available')
    search_fields = ('name', 'description', 'tenant__name', 'keywords')
    ordering = ('tenant', 'name')
