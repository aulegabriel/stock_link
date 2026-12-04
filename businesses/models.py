from django.db import models
from django.urls import reverse
from django.utils.text import slugify

from .utils import whatsapp_link


class Business(models.Model):
    """BUSINESS PROFILE entity: an SME or service provider using the system."""

    class BusinessType(models.TextChoices):
        PRODUCTS = "products", "Sells products"
        SERVICES = "services", "Provides services"
        BOTH = "both", "Products and services"

    class Category(models.TextChoices):
        RETAIL = "retail", "Retail / provisions"
        WHOLESALE = "wholesale", "Wholesale / distribution"
        SPARE_PARTS = "spare_parts", "Spare parts"
        MANUFACTURING = "manufacturing", "Manufacturing / production"
        FOOD = "food", "Food and catering"
        TAILORING = "tailoring", "Tailoring and fashion"
        PLUMBING = "plumbing", "Plumbing"
        ELECTRICAL = "electrical", "Electrical works"
        AC_REPAIR = "ac_repair", "Air-conditioner repair"
        BUILDING = "building", "Building and masonry"
        CARPENTRY = "carpentry", "Carpentry"
        PAINTING = "painting", "Painting"
        WELDING = "welding", "Welding and fabrication"
        TILING = "tiling", "Tiling"
        MECHANIC = "mechanic", "Auto mechanic"
        OTHER = "other", "Other"

    name = models.CharField("business name", max_length=150)
    slug = models.SlugField(max_length=170, unique=True, blank=True)
    business_type = models.CharField(max_length=10, choices=BusinessType.choices, default=BusinessType.PRODUCTS)
    category = models.CharField(max_length=20, choices=Category.choices, default=Category.RETAIL)
    description = models.TextField(blank=True, help_text="What you sell or the services you offer.")
    address = models.CharField("street address", max_length=255, blank=True)
    city = models.CharField(max_length=80, blank=True)
    state = models.CharField(max_length=80, blank=True)
    phone = models.CharField("phone number", max_length=20, blank=True)
    whatsapp = models.CharField(
        "WhatsApp number",
        max_length=20,
        blank=True,
        help_text="e.g. 08031234567 or +2348031234567. Customers use this to chat with you.",
    )
    email = models.EmailField(blank=True)
    opening_hours = models.CharField(max_length=120, blank=True, help_text="e.g. Mon–Sat, 8am – 6pm")
    logo = models.ImageField(upload_to="logos/", blank=True)
    is_published = models.BooleanField(
        "show on public directory", default=True, help_text="Untick to hide your profile from customers."
    )
    accept_online_payments = models.BooleanField(
        default=True, help_text="Let customers pay for products and services through the website."
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "businesses"

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.name)[:150] or "business"
            slug, n = base, 2
            while Business.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base}-{n}"
                n += 1
            self.slug = slug
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("businesses:profile", args=[self.slug])

    @property
    def location(self):
        return ", ".join(part for part in (self.address, self.city, self.state) if part)

    @property
    def short_location(self):
        return ", ".join(part for part in (self.city, self.state) if part)

    @property
    def sells_products(self):
        return self.business_type in (self.BusinessType.PRODUCTS, self.BusinessType.BOTH)

    @property
    def offers_services(self):
        return self.business_type in (self.BusinessType.SERVICES, self.BusinessType.BOTH)

    @property
    def is_service_provider(self):
        return self.business_type == self.BusinessType.SERVICES

    def whatsapp_url(self, message=None):
        if message is None:
            message = f"Hello {self.name}, I found your business on the website and I'd like to make an enquiry."
        return whatsapp_link(self.whatsapp or self.phone, message)


class Service(models.Model):
    """A service offered by a business, e.g. 'Fix leaking pipe' or 'Sew native attire'."""

    business = models.ForeignKey(Business, on_delete=models.CASCADE, related_name="services")
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Leave empty if the price depends on the job (customers will enquire on WhatsApp).",
    )
    price_note = models.CharField(max_length=60, blank=True, help_text="e.g. 'per visit', 'starting from'")
    is_active = models.BooleanField("show on profile", default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    @property
    def can_pay_online(self):
        return bool(self.price and self.price > 0 and self.business.accept_online_payments and self.is_active)

    def whatsapp_url(self):
        return self.business.whatsapp_url(
            f"Hello {self.business.name}, I'm interested in your service: {self.name}. Are you available?"
        )
