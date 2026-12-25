"""Check Zulip credentials and routing without starting the gateway."""

import argparse
import asyncio
from pathlib import Path

from pydantic import ValidationError

from nanobot.bus.queue import MessageBus
from nanobot.channels.zulip.runtime import ZulipChannel, ZulipError
from nanobot.config.loader import ConfigLoadError, load_config


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    args = parser.parse_args()
    try:
        config = load_config(args.config.expanduser().resolve())
        channel = ZulipChannel(getattr(config.channels, "zulip", {}), MessageBus())
        asyncio.run(channel.verify_setup())
    except (ConfigLoadError, ValidationError):
        parser.exit(1, "Zulip preflight failed: invalid nanobot or Zulip configuration.\n")
    except (ZulipError, ValueError) as error:
        parser.exit(1, f"Zulip preflight failed: {error}\n")
    print("Zulip preflight passed: dedicated bot, protected private stream, and exact topic bindings.")


if __name__ == "__main__":
    main()
