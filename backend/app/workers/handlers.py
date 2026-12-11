"""Importing this module registers every outbox consumer."""

from app.modules.agents import handlers as _agents  # noqa: F401,E402
from app.modules.catalogue import handlers as _catalogue  # noqa: F401
from app.modules.fulfilment import handlers as _fulfilment  # noqa: F401
from app.modules.notifications import handlers as _notifications  # noqa: F401
from app.modules.payments import handlers as _payments  # noqa: F401
from app.modules.receipts import handlers as _receipts  # noqa: F401
