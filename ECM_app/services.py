from collections import defaultdict
import csv
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db.models import Avg, Count, Sum
from django.http import HttpResponse
from django.utils import timezone

from orders.models import Order, Order_item
from payments.models import Payment
from products.models import Product

User = get_user_model()

from .utils import DEFAULT_LOW_STOCK_THRESHOLD, get_low_stock_threshold


def _to_local_date(dt):
    if dt is None:
        return None
    if timezone.is_aware(dt):
        return timezone.localtime(dt).date()
    return dt.date()


def _make_aware_start(day):
    naive_dt = datetime.combine(day, time.min)
    if timezone.is_naive(naive_dt):
        return timezone.make_aware(naive_dt, timezone.get_current_timezone())
    return naive_dt


def _get_revenue_records(start_date):
    """Return (created_at, amount) pairs for successful sales since start_date."""
    start_dt = _make_aware_start(start_date)
    if Payment.objects.exists():
        return list(
            Payment.objects.filter(
                payment_status='SUCCESS',
                created_at__gte=start_dt,
            ).values_list('created_at', 'amount')
        )
    return list(
        Order.objects.filter(
            order_status='DELIVERED',
            created_at__gte=start_dt,
        ).values_list('created_at', 'total_amount')
    )


def get_total_revenue():
    """Return overall successful sales revenue from Django database."""
    if Payment.objects.exists():
        total = Payment.objects.filter(payment_status='SUCCESS').aggregate(
            total=Sum('amount')
        )['total']
    else:
        total = Order.objects.filter(order_status='DELIVERED').aggregate(
            total=Sum('total_amount')
        )['total']
    return total or Decimal('0.00')


def build_revenue_chart_data():
    """Build Daily, Weekly, Monthly, and Yearly revenue series for Chart.js."""
    today = timezone.localdate()

    # 1. Daily: last 14 days
    daily_start = today - timedelta(days=13)
    daily_days = [daily_start + timedelta(days=i) for i in range(14)]
    daily_totals = defaultdict(Decimal)

    # 2. Weekly: last 8 weeks (Monday-based)
    current_week_start = today - timedelta(days=today.weekday())
    weekly_start = current_week_start - timedelta(weeks=7)
    weekly_starts = [weekly_start + timedelta(weeks=i) for i in range(8)]
    weekly_totals = defaultdict(Decimal)

    # 3. Monthly: last 12 months
    base_month_index = today.year * 12 + (today.month - 1)
    monthly_keys = []
    for offset in range(11, -1, -1):
        yr, m_zero = divmod(base_month_index - offset, 12)
        monthly_keys.append((yr, m_zero + 1))
    monthly_start = date(monthly_keys[0][0], monthly_keys[0][1], 1)
    monthly_totals = defaultdict(Decimal)

    # 4. Yearly: last 5 years
    yearly_keys = [today.year - offset for offset in range(4, -1, -1)]
    yearly_start = date(yearly_keys[0], 1, 1)
    yearly_totals = defaultdict(Decimal)

    earliest_date = min(daily_start, weekly_start, monthly_start, yearly_start)
    records = _get_revenue_records(earliest_date)

    for created_at, amount in records:
        rec_date = _to_local_date(created_at)
        if rec_date is None or amount is None:
            continue
        amt = Decimal(amount)

        if rec_date >= daily_start:
            daily_totals[rec_date] += amt

        rec_week_start = rec_date - timedelta(days=rec_date.weekday())
        if rec_week_start >= weekly_start:
            weekly_totals[rec_week_start] += amt

        if (rec_date.year, rec_date.month) >= monthly_keys[0]:
            monthly_totals[(rec_date.year, rec_date.month)] += amt

        if rec_date.year >= yearly_keys[0]:
            yearly_totals[rec_date.year] += amt

    return {
        'daily': {
            'labels': [d.strftime('%d %b') for d in daily_days],
            'values': [float(daily_totals[d]) for d in daily_days],
        },
        'weekly': {
            'labels': [f"Wk {w.strftime('%d %b')}" for w in weekly_starts],
            'values': [float(weekly_totals[w]) for w in weekly_starts],
        },
        'monthly': {
            'labels': [date(yr, mo, 1).strftime('%b %Y') for yr, mo in monthly_keys],
            'values': [float(monthly_totals[key]) for key in monthly_keys],
        },
        'yearly': {
            'labels': [str(yr) for yr in yearly_keys],
            'values': [float(yearly_totals[yr]) for yr in yearly_keys],
        },
    }


