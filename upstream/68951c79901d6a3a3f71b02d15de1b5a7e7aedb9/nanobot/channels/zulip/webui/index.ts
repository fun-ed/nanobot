import type { ChannelUiContribution } from "@/channel-plugins/types";

export default {
  presentation: {
    displayName: "Zulip",
    initials: "Z",
    color: "#6492FE",
    setup: {
      mode: "credentials",
      fields: [
        { key: "channels.zulip.site", section: "connection" },
        { key: "channels.zulip.botEmail", section: "credentials" },
        { key: "channels.zulip.apiKey", section: "credentials" },
        { key: "channels.zulip.streamId", section: "access" },
        { key: "channels.zulip.topicBindings", section: "access" },
        { key: "channels.zulip.allowFrom", section: "access" },
      ],
    },
  },
} satisfies ChannelUiContribution;
