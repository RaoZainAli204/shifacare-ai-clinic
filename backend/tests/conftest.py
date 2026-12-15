"""Point the test suite at a throwaway local Postgres so it never touches the real database.

Some tests press "Reset demo data", so by default they run on an embedded Postgres (pgserver,
see requirements-dev.txt). Set TEST_DATABASE_URL to run them against a specific database instead.
"""
import os
import tempfile

if os.getenv("TEST_DATABASE_URL"):
    os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
else:
    try:
        import pgserver
    except ImportError:  # pragma: no cover
        pgserver = None
    if pgserver is not None:
        _server = pgserver.get_server(tempfile.mkdtemp(prefix="shifacare-test-pg-"), cleanup_mode="delete")
        os.environ["DATABASE_URL"] = _server.get_uri()
    else:
        print("\n[tests] pgserver is not installed: database tests will use DATABASE_URL from .env, "
              "and they reset its demo data.\n")
