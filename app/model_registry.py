"""Import all ORM models so Alembic and metadata-based tests see every table."""

from app import models as core_models  # noqa: F401
from app.domains.currency_catalog import models as currency_models  # noqa: F401
from app.domains.item_catalog import models as item_models  # noqa: F401
from app.domains.player_currency import models as player_currency_models  # noqa: F401
from app.domains.player_inventory import models as inventory_models  # noqa: F401
