"""
Kiwoom Screener Slack App — 진입점.

실행:
  export SLACK_BOT_TOKEN=xoxb-...
  export SLACK_APP_TOKEN=xapp-...
  python -m slack_app.app
"""
from __future__ import annotations

import logging
import os

from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

from slack_app.handlers import register_handlers

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)


def create_app() -> App:
    app = App(token=os.environ["SLACK_BOT_TOKEN"])
    register_handlers(app)
    logger.info("Slack app handlers registered")
    return app


def main() -> None:
    app = create_app()
    handler = SocketModeHandler(app, os.environ["SLACK_APP_TOKEN"])
    logger.info("Starting Slack app in Socket Mode...")
    handler.start()


if __name__ == "__main__":
    main()