def build_order_analytics_data():
    """Aggregate order counts across statuses for the Order Analytics chart."""
    raw_counts = {
        row['order_status']: row['total']
        for row in Order.objects.values('order_status').annotate(total=Count('order_id'))
    }

    status_specs = [
        ('PENDING', 'Pending', '#f59e0b'),
        ('PROCESSING', 'Processing', '#3b82f6'),
        ('SHIPPED', 'Shipped', '#6366f1'),
        ('DELIVERED', 'Delivered', '#16a34a'),
        ('CANCELLED', 'Cancelled', '#ef4444'),
    ]

    confirmed_count = raw_counts.get('CONFIRMED', 0)
    if confirmed_count > 0:
        status_specs.insert(1, ('CONFIRMED', 'Confirmed', '#0ea5e9'))

    items = []
    for code, label, color in status_specs:
        items.append({
            'code': code,
            'label': label,
            'count': raw_counts.get(code, 0),
            'color': color,
        })

    return {
        'labels': [item['label'] for item in items],
        'values': [item['count'] for item in items],
        'colors': [item['color'] for item in items],
        'breakdown': items,
        'total': sum(item['count'] for item in items),
    }


def get_dashboard_metrics(low_stock_threshold=DEFAULT_LOW_STOCK_THRESHOLD):
    """Return the six Section 2 KPI stats from the database."""
    return {
        'total_revenue': get_total_revenue(),
        'total_orders': Order.objects.count(),
        'total_customers': User.objects.filter(is_staff=False, is_superuser=False).count(),
        'total_products': Product.objects.filter(is_active=True).count(),
        'pending_orders': Order.objects.filter(order_status='PENDING').count(),
        'low_stock_products': Product.objects.filter(
            is_active=True,
            product_stock__lte=low_stock_threshold,
        ).count(),
    }


def get_top_selling_products(limit=5):
    """Return top-selling products ranked by units sold and revenue."""
    return list(
        Order_item.objects.exclude(Order__order_status='CANCELLED')
        .values(
            'product__product_id',
            'product__product_name',
            'product__product_brand',
            'product__product_stock',
            'product__product_category__category_name',
        )
        .annotate(
            units_sold=Sum('quantity'),
            revenue=Sum('subtotal'),
        )
        .order_by('-units_sold', '-revenue')[:limit]
    )


def get_business_reports_data():
    """Return aggregated revenue, category sales, payment breakdown, order analytics, and top products."""
    total_revenue = get_total_revenue()
    total_orders = Order.objects.count()
    avg_order_value = (
        Order.objects.exclude(order_status='CANCELLED').aggregate(avg=Avg('total_amount'))['avg']
        or Decimal('0.00')
    )

    category_sales = list(
        Order_item.objects.exclude(Order__order_status='CANCELLED')
        .values('product__product_category__category_name')
        .annotate(
            units_sold=Sum('quantity'),
            revenue=Sum('subtotal'),
            order_count=Count('Order', distinct=True),
        )
        .order_by('-revenue')
    )

    payment_breakdown = list(
        Payment.objects.filter(payment_status='SUCCESS')
        .values('payment_method')
        .annotate(
            tx_count=Count('payment_id'),
            total_amount=Sum('amount'),
        )
        .order_by('-total_amount')
    )

    order_analytics = build_order_analytics_data()
    top_products = get_top_selling_products(limit=10)

    return {
        'total_revenue': total_revenue,
        'total_orders': total_orders,
        'avg_order_value': avg_order_value,
        'category_sales': category_sales,
        'payment_breakdown': payment_breakdown,
        'order_analytics': order_analytics,
        'top_products': top_products,
    }


def build_orders_csv_response():
    """Return a downloadable CSV HttpResponse of all orders for admin reporting."""
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="ecm_orders_report.csv"'

    writer = csv.writer(response)
    writer.writerow(['Order ID', 'Customer', 'Email', 'Amount', 'Status', 'City', 'Created At'])

    orders = Order.objects.select_related('user', 'shipping_address').order_by('-created_at')
    for order in orders:
        writer.writerow([
            order.order_id,
            order.user.username,
            order.user.email,
            f'{order.total_amount:.2f}',
            order.get_order_status_display(),
            order.shipping_address.city,
            order.created_at.strftime('%Y-%m-%d %H:%M'),
        ])

    return response
