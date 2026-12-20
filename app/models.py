try:
    from pydantic import BaseModel, Field, field_validator
except ImportError:
    from pydantic import BaseModel, Field, validator as field_validator

from typing import List, Optional
from datetime import datetime

class ProductBase(BaseModel):
    title: str
    slug: str
    short_description: Optional[str] = ""
    description: Optional[str] = ""
    price: float
    discount_price: Optional[float] = None
    offer_price: Optional[float] = None
    delivery_days: Optional[str] = "5-7 days"
    category: str
    subcategory: Optional[str] = None
    tags: List[str] = Field(default_factory=list)
    thumbnail: str
    gallery: List[str] = Field(default_factory=list)
    videos: List[str] = Field(default_factory=list)
    available_colors: List[str] = Field(default_factory=list)
    available_sizes: List[str] = Field(default_factory=list)
    material: Optional[str] = "Premium Matte PLA+ / PETG"
    print_quality: Optional[str] = "0.12mm High-Detail 3D Print"
    production_time: str
    stock: int
    SKU: Optional[str] = None
    sku: Optional[str] = None
    weight: Optional[float] = 250.0
    dimensions: Optional[str] = "6 in / 10 in / 14 in"
    shipping_weight: Optional[float] = 400.0
    rating: float = 0.0
    review_count: int = 0
    sales: int = 0
    views: int = 0
    featured: bool = False
    new_arrival: bool = False
    best_seller: bool = False
    published: bool = True
    pinned_to_top: bool = False
    has_custom_options: bool = False
    allow_photo_upload: bool = False
    allow_size_variants: bool = False
    size_variants: List[dict] = Field(default_factory=list)
    allow_quantity: bool = True
    disable_cod: bool = False
    show_best_value_packs: bool = True
    enable_a5: Optional[bool] = True
    enable_a4: Optional[bool] = True
    enable_a3: Optional[bool] = True
    price_a5: Optional[float] = None
    price_a4: Optional[float] = None
    price_a3: Optional[float] = None
    custom_size_1: Optional[str] = None
    custom_price_1: Optional[float] = None
    custom_size_2: Optional[str] = None
    custom_price_2: Optional[float] = None
    custom_size_3: Optional[str] = None
    custom_price_3: Optional[float] = None
    best_value_pack_1_buy: Optional[int] = None
    best_value_pack_1_get: Optional[int] = None
    best_value_pack_1_title: Optional[str] = None
    best_value_pack_1_subtitle: Optional[str] = None
    best_value_pack_2_buy: Optional[int] = None
    best_value_pack_2_get: Optional[int] = None
    best_value_pack_2_title: Optional[str] = None
    best_value_pack_2_subtitle: Optional[str] = None
    best_value_pack_3_buy: Optional[int] = None
    best_value_pack_3_get: Optional[int] = None
    best_value_pack_3_title: Optional[str] = None
    best_value_pack_3_subtitle: Optional[str] = None

class ProductCreate(ProductBase):
    pass

class ProductUpdate(BaseModel):
    title: Optional[str] = None
    slug: Optional[str] = None
    short_description: Optional[str] = None
    description: Optional[str] = None
    price: Optional[float] = None
    discount_price: Optional[float] = None
    offer_price: Optional[float] = None
    delivery_days: Optional[str] = None
    category: Optional[str] = None
    subcategory: Optional[str] = None
    tags: Optional[List[str]] = None
    thumbnail: Optional[str] = None
    gallery: Optional[List[str]] = None
    videos: Optional[List[str]] = None
    available_colors: Optional[List[str]] = None
    available_sizes: Optional[List[str]] = None
    material: Optional[str] = None
    print_quality: Optional[str] = None
    production_time: Optional[str] = None
    stock: Optional[int] = None
    SKU: Optional[str] = None
    sku: Optional[str] = None
    weight: Optional[float] = None
    dimensions: Optional[str] = None
    shipping_weight: Optional[float] = None
    rating: Optional[float] = None
    review_count: Optional[int] = None
    sales: Optional[int] = None
    views: Optional[int] = None
    featured: Optional[bool] = None
    new_arrival: Optional[bool] = None
    best_seller: Optional[bool] = None
    published: Optional[bool] = None
    pinned_to_top: Optional[bool] = None
    has_custom_options: Optional[bool] = None
    allow_photo_upload: Optional[bool] = None
    allow_size_variants: Optional[bool] = None
    size_variants: Optional[List[dict]] = None
    allow_quantity: Optional[bool] = None
    disable_cod: Optional[bool] = None
    show_best_value_packs: Optional[bool] = None
    enable_a5: Optional[bool] = None
    enable_a4: Optional[bool] = None
    enable_a3: Optional[bool] = None
    price_a5: Optional[float] = None
    price_a4: Optional[float] = None
    price_a3: Optional[float] = None
    custom_size_1: Optional[str] = None
    custom_price_1: Optional[float] = None
    custom_size_2: Optional[str] = None
    custom_price_2: Optional[float] = None
    custom_size_3: Optional[str] = None
    custom_price_3: Optional[float] = None
    best_value_pack_1_buy: Optional[int] = None
    best_value_pack_1_get: Optional[int] = None
    best_value_pack_1_title: Optional[str] = None
    best_value_pack_1_subtitle: Optional[str] = None
    best_value_pack_2_buy: Optional[int] = None
    best_value_pack_2_get: Optional[int] = None
    best_value_pack_2_title: Optional[str] = None
    best_value_pack_2_subtitle: Optional[str] = None
    best_value_pack_3_buy: Optional[int] = None
    best_value_pack_3_get: Optional[int] = None
    best_value_pack_3_title: Optional[str] = None
    best_value_pack_3_subtitle: Optional[str] = None

