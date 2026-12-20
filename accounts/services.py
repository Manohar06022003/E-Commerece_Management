from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, ProtectedError, Q, Sum
from django.shortcuts import get_object_or_404

from cart.models import Cart_item
from orders.models import Order

from .models import Address

User = get_user_model()

ACTIVE_ORDER_STATUSES = ('PENDING', 'CONFIRMED', 'PROCESSING', 'SHIPPED')
_UNSET = object()


def get_filtered_customers(search_query=''):
    """Return non-staff customers annotated with order metrics and filtered by search query."""
    customers = (
        User.objects.filter(is_staff=False, is_superuser=False)
        .annotate(
            order_count=Count('user_orders', distinct=True),
            total_spent=Sum('user_orders__total_amount'),
        )
        .prefetch_related('addresses')
        .order_by('-date_joined')
    )

    cleaned_query = search_query.strip()
    if cleaned_query:
        customers = customers.filter(
            Q(username__icontains=cleaned_query)
            | Q(email__icontains=cleaned_query)
            | Q(phone_number__icontains=cleaned_query)
        )

    return customers


def toggle_customer_active_status(customer):
    """Toggle a customer's active state, persist it, and return (customer, state_label)."""
    customer.is_active = not customer.is_active
    customer.save(update_fields=['is_active'])
    state = 'activated' if customer.is_active else 'deactivated'
    return customer, state


# ===========================
# Customer / Storefront Services
# ===========================

def get_customer_dashboard_summary(user):
    """Return customer dashboard summary KPIs and recent orders preview."""
    order_stats = Order.objects.filter(user=user).aggregate(
        total_orders=Count('order_id'),
        active_orders=Count(
            'order_id',
            filter=Q(order_status__in=ACTIVE_ORDER_STATUSES),
        ),
    )
    cart_items = (
        Cart_item.objects.filter(cart__user_id=user).aggregate(
            total=Sum('quantity')
        )['total']
        or 0
    )
    saved_addresses = Address.objects.filter(user=user).count()
    recent_orders = list(
        Order.objects.filter(user=user)
        .annotate(item_count=Count('items'))
        .order_by('-created_at', '-order_id')[:3]
    )

    return {
        'total_orders': order_stats['total_orders'] or 0,
        'active_orders': order_stats['active_orders'] or 0,
        'cart_items': cart_items,
        'saved_addresses': saved_addresses,
        'recent_orders': recent_orders,
    }


def _normalize_phone_number(raw_phone, *, exclude_user_id=None):
    """Validate optional 10-digit phone number and ensure uniqueness."""
    if raw_phone is None:
        return None
    phone = str(raw_phone).strip()
    if not phone:
        return None
    if not phone.isdigit() or len(phone) != 10:
        raise ValidationError({'phone_number': ['Enter a valid 10-digit phone number.']})
    qs = User.objects.filter(phone_number=phone)
    if exclude_user_id is not None:
        qs = qs.exclude(pk=exclude_user_id)
    if qs.exists():
        raise ValidationError({'phone_number': ['This phone number is already registered.']})
    return phone


def register_customer(*, username, email, password, phone_number=None):
    """Create a new non-staff customer account using the same rules as SignUpForm."""
    cleaned_username = (username or '').strip()
    cleaned_email = (email or '').strip().lower()

    errors = {}
    if not cleaned_username:
        errors['username'] = ['Username is required.']
    elif User.objects.filter(username=cleaned_username).exists():
        errors['username'] = ['A user with that username already exists.']

    if not cleaned_email:
        errors['email'] = ['Email is required.']
    elif User.objects.filter(email__iexact=cleaned_email).exists():
        errors['email'] = ['An account with this email already exists.']

    try:
        cleaned_phone = _normalize_phone_number(phone_number)
    except ValidationError as exc:
        errors.update(exc.message_dict)
        cleaned_phone = None

    if errors:
        raise ValidationError(errors)

    candidate = User(
        username=cleaned_username,
        email=cleaned_email,
        phone_number=cleaned_phone,
    )
    try:
        validate_password(password, user=candidate)
    except ValidationError as exc:
        raise ValidationError({'password': list(exc.messages)}) from exc

    return User.objects.create_user(
        username=cleaned_username,
        email=cleaned_email,
        password=password,
        phone_number=cleaned_phone,
        is_staff=False,
        is_superuser=False,
    )


