"""One-shot durable email digest worker."""

import logging
import sys

from .config import env
from .notifications import NotificationDispatcher, ResendMailer
from .repository import PostgresRepository


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    repository = PostgresRepository.from_env()
    try:
        mailer = ResendMailer.from_env()
        dispatcher = NotificationDispatcher(repository, mailer,
                                            site_url=env("JOB_ALERT_SITE_URL") or "")
        result = dispatcher.run_once()
        logging.getLogger(__name__).info("notification digests claimed=%d accepted=%d failed=%d",
                                         result.claimed, result.accepted, result.failed)
        return 1 if result.failed else 0
    finally:
        repository.close()


if __name__ == "__main__":
    sys.exit(main())
