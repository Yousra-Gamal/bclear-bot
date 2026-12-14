"""Fixed replies (Arabic and English) and the /start welcome text. Copied from the team notebook."""

MESSAGES = {
    "missing_fields": {
        "ar": "لإتمام طلبك، يرجى تزويدنا بـ:\n- {fields}",
        "en": "To complete your order, please provide:\n- {fields}"
    },
    "order_confirmed": {
        "ar": "تم تأكيد طلبك بنجاح! رقم الطلب: {order_number}\nالمنتجات:\n{items}",
        "en": "Order confirmed! Order number: {order_number}\nItems:\n{items}"
    },
    "invalid_product": {
        "ar": "المنتج '{product}' غير متوفر.",
        "en": "Product '{product}' is not available."
    },
    "invalid_quantity": {
        "ar": "الكمية غير صحيحة لـ {product}.",
        "en": "Invalid quantity for {product}."
    },
    "phone_invalid": {
        "ar": "الرجاء إدخال رقم هاتف صحيح.",
        "en": "Please enter a valid phone number."
    },
    "default": {
        "ar": "هذا الطلب غير مدعوم حالياً.",
        "en": "This request is not supported at the moment."
    },
    "cancel_success": {
    "ar": "تم إلغاء الطلب رقم {order_number} بنجاح.",
    "en": "Order number {order_number} has been successfully cancelled."
    },
    "cancel_not_found": {
        "ar": "عذراً، لا يوجد طلب بهذا الرقم.",
        "en": "Sorry, no order found with that number."
    },
    "cancel_need_number": {
        "ar": "الرجاء تزويدنا برقم الطلب لإتمام الإلغاء.",
        "en": "Please provide the order number to cancel."
    },
    "edit_success": {
        "ar": "تم تعديل الطلب رقم {order_number} بنجاح.",
        "en": "Order number {order_number} has been successfully updated."
    },
    "edit_not_found": {
        "ar": "عذراً، الطلب غير موجود.",
        "en": "Sorry, the order does not exist."
    },
    "edit_need_number": {
        "ar": "الرجاء تزويدنا برقم الطلب لإتمام التعديل.",
        "en": "Please provide the order number to edit."
    },
    "edit_invalid_quantity": {
        "ar": "الرجاء إدخال كمية صحيحة.",
        "en": "Please enter a valid quantity."
    },
    "edit_invalid_product": {
        "ar": "عذراً، هذا المنتج غير متوفر لدينا.",
        "en": "Sorry, this product is not available."
    },
    "address_invalid": {
    "ar": "الرجاء كتابة عنوان أوضح لتسهيل عملية التوصيل.",
    "en": "Please provide a clearer address to ensure proper delivery."
    },
    "edit_parse_error": {
    "ar": "تعذّر فهم التعديل المطلوب. يرجى توضيح التغيير الذي تريد إجراءه.",
    "en": "Unable to understand the requested edit. Please clarify the changes you want."
    },
    "load_error": {
    "ar": "حدث خطأ أثناء تحميل البيانات، يرجى المحاولة مرة أخرى.",
    "en": "An error occurred while loading the data. Please try again."
    },
    }

# Added for the Telegram version
MESSAGES["pending_cancelled"] = {
    "ar": "تم إلغاء الطلب الحالي.",
    "en": "The current order has been cancelled.",
}

WELCOME = 'مرحباً بك في متجر Bclear Cosmetics! 🌸 أنا مساعدك الذكي هنا لمساعدتك في:\n💕 اختيار منتجات العناية بالبشرة والجسم المناسبة لنوع بشرتك.\n💕 معرفة الأسعار وتفاصيل المنتجات.\n💕 المساعدة في إتمام طلباتك بكل سهولة. \u200bاضغطي على زر (Start / ابدأ) في الأسفل لتبدأي روتين العناية الخاص بكِ! 🩷'