def authenticate_user(request, *, email, password):
    """Authenticate an active user by case-insensitive email and password."""
    cleaned_email = (email or '').strip()
    if not cleaned_email or not password:
        raise ValidationError('Email and password are required.')

    matched_email = (
        User.objects.filter(email__iexact=cleaned_email)
        .values_list('email', flat=True)
        .first()
    )
    user = authenticate(
        request=request,
        username=matched_email or cleaned_email.lower(),
        password=password,
    )
    if user is None:
        raise ValidationError('Invalid email or password.')
    return user


def update_customer_profile(
    user,
    *,
    username=_UNSET,
    email=_UNSET,
    first_name=_UNSET,
    last_name=_UNSET,
    phone_number=_UNSET,
):
    """Update editable customer profile fields safely with uniqueness checks."""
    update_fields = []
    errors = {}

    if username is not _UNSET:
        cleaned_username = (username or '').strip()
        if not cleaned_username:
            errors['username'] = ['Username cannot be blank.']
        elif (
            User.objects.filter(username=cleaned_username)
            .exclude(pk=user.pk)
            .exists()
        ):
            errors['username'] = ['A user with that username already exists.']
        else:
            user.username = cleaned_username
            update_fields.append('username')

    if email is not _UNSET:
        cleaned_email = (email or '').strip().lower()
        if not cleaned_email or '@' not in cleaned_email:
            errors['email'] = ['Enter a valid email address.']
        elif (
            User.objects.filter(email__iexact=cleaned_email)
            .exclude(pk=user.pk)
            .exists()
        ):
            errors['email'] = ['An account with this email already exists.']
        else:
            user.email = cleaned_email
            update_fields.append('email')

    if first_name is not _UNSET:
        user.first_name = (first_name or '').strip()
        update_fields.append('first_name')

    if last_name is not _UNSET:
        user.last_name = (last_name or '').strip()
        update_fields.append('last_name')

    if phone_number is not _UNSET:
        try:
            user.phone_number = _normalize_phone_number(
                phone_number,
                exclude_user_id=user.pk,
            )
            update_fields.append('phone_number')
        except ValidationError as exc:
            errors.update(exc.message_dict)

    if errors:
        raise ValidationError(errors)

    if update_fields:
        user.save(update_fields=update_fields)
    return user


def _validate_address_fields(*, address_type=None, door_no=None, street=None, city=None, state=None, pincode=None, partial=False):
    """Validate and normalize Address fields for create/update."""
    valid_types = {code for code, _ in Address.ADDRESS_TYPE}
    cleaned = {}
    errors = {}

    if address_type is not _UNSET and (address_type is not None or not partial):
        norm_type = str(address_type or 'HOME').strip().upper()
        if norm_type not in valid_types:
            errors['address_type'] = [f'Invalid address type. Choose one of: {", ".join(sorted(valid_types))}.']
        else:
            cleaned['address_type'] = norm_type

    required_text_fields = (
        ('door_no', door_no, 10),
        ('street', street, 100),
        ('city', city, 50),
        ('state', state, 50),
    )
    for field_name, raw_val, max_len in required_text_fields:
        if raw_val is _UNSET:
            continue
        val = str(raw_val or '').strip()
        if not val:
            errors[field_name] = [f'{field_name.replace("_", " ").title()} is required.']
        elif len(val) > max_len:
            errors[field_name] = [f'Ensure this field has no more than {max_len} characters.']
        else:
            cleaned[field_name] = val

    if pincode is not _UNSET:
        pin = str(pincode or '').strip()
        if not pin.isdigit() or len(pin) != 6:
            errors['pincode'] = ['Enter a valid 6-digit pincode.']
        else:
            cleaned['pincode'] = pin

    if errors:
        raise ValidationError(errors)
    return cleaned


