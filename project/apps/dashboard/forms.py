from django import forms
from apps.tenants.models import Tenant
from apps.catalog.models import Category, Product
from apps.chat.models import ConversationSample

class CategoryForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = ['name', 'is_active', 'sort_order']
        widgets = {
            'name': forms.TextInput(attrs={
                'class': 'form-input', 
                'placeholder': 'Ej: Hamburguesas, Bebidas...'
            }),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-checkbox'}),
            'sort_order': forms.NumberInput(attrs={'class': 'form-input', 'min': 0}),
        }


class ProductForm(forms.ModelForm):
    class Meta:
        model = Product
        fields = ['category', 'name', 'description', 'price', 'photo', 'is_available', 'stock', 'keywords']
        widgets = {
            'category': forms.Select(attrs={'class': 'form-input'}),
            'name': forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Ej: Hamburguesa con queso'}),
            'description': forms.Textarea(attrs={'class': 'form-input', 'rows': 3, 'placeholder': 'Ej: Doble carne, doble queso cheddar...'}),
            'price': forms.NumberInput(attrs={'class': 'form-input', 'step': '0.01', 'min': '0'}),
            'photo': forms.ClearableFileInput(attrs={'class': 'form-file-input'}),
            'is_available': forms.CheckboxInput(attrs={'class': 'form-checkbox'}),
            'stock': forms.NumberInput(attrs={'class': 'form-input', 'min': 0, 'placeholder': 'Dejar vacío para ilimitado'}),
            'keywords': forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Ej: burger, queso, cheddar'}),
        }

    def __init__(self, *args, **kwargs):
        tenant = kwargs.pop('tenant', None)
        super().__init__(*args, **kwargs)
        if tenant:
            self.fields['category'].queryset = Category.objects.for_tenant(tenant)


class TenantSettingsForm(forms.ModelForm):
    bank_cbu = forms.CharField(
        max_length=22, 
        required=False, 
        label="CBU",
        widget=forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'CBU de 22 dígitos'})
    )
    bank_alias = forms.CharField(
        max_length=50, 
        required=False, 
        label="Alias",
        widget=forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Ej: gastro.coca.alias'})
    )
    bank_titular = forms.CharField(
        max_length=100, 
        required=False, 
        label="Titular de la Cuenta",
        widget=forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Ej: Juan Pérez'})
    )

    class Meta:
        model = Tenant
        fields = ['name', 'owner_whatsapp', 'ai_personality_context', 'welcome_message', 'welcome_image']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-input'}),
            'owner_whatsapp': forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Ej: +5491112345678'}),
            'ai_personality_context': forms.Textarea(attrs={
                'class': 'form-input', 
                'rows': 5, 
                'placeholder': 'Ej: Eres un asistente divertido y rápido. Usa emojis de comida, ofrece postres siempre al final, sé muy conciso y amable.'
            }),
            'welcome_message': forms.Textarea(attrs={
                'class': 'form-input',
                'rows': 4,
                'placeholder': 'Ej: ¡Hola! Bienvenidos a nuestro local. Aquí abajo te dejamos nuestro menú fresco del día para que elijas. ¿Qué te gustaría pedir hoy? 🛒🍕'
            }),
            'welcome_image': forms.ClearableFileInput(attrs={
                'class': 'form-file-input'
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk:
            bank_data = self.instance.bank_data or {}
            self.fields['bank_cbu'].initial = bank_data.get('cbu', '')
            self.fields['bank_alias'].initial = bank_data.get('alias', '')
            self.fields['bank_titular'].initial = bank_data.get('titular', '')

    def save(self, commit=True):
        instance = super().save(commit=False)
        instance.bank_data = {
            'cbu': self.cleaned_data.get('bank_cbu', ''),
            'alias': self.cleaned_data.get('bank_alias', ''),
            'titular': self.cleaned_data.get('bank_titular', ''),
        }
        if commit:
            instance.save()
        return instance


class ConversationSampleForm(forms.ModelForm):
    file = forms.FileField(label="Archivo de Conversaciones (TXT o CSV)")
    business_name = forms.CharField(
        max_length=100, 
        required=False, 
        label="Tu Nombre en el Chat",
        help_text="Ej: Rustico Pizzas Pizza. Si lo dejas vacío, el sistema intentará deducirlo.",
        widget=forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Ej: Rustico Pizzas Pizza'})
    )

    class Meta:
        model = ConversationSample
        fields = ['source_format']
        widgets = {
            'source_format': forms.Select(attrs={'class': 'form-input'}),
        }
