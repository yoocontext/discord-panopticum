from dishka import (
    AsyncContainer,
    make_async_container,
)

from bootstrap.ioc.providers.bootstrap.settings import SettingsProvider
from bootstrap.ioc.providers.modules.discord.access import DiscordAccessProvider
from bootstrap.ioc.providers.seedwork.infra.alchemy import AlchemyProvider


def create_container() -> AsyncContainer:
    return make_async_container(
        SettingsProvider(),
        AlchemyProvider(),
        DiscordAccessProvider(),
    )
