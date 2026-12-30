"""Import every ORM model so metadata is complete (Alembic autogenerate, tests)."""

from app.events.models import *  # noqa: F401,F403
from app.modules.academic.models import *  # noqa: F401,F403
from app.modules.agents.models import *  # noqa: F401,F403
from app.modules.audit.models import *  # noqa: F401,F403
from app.modules.catalogue.models import *  # noqa: F401,F403
from app.modules.commerce.models import *  # noqa: F401,F403
from app.modules.content.models import *  # noqa: F401,F403
from app.modules.fulfilment.models import *  # noqa: F401,F403
from app.modules.identity.models import *  # noqa: F401,F403
from app.modules.notifications.models import *  # noqa: F401,F403
from app.modules.operations.models import *  # noqa: F401,F403
from app.modules.payments.models import *  # noqa: F401,F403
from app.modules.practice.models import *  # noqa: F401,F403
from app.modules.question_bank.models import *  # noqa: F401,F403
from app.modules.question_generation.models import *  # noqa: F401,F403
from app.modules.receipts.models import *  # noqa: F401,F403
from app.modules.subscriptions.models import *  # noqa: F401,F403
