from dishka import (
    AsyncContainer,
    make_async_container,
)

from bootstrap.ioc.providers.bootstrap.settings import SettingsProvider
from bootstrap.ioc.providers.modules.discord.access import DiscordAccessProvider
from bootstrap.ioc.providers.modules.discord.application.use_cases import (
    DiscordUseCasesProvider,
)
from bootstrap.ioc.providers.modules.discord.delivery.events import (
    DiscordEventsProvider,
)
from bootstrap.ioc.providers.modules.discord.infra.queries import (
    DiscordQueriesProvider,
)
from bootstrap.ioc.providers.modules.discord.infra.sdk import (
    DiscordSdkProvider,
)
from bootstrap.ioc.providers.modules.intelligence import IntelligenceProvider
from bootstrap.ioc.providers.modules.mcp import McpProvider
from bootstrap.ioc.providers.seedwork.infra.alchemy import AlchemyProvider


def create_container() -> AsyncContainer:
    return make_async_container(
        SettingsProvider(),
        McpProvider(),
        AlchemyProvider(),
        DiscordAccessProvider(),
        DiscordUseCasesProvider(),
        DiscordQueriesProvider(),
        DiscordEventsProvider(),
        DiscordSdkProvider(),
        IntelligenceProvider(),
    )