def get_user_addresses(user):
    """Return all saved addresses owned by `user`, default first."""
    return Address.objects.filter(user=user).order_by('-is_default', '-created_at', '-address_id')


def get_user_address_or_404(user, address_id):
    """Return an Address owned by `user`, or raise Http404."""
    return get_object_or_404(Address, address_id=address_id, user=user)


def create_user_address(
    user,
    *,
    address_type='HOME',
    door_no='',
    street='',
    city='',
    state='',
    pincode='',
    is_default=False,
):
    """Create a saved address for `user`, enforcing a single default address atomically."""
    cleaned = _validate_address_fields(
        address_type=address_type,
        door_no=door_no,
        street=street,
        city=city,
        state=state,
        pincode=pincode,
        partial=False,
    )

    with transaction.atomic():
        existing_qs = Address.objects.select_for_update().filter(user=user)
        has_existing = existing_qs.exists()
        make_default = bool(is_default) or not has_existing

        if make_default and has_existing:
            existing_qs.filter(is_default=True).update(is_default=False)

        return Address.objects.create(
            user=user,
            is_default=make_default,
            **cleaned,
        )


def update_user_address(
    user,
    address_id,
    *,
    address_type=_UNSET,
    door_no=_UNSET,
    street=_UNSET,
    city=_UNSET,
    state=_UNSET,
    pincode=_UNSET,
    is_default=_UNSET,
):
    """Update an owned Address atomically, maintaining single-default invariant."""
    with transaction.atomic():
        address = get_object_or_404(
            Address.objects.select_for_update(),
            address_id=address_id,
            user=user,
        )
        cleaned = _validate_address_fields(
            address_type=address_type,
            door_no=door_no,
            street=street,
            city=city,
            state=state,
            pincode=pincode,
            partial=True,
        )
        update_fields = []
        for field_name, val in cleaned.items():
            setattr(address, field_name, val)
            update_fields.append(field_name)

        if is_default is not _UNSET:
            desired_default = bool(is_default)
            if desired_default:
                Address.objects.select_for_update().filter(
                    user=user,
                    is_default=True,
                ).exclude(pk=address.pk).update(is_default=False)
                address.is_default = True
                update_fields.append('is_default')
            else:
                address.is_default = False
                update_fields.append('is_default')

        if update_fields:
            address.save(update_fields=update_fields)
        return address


def set_default_address(user, address_id):
    """Mark one owned Address as default and demote all other addresses atomically."""
    with transaction.atomic():
        address = get_object_or_404(
            Address.objects.select_for_update(),
            address_id=address_id,
            user=user,
        )
        Address.objects.select_for_update().filter(
            user=user,
            is_default=True,
        ).exclude(pk=address.pk).update(is_default=False)
        if not address.is_default:
            address.is_default = True
            address.save(update_fields=['is_default'])
        return address


def delete_user_address(user, address_id):
    """Delete an owned Address, raising ValidationError if referenced by an Order."""
    with transaction.atomic():
        address = get_object_or_404(
            Address.objects.select_for_update(),
            address_id=address_id,
            user=user,
        )
        was_default = address.is_default
        try:
            address.delete()
        except ProtectedError as exc:
            raise ValidationError(
                'This address cannot be deleted because it is linked to an existing order.'
            ) from exc

        if was_default:
            replacement = (
                Address.objects.select_for_update()
                .filter(user=user)
                .order_by('-created_at', '-address_id')
                .first()
            )
            if replacement is not None:
                replacement.is_default = True
                replacement.save(update_fields=['is_default'])
        return True
