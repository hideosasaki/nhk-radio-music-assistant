"""Tests for NHK Radio MA provider."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock

import pytest

from music_assistant_models.enums import ContentType, LinkType, MediaType, StreamType
from music_assistant_models.media_items import (
    BrowseFolder,
    Podcast,
    PodcastEpisode,
    ProviderMapping,
    Radio,
    RecommendationFolder,
)

from nhk_radio_ma import NhkRadioProvider
from nhk_radio_ma.const import CONF_STORED_PODCASTS, CONF_STORED_RADIOS, DOMAIN


def _radio(item_id: str, name: str) -> Radio:
    """Helper to create a Radio with required fields."""
    return Radio(
        item_id=item_id,
        provider=DOMAIN,
        name=name,
        provider_mappings={
            ProviderMapping(
                item_id=item_id,
                provider_domain=DOMAIN,
                provider_instance=DOMAIN,
            )
        },
    )


def _podcast(item_id: str, name: str) -> Podcast:
    """Helper to create a Podcast with required fields."""
    return Podcast(
        item_id=item_id,
        provider=DOMAIN,
        name=name,
        provider_mappings={
            ProviderMapping(
                item_id=item_id,
                provider_domain=DOMAIN,
                provider_instance=DOMAIN,
            )
        },
    )


# --- Browse ---


async def test_browse_root(provider: NhkRadioProvider) -> None:
    """Root returns 4 folders."""
    result = await provider.browse("")
    assert len(result) == 4
    assert all(isinstance(r, BrowseFolder) for r in result)
    assert all(r.media_type == MediaType.FOLDER for r in result)
    names = [r.name for r in result]
    assert names == ["ライブ放送", "新着番組", "ジャンル", "五十音順"]


async def test_browse_live(provider: NhkRadioProvider) -> None:
    """Live returns Radio items for each channel."""
    result = await provider.browse(f"{DOMAIN}://live")
    assert len(result) == 3
    assert all(isinstance(r, Radio) for r in result)
    item_ids = {r.item_id for r in result}
    assert item_ids == {"live:r1", "live:r2", "live:fm"}


async def test_browse_new_series_list(provider: NhkRadioProvider) -> None:
    """New arrivals returns series folders with correct paths."""
    result = await provider.browse(f"{DOMAIN}://new")
    assert len(result) == 2
    assert all(isinstance(r, BrowseFolder) for r in result)
    assert result[0].path == f"{DOMAIN}://new/F684_01"
    assert result[1].path == f"{DOMAIN}://new/F685_02"


async def test_browse_series_multiple_episodes(provider: NhkRadioProvider) -> None:
    """Multiple episodes: series Podcast followed by PodcastEpisodes."""
    result = await provider.browse(f"{DOMAIN}://new/F684_01")
    assert len(result) == 3
    # First item is the series Podcast
    assert isinstance(result[0], Podcast)
    assert result[0].item_id == "series:F684/01"
    assert result[0].metadata.description == "シリーズ説明"
    assert result[0].publisher == "NHK R1"
    assert result[0].metadata.links is not None
    link = next(iter(result[0].metadata.links))
    assert link.type == LinkType.WEBSITE
    assert link.url == "https://nhk.jp/series/F684"
    # Remaining items are PodcastEpisodes
    assert all(isinstance(r, PodcastEpisode) for r in result[1:])
    assert result[1].item_id == "od:F684/01/ep001"
    assert result[2].item_id == "od:F684/01/ep002"
    assert result[1].duration == 1800  # 30 minutes
    assert result[1].podcast.item_id == "series:F684/01"
    assert result[1].podcast.name == "テストシリーズ"
    assert result[1].metadata.performers == {"出演者"}
    assert result[1].metadata.release_date is not None


async def test_browse_series_single_episode(provider: NhkRadioProvider) -> None:
    """Single episode: Podcast plus one PodcastEpisode."""
    series, episodes = provider._client.get_ondemand_programs.return_value
    provider._client.get_ondemand_programs.return_value = (series, episodes[:1])
    result = await provider.browse(f"{DOMAIN}://new/F684_01")
    assert len(result) == 2
    assert isinstance(result[0], Podcast)
    assert result[0].item_id == "series:F684/01"
    assert isinstance(result[1], PodcastEpisode)
    assert result[1].item_id == "od:F684/01/ep001"


async def test_browse_genre_list(provider: NhkRadioProvider) -> None:
    """Genre root returns genre folders."""
    result = await provider.browse(f"{DOMAIN}://genre")
    assert len(result) == 2
    assert all(isinstance(r, BrowseFolder) for r in result)
    assert result[0].name == "音楽"
    assert result[1].name == "ドラマ"


async def test_browse_kana_list(provider: NhkRadioProvider) -> None:
    """Kana root returns 10 kana folders."""
    result = await provider.browse(f"{DOMAIN}://kana")
    assert len(result) == 10
    assert all(isinstance(r, BrowseFolder) for r in result)
    assert result[0].name == "あ行"


# --- Search ---


async def test_search(provider: NhkRadioProvider) -> None:
    """Search returns Podcast items from on-demand results."""
    results = await provider.search("テスト", [MediaType.PODCAST], limit=5)
    assert len(results.podcasts) == 1
    assert results.podcasts[0].item_id == "series:F684/01"


async def test_search_wrong_media_type(provider: NhkRadioProvider) -> None:
    """Search with non-PODCAST type returns empty."""
    results = await provider.search("テスト", [MediaType.TRACK], limit=5)
    assert len(results.podcasts) == 0


# --- Podcast Episode (on-demand) ---


async def test_get_podcast_episode(provider: NhkRadioProvider) -> None:
    """get_podcast_episode returns a PodcastEpisode for an on-demand episode."""
    episode = await provider.get_podcast_episode("od:F684/01/ep001")
    assert isinstance(episode, PodcastEpisode)
    assert episode.item_id == "od:F684/01/ep001"
    assert episode.duration == 1800
    assert episode.podcast.item_id == "series:F684/01"
    assert episode.podcast.name == "テストシリーズ"


async def test_get_podcast_episode_unknown(provider: NhkRadioProvider) -> None:
    """get_podcast_episode raises ValueError for unknown ID."""
    with pytest.raises(ValueError, match="Unknown episode"):
        await provider.get_podcast_episode("live:r1")


# --- Podcast ---


async def test_get_podcast(provider: NhkRadioProvider) -> None:
    """get_podcast returns a Podcast for a series."""
    podcast = await provider.get_podcast("series:F684/01")
    assert isinstance(podcast, Podcast)
    assert podcast.item_id == "series:F684/01"
    assert podcast.name == "テストシリーズ"


async def test_get_podcast_unknown(provider: NhkRadioProvider) -> None:
    """get_podcast raises ValueError for unknown ID."""
    with pytest.raises(ValueError, match="Unknown podcast"):
        await provider.get_podcast("live:r1")


async def test_get_podcast_episodes(provider: NhkRadioProvider) -> None:
    """get_podcast_episodes yields PodcastEpisode items."""
    episodes = [ep async for ep in provider.get_podcast_episodes("series:F684/01")]
    assert len(episodes) == 2
    assert all(isinstance(ep, PodcastEpisode) for ep in episodes)
    assert episodes[0].item_id == "od:F684/01/ep001"
    assert episodes[1].item_id == "od:F684/01/ep002"


# --- Stream Details ---


async def test_stream_details_live(provider: NhkRadioProvider) -> None:
    """Live stream returns HLS with correct URL, metadata, and no seek."""
    details = await provider.get_stream_details("live:r1")
    assert details.stream_type == StreamType.HLS
    assert details.media_type == MediaType.RADIO
    assert details.audio_format.content_type == ContentType.AAC
    assert "r1" in details.path
    assert details.stream_metadata is not None
    assert details.stream_metadata.title == "テストタイトル"
    assert details.stream_metadata.album == "テスト番組"
    assert details.stream_metadata.artist == "テスト説明"
    assert details.stream_metadata.image_url == "https://nhk.jp/thumb.jpg"
    assert details.can_seek is False
    assert details.allow_seek is False
    assert details.stream_metadata_update_callback is not None
    assert details.stream_metadata_update_interval == 10


async def test_live_metadata_update_on_program_change(
    provider: NhkRadioProvider,
) -> None:
    """Metadata callback updates title and image from live cache."""
    from tests.conftest import _make_live_info, _make_live_program
    from nhk_radio import LiveInfo

    # Start with initial program
    details = await provider.get_stream_details("live:r1")
    assert details.stream_metadata.title == "テストタイトル"
    assert details.stream_metadata.album == "テスト番組"
    assert details.stream_metadata.artist == "テスト説明"
    assert details.stream_metadata.image_url == "https://nhk.jp/thumb.jpg"

    # Simulate on_live_program_change updating the cache
    new_program = _make_live_program(
        series_name="次の番組",
        title="次のタイトル",
        channel_id="r1",
        thumbnail_url="https://nhk.jp/next_thumb.jpg",
    )
    new_info = LiveInfo(
        channel=_make_live_info("r1").channel,
        area=_make_live_info("r1").area,
        previous=None,
        present=new_program,
        following=None,
    )
    provider._live_cache["r1"] = new_info

    # Call the metadata update callback (simulates what MA server does periodically)
    await details.stream_metadata_update_callback(details, 10)

    # Verify metadata is updated from cache
    assert details.stream_metadata.title == "次のタイトル"
    assert details.stream_metadata.album == "次の番組"
    assert details.stream_metadata.artist == "テスト説明"
    assert details.stream_metadata.image_url == "https://nhk.jp/next_thumb.jpg"


async def test_live_metadata_update_cache_miss(
    provider: NhkRadioProvider,
) -> None:
    """Metadata callback does nothing when channel not in cache."""
    details = await provider.get_stream_details("live:r1")
    original_title = details.stream_metadata.title

    # Clear cache to simulate cache miss
    provider._live_cache.clear()

    # Should not raise, metadata stays unchanged
    await details.stream_metadata_update_callback(details, 10)
    assert details.stream_metadata.title == original_title


async def test_live_watcher_starts_on_playback(
    provider: NhkRadioProvider, mock_nhk_client: AsyncMock
) -> None:
    """get_stream_details starts live watcher background task."""
    # Before playback, no watcher
    assert provider._live_watcher_task is None

    await provider.get_stream_details("live:r1")

    # Watcher should be started
    assert provider._live_watcher_task is not None
    assert not provider._live_watcher_task.done()

    # Clean up
    provider._live_watcher_task.cancel()


async def test_live_watcher_populates_cache(
    provider: NhkRadioProvider, mock_nhk_client: AsyncMock
) -> None:
    """Live watcher updates cache when on_live_program_change yields."""
    from tests.conftest import _make_live_info

    # Set up mock async generator for on_live_program_change
    new_info = _make_live_info("r1", "R1")

    async def mock_generator():
        yield new_info

    mock_nhk_client.on_live_program_change = mock_generator

    # Run watcher (it will consume the generator and stop)
    await provider._watch_live_programs()

    assert "r1" in provider._live_cache
    assert provider._live_cache["r1"] is new_info


async def test_get_stream_details_seeds_cache(
    provider: NhkRadioProvider,
) -> None:
    """get_stream_details seeds the live cache with initial data."""
    assert "r1" not in provider._live_cache

    await provider.get_stream_details("live:r1")

    assert "r1" in provider._live_cache


async def test_unload_cancels_watcher(
    provider: NhkRadioProvider, mock_nhk_client: AsyncMock
) -> None:
    """unload cancels the live watcher task."""
    await provider.get_stream_details("live:r1")
    task = provider._live_watcher_task
    assert task is not None

    await provider.unload()
    # Allow cancellation to propagate
    try:
        await task
    except asyncio.CancelledError:
        pass
    assert task.cancelled()


async def test_stream_details_ondemand(provider: NhkRadioProvider) -> None:
    """On-demand stream returns CUSTOM with URL in data and seek enabled."""
    details = await provider.get_stream_details("od:F684/01/ep001")
    assert details.stream_type == StreamType.CUSTOM
    assert details.media_type == MediaType.PODCAST_EPISODE
    assert "ondemand" in details.data
    assert details.stream_metadata is not None
    assert details.can_seek is True
    assert details.allow_seek is True
    assert details.duration == 1800


async def test_stream_details_series(provider: NhkRadioProvider) -> None:
    """Series stream returns latest episode."""
    details = await provider.get_stream_details("series:F684/01")
    assert details.stream_type == StreamType.CUSTOM
    assert details.stream_metadata is not None
    assert details.stream_metadata.title == "エピソード1"
    assert details.stream_metadata.album == "テストシリーズ"
    assert details.stream_metadata.artist is not None
    assert "放送" in details.stream_metadata.artist
    assert details.stream_metadata.description == "エピソード説明"


async def test_stream_details_unknown(provider: NhkRadioProvider) -> None:
    """Unknown item_id raises ValueError."""
    with pytest.raises(ValueError, match="Unknown item"):
        await provider.get_stream_details("invalid:xyz")


# --- Library ---


async def test_library_add_remove_radio(provider: NhkRadioProvider) -> None:
    """Add and remove live radio items from library."""
    radio = _radio("live:r1", "R1")

    added = await provider.library_add(radio)
    assert added is True

    # Duplicate returns False
    added_again = await provider.library_add(radio)
    assert added_again is False

    removed = await provider.library_remove("live:r1", MediaType.RADIO)
    assert removed is True

    removed_again = await provider.library_remove("live:r1", MediaType.RADIO)
    assert removed_again is False


async def test_library_add_remove_podcast(provider: NhkRadioProvider) -> None:
    """Add and remove podcast items from library."""
    podcast = _podcast("series:F684/01", "テストシリーズ")

    added = await provider.library_add(podcast)
    assert added is True

    added_again = await provider.library_add(podcast)
    assert added_again is False

    removed = await provider.library_remove("series:F684/01", MediaType.PODCAST)
    assert removed is True

    removed_again = await provider.library_remove("series:F684/01", MediaType.PODCAST)
    assert removed_again is False


async def test_library_get_radios(provider: NhkRadioProvider) -> None:
    """Get library radios returns only live items."""
    radio_live = _radio("live:r1", "R1")
    await provider.library_add(radio_live)

    radios = [r async for r in provider.get_library_radios()]
    assert len(radios) == 1
    assert radios[0].item_id == "live:r1"


async def test_library_get_podcasts(provider: NhkRadioProvider) -> None:
    """Get library podcasts returns saved podcast items."""
    podcast = _podcast("series:F684/01", "テストシリーズ")
    await provider.library_add(podcast)

    podcasts = [p async for p in provider.get_library_podcasts()]
    assert len(podcasts) == 1
    assert podcasts[0].item_id == "series:F684/01"


# --- Radio Parsing ---


async def test_parse_radio_no_thumbnail(
    provider: NhkRadioProvider, mock_nhk_client: AsyncMock
) -> None:
    """Radio parsing works even without thumbnail."""
    from tests.conftest import _make_live_info, _make_live_program
    from nhk_radio import LiveInfo

    # Override with no-thumbnail live info
    info = _make_live_info()
    no_thumb_program = _make_live_program(thumbnail_url=None)

    info_no_thumb = LiveInfo(
        channel=info.channel,
        area=info.area,
        previous=None,
        present=no_thumb_program,
        following=None,
    )
    mock_nhk_client.get_live_programs.return_value = {"r1": info_no_thumb}

    result = await provider.browse(f"{DOMAIN}://live")
    assert len(result) == 1
    radio = result[0]
    assert isinstance(radio, Radio)
    # Even without a program thumbnail, channel logo should be used as fallback
    assert radio.metadata.images is not None
    assert len(radio.metadata.images) == 1
    assert radio.metadata.images[0].path.startswith("data:image/svg+xml;base64,")


# --- Config ---


async def test_get_config_entries(provider: NhkRadioProvider) -> None:
    """get_config_entries returns valid ConfigEntry objects."""
    from music_assistant_models.config_entries import ConfigEntry, ConfigEntryType

    entries = await provider.get_config_entries()
    assert len(entries) == 3

    area_entry = entries[0]
    assert isinstance(area_entry, ConfigEntry)
    assert area_entry.key == "area"
    assert area_entry.type == ConfigEntryType.STRING
    assert area_entry.default_value == "tokyo"
    assert len(area_entry.options) == 8

    stored_radios_entry = entries[1]
    assert isinstance(stored_radios_entry, ConfigEntry)
    assert stored_radios_entry.hidden is True

    stored_podcasts_entry = entries[2]
    assert isinstance(stored_podcasts_entry, ConfigEntry)
    assert stored_podcasts_entry.hidden is True
    assert stored_podcasts_entry.key == "stored_podcasts"


# --- Recommendations ---


async def test_recommendation_rows(
    provider: NhkRadioProvider, mock_nhk_client: AsyncMock
) -> None:
    """The row listing is a single static row without items or API calls."""
    result = await provider.get_recommendations()
    assert len(result) == 1
    assert isinstance(result[0], RecommendationFolder)
    assert result[0].name == "NHK Radio"
    assert result[0].item_id == "recommendations"
    assert len(result[0].items) == 0
    mock_nhk_client.get_live_programs.assert_not_awaited()


async def test_recommendation_items_unknown_row(
    provider: NhkRadioProvider,
) -> None:
    """An unknown row id yields no items."""
    assert len(await provider.get_recommendation_items("unknown")) == 0


async def test_recommendations_includes_live_channels(
    provider: NhkRadioProvider,
) -> None:
    """Recommendations include live channels even without favorites."""
    items = await provider.get_recommendation_items("recommendations")
    radios = [item for item in items if isinstance(item, Radio)]
    assert len(radios) == 3
    assert {r.item_id for r in radios} == {"live:r1", "live:r2", "live:fm"}


async def test_recommendations_with_favorites(
    provider: NhkRadioProvider,
) -> None:
    """Recommendations include favorite series latest episodes."""
    podcast = _podcast("series:F684/01", "テストシリーズ")
    await provider.library_add(podcast)

    items = await provider.get_recommendation_items("recommendations")
    radios = [item for item in items if isinstance(item, Radio)]
    episodes = [item for item in items if isinstance(item, PodcastEpisode)]
    assert len(radios) == 3
    assert len(episodes) == 1
    assert episodes[0].item_id == "od:F684/01/ep001"
    assert episodes[0].name == "テストシリーズ"  # uses series title, not episode title


async def test_recommendations_favorite_error(
    provider: NhkRadioProvider, mock_nhk_client: AsyncMock
) -> None:
    """Failed favorite lookups are skipped gracefully."""
    podcast = _podcast("series:F684/01", "テストシリーズ")
    await provider.library_add(podcast)

    mock_nhk_client.get_ondemand_programs.side_effect = ValueError("not found")

    items = await provider.get_recommendation_items("recommendations")
    # Only live channels, no episodes
    episodes = [item for item in items if isinstance(item, PodcastEpisode)]
    assert len(episodes) == 0


# --- Config (Music Assistant 2.10) ---


async def test_config_entries_parse_stored_values() -> None:
    """Stored values are read back through the instance's config entries.

    MA 2.10 resolves the entries via the provider instance's
    ``get_config_entries()`` and parses the stored raw config against them;
    only declared keys become values.
    """
    from types import SimpleNamespace

    from music_assistant_models.config_entries import ProviderConfig

    from nhk_radio_ma.const import CONF_AREA

    raw_conf = {
        "type": "music",
        "domain": DOMAIN,
        "instance_id": DOMAIN,
        "values": {
            CONF_AREA: "nagoya",
            CONF_STORED_RADIOS: ["live:r1"],
            CONF_STORED_PODCASTS: ["series:F684/01"],
        },
    }
    p = NhkRadioProvider(
        SimpleNamespace(),
        SimpleNamespace(domain=DOMAIN),
        SimpleNamespace(instance_id=DOMAIN),
        set(),
    )
    entries = await p.get_config_entries()
    config = ProviderConfig.parse(entries, raw_conf)

    assert config.get_value(CONF_AREA) == "nagoya"
    assert config.get_value(CONF_STORED_RADIOS) == ["live:r1"]
    assert config.get_value(CONF_STORED_PODCASTS) == ["series:F684/01"]
