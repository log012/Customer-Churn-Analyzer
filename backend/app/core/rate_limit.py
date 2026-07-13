"""A single shared Limiter instance - defined here (not in main.py) so
app/api/auth.py can import it for its @limiter.limit(...) decorators
without a circular import (main.py imports the auth router)."""
from slowapi import Limiter
from slowapi.util import get_remote_address

limiter = Limiter(key_func=get_remote_address)