class Product(ProductBase):
    id: str = Field(alias="_id")
    created_at: datetime
    updated_at: datetime

    class Config:
        populate_by_name = True
        json_encoders = {
            datetime: lambda v: v.isoformat()
        }

class UserRegister(BaseModel):
    name: str
    email: str
    phone: str
    password: str

class UserLogin(BaseModel):
    email: str
    password: str

class UserDevLogin(BaseModel):
    phone: str

class SavedAddress(BaseModel):
    name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    stateVal: Optional[str] = None
    pinCode: Optional[str] = None

class UserOut(BaseModel):
    id: str
    phone: str
    name: Optional[str] = None
    email: Optional[str] = None
    saved_address: Optional[SavedAddress] = None

class UserProfileUpdate(BaseModel):
    name: Optional[str] = None
    email: Optional[str] = None
    saved_address: Optional[SavedAddress] = None

class CartItemInput(BaseModel):
    product_id: str
    quantity: int

class CartMergeInput(BaseModel):
    items: List[CartItemInput]

class UserOTPSend(BaseModel):
    phone: str
    name: str

class UserOTPVerify(BaseModel):
    phone: str
    otp: str

import html

def sanitize_string(val: Optional[str]) -> Optional[str]:
    if val is None or not isinstance(val, str):
        return val
    return html.escape(val.strip())

try:
    from pydantic import field_validator
    def validate_before(*fields):
        return field_validator(*fields, mode='before')
except ImportError:
    from pydantic import validator
    def validate_before(*fields):
        return validator(*fields, pre=True, allow_reuse=True)

class OrderItemInput(BaseModel):
    product_id: Optional[str] = None
    sku: Optional[str] = None
    SKU: Optional[str] = None
    title: str
    price: float
    original_price: Optional[float] = None
    is_free: Optional[bool] = False
    offer_applied: Optional[str] = None
    thumbnail: Optional[str] = None
    custom_photo: Optional[str] = None
    selected_size: Optional[str] = None

    @validate_before('title')
    @classmethod
    def sanitize_title(cls, v):
        return sanitize_string(v)

class OrderCreateInput(BaseModel):
    order_id: str
    name: str
    email: Optional[str] = None
    phone: str
    address: str
    payment_method: str = "upi"
    items: List[OrderItemInput]
    grand_total: float
    subtotal: Optional[float] = None
    delivery_charge: Optional[float] = None
    cod_fee: Optional[float] = None
    applied_offers: Optional[List[str]] = None
    status: str = "Processing"
    payment_status: str = "pending"
    razorpay_order_id: Optional[str] = None
    razorpay_payment_id: Optional[str] = None
    failure_reason: Optional[str] = None

    @validate_before('name', 'address', 'email', 'order_id')
    @classmethod
    def sanitize_order_fields(cls, v):
        return sanitize_string(v)

class PaymentOrderCreateInput(BaseModel):
    amount: float
    receipt: Optional[str] = None

class PaymentVerifyInput(BaseModel):
    razorpay_order_id: str
    razorpay_payment_id: str
    razorpay_signature: str

class PaymentLinkCreateInput(BaseModel):
    amount: float
    receipt: str
    name: str
    email: str
    phone: str
    callback_url: str
    address: Optional[str] = None
    items: Optional[List[OrderItemInput]] = None

class PaymentLinkVerifyInput(BaseModel):
    razorpay_payment_id: str
    razorpay_payment_link_id: str
    razorpay_payment_link_reference_id: str
    razorpay_payment_link_status: str
    razorpay_signature: str


class OrderStatusUpdateInput(BaseModel):
    status: Optional[str] = None
    tracking_id: Optional[str] = None
    courier_name: Optional[str] = None
    notify_whatsapp: bool = False
    is_prepared: Optional[bool] = None

class AdminLoginInput(BaseModel):
    login_id: str
    password: str

class StoreSettings(BaseModel):
    delivery_charge_threshold: float = 999.0
    delivery_charge: float = 70.0
    cod_fee: float = 40.0
    cod_enabled: bool = True
    upi_enabled: bool = True

class ReviewCreate(BaseModel):
    name: str
    location: str = "India"
    product: str
    badge: str = "Verified DM"
    rating: int = 5
    short_review: str
    image: str

class ProductReviewCreate(BaseModel):
    rating: int = 5
    title: Optional[str] = None
    comment: str



