import devices  # noqa: F401 E402
import health  # noqa: F401 E402
import metrics  # noqa: F401 E402
import ml  # noqa: F401 E402
import prompts  # noqa: F401 E402
import reports  # noqa: F401 E402
import resources  # noqa: F401 E402
from server import mcp

import prometheus  # noqa: F401 E402

app = mcp.http_app(transport="sse")
