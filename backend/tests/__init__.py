"""The test environment. Settings are read when `app` is first imported, so they are set here, which runs first.

Every run makes its own databases, named handbook_test_<time>_<pid>_..., and drops them at the end.
No test uses an API key or the network.
"""

import os
import time
from urllib.parse import urlsplit

# Where Postgres is, as a superuser. The database name in it, if any, is ignored.
_GIVEN = os.environ.get("TEST_DATABASE_URL", "postgresql://rag:rag@127.0.0.1:5434")
SERVER = urlsplit(_GIVEN)._replace(path="").geturl()

# xdist starts its processes from this one, so they all read the same run name.
RUN = os.environ.setdefault("HANDBOOK_TEST_RUN", f"handbook_test_{int(time.time())}_{os.getpid()}")
PROCESS = f"{RUN}_{os.environ.get('PYTEST_XDIST_WORKER', 'main')}"

os.environ |= {
    "OWNER_DATABASE_URL": f"{SERVER}/{PROCESS}_small",
    "OPENAI_API_KEY": "",
    "OTLP_ENDPOINT": "",
    "SESSION_SECRET": "a-secret-that-only-the-tests-use-0123456789",
    "SECURE_COOKIES": "false",
    "TRUST_FORWARDED_FOR": "false",
    "PUBLIC_DEMO": "false",
}
