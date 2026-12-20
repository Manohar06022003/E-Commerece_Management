from rest_framework.pagination import PageNumberPagination


class StandardResultsSetPagination(PageNumberPagination):
    """Standard page-number pagination for REST API list endpoints."""

    page_size = 20
    page_size_query_param = 'page_size'
    max_page_size = 100
