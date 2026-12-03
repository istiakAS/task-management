from users.roles import invalidate_user_role_cache


class UserRoleCacheMiddleware:
    """Keep per-request group/role caches strictly scoped to a single request lifecycle."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        invalidate_user_role_cache(getattr(request, 'user', None))
        try:
            return self.get_response(request)
        finally:
            invalidate_user_role_cache(getattr(request, 'user', None))
