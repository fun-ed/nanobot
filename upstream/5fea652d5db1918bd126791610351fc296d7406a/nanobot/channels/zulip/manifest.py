from nanobot.channels._manifest import field, required_fields
from nanobot.channels.contracts import ChannelSetupSpec
from nanobot.channels.plugin import ChannelPlugin
from nanobot.channels.zulip.config import validate_setup

_FIELDS = {
    "site": field(),
    "botEmail": field(),
    "apiKey": field("secret"),
    "streamId": field("int", default=0),
    "topicBindings": field("json", default={}),
    "allowFrom": field("list"),
}

PLUGIN = ChannelPlugin(
    name="zulip",
    display_name="Zulip",
    runtime=f"{__package__}.runtime:ZulipChannel",
    setup=ChannelSetupSpec(
        fields=_FIELDS,
        required=required_fields(*_FIELDS),
        official_url="https://zulip.com/help/add-a-bot-or-integration",
        validator=validate_setup,
    ),
    webui="webui/index.ts",
)
