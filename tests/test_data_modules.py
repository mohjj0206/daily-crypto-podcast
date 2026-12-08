"""Regression tests for the focused data modules."""

import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import market_data

from data.dca import (
    dca_usd_view,
    latest_close_on_or_before,
    scheduled_dca_dates,
)
from data.indicators import (
    calc_rsi,
    calc_sma,
    calculate_rsi_series,
    calculate_sma_series,
    find_rsi_oversold_events,
)
from data.news import (
    _rss_embedded_full_text,
    _extract_structured_article_text,
    _extract_meta_descriptions,
    _fetch_one_rss_source,
    _load_rss_source_configs,
    enrich_top_news_with_full_text,
    prioritize_content_rich_news,
    fetch_rss_news,
    cluster_news_events,
    filter_recent_entries,
    is_core_crypto_news,
    is_pure_ai_news,
    published_datetime,
    rss_content_length,
)
from data.onchain import (
    fetch_blockchain_chart_metrics,
    format_oversold_report,
    format_stablecoin_market_cap_report,
)
from data.custom_sources import (
    _record_source_result,
    _source_is_cooling_down,
)
from data.prices import (
    parse_source_datetime,
    validate_market_quote,
    validate_market_series,
)


class NewsModuleTests(unittest.TestCase):
    def test_full_text_prefers_content_encoded_from_rss(self):
        article = " ".join(["Bitcoin network activity and institutional demand details."] * 8)
        entry = {"content": [{"type": "html", "value": "<p>" + article + "</p>"}]}
        self.assertGreaterEqual(len(_rss_embedded_full_text(entry)), 150)

    def test_rss_content_length_uses_real_summary_or_full_text(self):
        self.assertGreaterEqual(
            rss_content_length({"summary": "Bitcoin on-chain demand and institutional activity changed materially today."}),
            60,
        )
        self.assertEqual(rss_content_length({"title": "Bitcoin update"}), 0)

    def test_json_ld_article_body_is_extracted_as_source_text(self):
        body = " ".join(["Bitcoin ETF flows and exchange activity are changing materially."] * 5)
        page = (
            '<script type="application/ld+json">'
            + __import__("json").dumps({
                "@type": "NewsArticle",
                "headline": "Bitcoin flows",
                "articleBody": body,
            })
            + "</script>"
        )
        self.assertGreaterEqual(len(_extract_structured_article_text(page)), 120)

    def test_open_graph_description_is_available_as_fallback(self):
        description = "Bitcoin market structure and institutional demand " * 5
        page = '<meta property="og:description" content="' + description + '">'
        self.assertGreaterEqual(len(_extract_meta_descriptions(page)), 120)

    @patch("data.news._fetch_news_full_text")
    def test_enrichment_fetches_full_text_even_when_rss_summary_is_long(self, fetch_text):
        fresh = datetime.now(timezone.utc)
        published = time.gmtime((fresh - timedelta(hours=1)).timestamp())
        entries = [
            (fresh - timedelta(minutes=index), {
                "title": f"Bitcoin news candidate {index}",
                "summary": "Short summary",
                "link": f"https://example.com/{index}",
                "published_parsed": published,
            })
            for index in range(5)
        ]
        entries[0][1]["summary"] = "Bitcoin institutional flows and market demand " * 5
        fetch_text.side_effect = [
            "Substantive Bitcoin market analysis and on-chain details " * 5,
            "Substantive Bitcoin ETF and exchange flow report " * 5,
            "Substantive Bitcoin network activity and liquidity report " * 5,
            "Substantive Bitcoin derivatives and market structure report " * 5,
            "",
        ]

        enriched = enrich_top_news_with_full_text(entries, max_articles=5, max_workers=3)
        prioritized = prioritize_content_rich_news(enriched, min_chars=120)
        substantive = [
            item for item in prioritized
            if rss_content_length(item[1]) >= 120
        ]
        self.assertEqual(fetch_text.call_count, 5)
        self.assertGreaterEqual(sum(
            1 for item in prioritized[:4] if rss_content_length(item[1]) >= 120
        ), 3)
        self.assertEqual(len(substantive), 4)
        self.assertEqual(prioritized[0][1]["title"], "Bitcoin news candidate 0")

    def test_syndicated_headlines_are_clustered_and_sources_retained(self):
        now = datetime.now(timezone.utc)
        entries = [
            (now - timedelta(minutes=5), {
                "title": "SEC approves spot XRP ETF after review",
                "summary": "Short first report.",
                "source_name": "Publisher A",
                "link": "https://a.example/xrp-etf",
            }),
            (now - timedelta(minutes=2), {
                "title": "SEC approval clears path for XRP ETF",
                "summary": "A much more detailed second report on the approval process and market structure. " * 4,
                "source_name": "Publisher B",
                "link": "https://b.example/xrp-fund",
            }),
            (now - timedelta(minutes=1), {
                "title": "Bitcoin miners adjust treasury holdings",
                "summary": "A separate Bitcoin mining story.",
                "source_name": "Publisher C",
                "link": "https://c.example/miners",
            }),
        ]

        clustered = cluster_news_events(entries)

        self.assertEqual(len(clustered), 2)
        xrp_event = next(entry for _, entry in clustered if "XRP" in entry["title"])
        self.assertEqual(xrp_event["event_source_count"], 2)
        self.assertEqual(set(xrp_event["event_sources"]), {"Publisher A", "Publisher B"})
        self.assertEqual(xrp_event["event_cluster_size"], 2)
        self.assertEqual(len(xrp_event["event_links"]), 2)
        self.assertIn("SEC approval", xrp_event["title"])

    def test_published_datetime_accepts_atom_updated_timestamp(self):
        now = datetime.now(timezone.utc)
        entry = {"updated_parsed": time.gmtime(now.timestamp())}
        self.assertIsNotNone(published_datetime(entry, ZoneInfo("Asia/Taipei")))

    def test_rss_config_includes_previous_research_sources(self):
        sources = _load_rss_source_configs()
        ids = {source["id"] for source in sources}
        self.assertIn("blocktempo", ids)
        self.assertIn("coinmetrics", ids)
        self.assertIn("glassnode", ids)
        self.assertIn("abmedia", ids)
        self.assertIn("bitcoin-optech", ids)
        self.assertNotIn("messari", ids)

    @patch("data.news.feedparser.parse")
    @patch("data.news.fetch_bytes", return_value=b"<rss/>")
    def test_malformed_feed_keeps_recoverable_entries(self, fetch_bytes_mock, parse_mock):
        entry = {"title": "Bitcoin market update"}
        parse_mock.return_value = SimpleNamespace(
            entries=[entry], bozo=True, bozo_exception="mismatched tag"
        )
        source = {"id": "broken-but-recoverable", "url": "https://example.com/rss"}
        _, entries, error = _fetch_one_rss_source(source)
        self.assertIsNone(error)
        self.assertEqual(entries, [entry])

    @patch("data.news._load_rss_source_configs")
    @patch("data.news._fetch_one_rss_source")
    def test_main_news_collection_requires_fresh_stories_from_three_publishers(self, fetch_one, load_sources):
        now = datetime.now(timezone.utc)
        published = time.gmtime((now - timedelta(hours=1)).timestamp())
        sources = [
            {"id": f"source-{number}", "name": f"Source {number}", "url": f"https://{number}.example/rss"}
            for number in range(3)
        ]
        load_sources.return_value = sources
        batches = []
        for source_number in range(3):
            batches.append([
                {
                    "title": [
                        "Bitcoin ETF institutional inflows report",
                        "Ethereum staking withdrawal queue grows",
                        "Solana validator network outage update",
                        "XRP payment corridor volume expands",
                        "Cardano governance proposal vote opens",
                        "Dogecoin exchange reserve shift reported",
                    ][source_number * 2 + item_number],
                    "summary": "Crypto protocol activity and institutional market details show a measurable change.",
                    "link": f"https://{source_number}.example/story-{item_number}",
                    "published_parsed": published,
                }
                for item_number in range(2)
            ])
        fetch_one.side_effect = [
            (sources[index], batches[index], None) for index in range(3)
        ]

        result = fetch_rss_news(ZoneInfo("Asia/Taipei"))

        self.assertEqual(len(result), 6)
        self.assertEqual(len({item[1]["source_name"] for item in result}), 3)
        self.assertEqual(fetch_one.call_count, 3)

    @patch("data.news._load_rss_source_configs")
    @patch("data.news._fetch_one_rss_source")
    def test_main_news_collection_fails_closed_when_no_rss_content(self, fetch_one, load_sources):
        sources = [
            {"id": "dead-a", "name": "Dead A", "url": "https://a.example/rss"},
            {"id": "dead-b", "name": "Dead B", "url": "https://b.example/rss"},
        ]
        load_sources.return_value = sources
        fetch_one.side_effect = [
            (sources[0], [], "HTTP 403"),
            (sources[1], [], "timeout"),
        ]
        with self.assertRaisesRegex(RuntimeError, "停止製片與上傳"):
            fetch_rss_news(ZoneInfo("Asia/Taipei"))

    def test_crypto_news_is_recognized(self):
        entry = {
            "title": "Bitcoin ETF sees renewed institutional inflows",
            "summary": "Bitcoin demand rises as funds report fresh inflows.",
        }
        self.assertTrue(is_core_crypto_news(entry))
        self.assertFalse(is_pure_ai_news(entry))

    def test_pure_ai_news_is_excluded(self):
        entry = {
            "title": "OpenAI announces a new language model",
            "summary": "The company introduced new model capabilities.",
        }
        self.assertTrue(is_pure_ai_news(entry))
        self.assertFalse(is_core_crypto_news(entry))

    def test_freshness_window_can_be_adjusted_by_workflow_rule(self):
        now = datetime.now(timezone.utc)
        two_days_old = {
            "title": "Bitcoin market update",
            "summary": "Bitcoin and crypto market structure changed.",
            "published_parsed": time.gmtime((now - timedelta(hours=48)).timestamp()),
        }
        with patch.dict("os.environ", {"DAILY_RSS_FRESHNESS_HOURS": "72"}):
            accepted, discarded = filter_recent_entries(
                [[two_days_old]], now, ZoneInfo("Asia/Taipei")
            )
        self.assertEqual(len(accepted), 1)
        self.assertEqual(discarded["stale"], 0)

    def test_freshness_filter_rejects_stale_and_future_entries(self):
        now = datetime.now(timezone.utc)
        recent = {
            "title": "Bitcoin market update",
            "summary": "Bitcoin trades as crypto markets react.",
            "published_parsed": time.gmtime((now - timedelta(hours=2)).timestamp()),
        }
        stale = {
            "title": "Ethereum market update",
            "summary": "Ethereum and crypto markets.",
            "published_parsed": time.gmtime((now - timedelta(hours=48)).timestamp()),
        }
        future = {
            "title": "Solana market update",
            "summary": "Solana and crypto markets.",
            "published_parsed": time.gmtime((now + timedelta(hours=1)).timestamp()),
        }

        accepted, discarded = filter_recent_entries(
            [[recent, stale, future]], now, ZoneInfo("Asia/Taipei")
        )

        self.assertEqual(len(accepted), 1)
        self.assertEqual(accepted[0][1]["title"], recent["title"])
        self.assertEqual(discarded["stale"], 1)
        self.assertEqual(discarded["future"], 1)



class IndicatorModuleTests(unittest.TestCase):
    def test_simple_moving_average_and_rsi(self):
        self.assertEqual(calc_sma([10, 20, 30], 2), "25")
        self.assertEqual(calc_rsi([1, 2, 3, 4], 3), "50.00")

    def test_series_calculations_preserve_warmup(self):
        closes = [1, 2, 3, 2, 4, 5]
        sma = calculate_sma_series(closes, 3)
        rsi = calculate_rsi_series(closes, 3)
        self.assertEqual(sma[:2], [None, None])
        self.assertAlmostEqual(sma[2], 2.0)
        self.assertIsNone(rsi[2])
        self.assertIsNotNone(rsi[3])

    def test_oversold_events_are_grouped(self):
        history = [{"date": date(2026, 1, day)} for day in (1, 2, 3, 4, 5)]
        values = [None, 25.0, 20.0, 35.0, 28.0]
        events = find_rsi_oversold_events(
            history, values, date(2026, 1, 5), threshold=30
        )
        self.assertEqual(len(events), 2)
        self.assertEqual(events[0]["low_rsi"], 20.0)



class DcaModuleTests(unittest.TestCase):
    def test_schedule_generates_only_monthly_25th(self):
        dates = scheduled_dca_dates(date(2026, 1, 20), date(2026, 3, 26))
        self.assertEqual(
            dates,
            [date(2026, 1, 25), date(2026, 2, 25), date(2026, 3, 25)],
        )

    def test_latest_close_respects_maximum_age(self):
        closes = {
            date(2026, 1, 20): 32.0,
            date(2026, 1, 24): 32.5,
        }
        self.assertEqual(
            latest_close_on_or_before(closes, date(2026, 1, 25)),
            32.5,
        )
        self.assertIsNone(
            latest_close_on_or_before(
                {date(2026, 1, 1): 32.0}, date(2026, 1, 25), max_age_days=7
            )
        )

    def test_usd_view_uses_latest_position_and_current_price(self):
        portfolio = {
            "records": [
                {
                    "date": "2026-01-25",
                    "usd_invested": 100.0,
                    "btc_bought": 0.002,
                    "btc_price_usd": 50000,
                    "twd_invested": 10000,
                    "twd_rate": 32.0,
                },
                {
                    "date": "2026-02-25",
                    "usd_invested": 100.0,
                    "btc_bought": 0.0025,
                    "btc_price_usd": 40000,
                    "twd_invested": 10000,
                    "twd_rate": 32.0,
                },
            ]
        }
        result = dca_usd_view(portfolio, 45000)
        self.assertEqual(result["total_invested"], 200.0)
        self.assertEqual(result["current_value"], 202.5)
        self.assertEqual(result["total_btc"], "0.00450000")
        self.assertEqual(result["roi_pct"], 1.25)
        self.assertEqual(result["latest_date"], "2026-02-25")



class OnchainModuleTests(unittest.TestCase):
    def test_oversold_report_explains_indicator_limit(self):
        report = format_oversold_report(
            [{"start_date": "2026-01-01", "low_date": "2026-01-02", "low_rsi": 21.5}],
            [None, 28.0, 31.0],
        )
        self.assertIn("目前未低於30", report)
        self.assertIn("不代表價格已見底", report)

    def test_stablecoin_report_omits_missing_windows(self):
        report = format_stablecoin_market_cap_report({
            7: {
                "start_date": date(2026, 1, 1),
                "end_date": date(2026, 1, 8),
                "change_amount": 1_000_000,
                "change_pct": 0.5,
            },
            30: None,
        })
        self.assertIn("近7日增加", report)
        self.assertNotIn("近30日", report)



class PriceModuleTests(unittest.TestCase):
    @patch("market_data.fetch_dca_data", side_effect=RuntimeError("Yahoo FX HTTP 403"))
    def test_optional_dca_failure_does_not_escape_to_daily_pipeline(self, fetch_dca):
        now_tw = datetime(2026, 12, 4, 8, 0, tzinfo=ZoneInfo("Asia/Taipei"))

        result = market_data.fetch_optional_dca_data(50000, now_tw)

        self.assertEqual(result, {})
        fetch_dca.assert_called_once_with(50000, now_tw)

    @patch("market_data.fetch_dca_data")
    def test_optional_dca_returns_valid_snapshot_unchanged(self, fetch_dca):
        now_tw = datetime(2026, 12, 4, 8, 0, tzinfo=ZoneInfo("Asia/Taipei"))
        snapshot = {"portfolio": {"records": [{"date": "2026-12-04"}]}, "usd_view": {"total_btc": "1"}}
        fetch_dca.return_value = snapshot

        result = market_data.fetch_optional_dca_data(50000, now_tw)

        self.assertIs(result, snapshot)

    @patch("market_data.fetch_dca_data")
    def test_optional_dca_rejects_incomplete_snapshot_without_aborting(self, fetch_dca):
        now_tw = datetime(2026, 12, 4, 8, 0, tzinfo=ZoneInfo("Asia/Taipei"))
        fetch_dca.return_value = {"portfolio": {"records": []}}

        self.assertEqual(market_data.fetch_optional_dca_data(50000, now_tw), {})

    def test_yahoo_daily_close_query_builds_utc_period_and_returns_exchange_dates(self):
        from data.prices import fetch_yahoo_daily_closes

        start = date(2026, 12, 1)
        end = date(2026, 12, 2)
        timestamp = int(datetime(2026, 12, 1, tzinfo=timezone.utc).timestamp())
        payload = {"chart": {"result": [{
            "meta": {"exchangeTimezoneName": "UTC"},
            "timestamp": [timestamp],
            "indicators": {"quote": [{"close": [91234.5]}]},
        }]}}
        with patch("data.prices.fetch_json", return_value=payload) as fetch:
            result = fetch_yahoo_daily_closes("USDTWD=X", start, end)

        self.assertEqual(result, {start: 91234.5})
        query_url = fetch.call_args.args[0]
        expected_start = int(datetime(2026, 12, 1, tzinfo=timezone.utc).timestamp())
        expected_end = int(datetime(2026, 12, 3, tzinfo=timezone.utc).timestamp())
        self.assertIn(f"period1={expected_start}", query_url)
        self.assertIn(f"period2={expected_end}", query_url)
        self.assertIn("interval=1d", query_url)
        self.assertEqual(fetch.call_args.kwargs["timeout"], 30)

    def test_source_datetime_normalizes_to_utc(self):
        parsed = parse_source_datetime("2026-01-01T08:00:00+08:00")
        self.assertEqual(parsed.isoformat(), "2026-01-01T00:00:00+00:00")

    def test_market_quote_rejects_invalid_values(self):
        now = datetime.now(timezone.utc)
        with self.assertRaises(ValueError):
            validate_market_quote(0, 1.0, now, "BTC", "unit-test")
        result = validate_market_quote(50000, 1.5, now, "BTC", "unit-test")
        self.assertEqual(result, (50000, 1.5))

    def test_market_series_checks_minimum_history(self):
        now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
        candles = [[now_ms + i * 60000, None, None, None, 100 + i] for i in range(5)]
        closes = validate_market_series(candles, "1d", 5, "unit-test")
        self.assertEqual(closes, [100, 101, 102, 103, 104])
        with self.assertRaises(ValueError):
            validate_market_series(candles[:2], "1d", 5, "unit-test")




from data.special_topic import (
    SUPPORTED_COINS,
    calc_rsi as calc_special_rsi,
    calc_sma as calc_special_sma,
    coin_alias_matches,
    coin_match_score,
    deduplicate_articles,
    entry_timestamp,
)


class SpecialTopicHelperTests(unittest.TestCase):
    def test_supported_coin_tickers_match_whole_tokens(self):
        self.assertTrue(coin_alias_matches("BTC ETF inflows", "BTC"))
        self.assertFalse(coin_alias_matches("BTCO ETF inflows", "BTC"))
        self.assertTrue(coin_alias_matches("以太坊升級", "以太坊"))

    def test_title_mentions_have_higher_weight_than_summary(self):
        title_only = {"title": "Bitcoin ETF update", "summary": ""}
        summary_only = {"title": "", "summary": "Bitcoin ETF update"}
        self.assertGreater(
            coin_match_score(title_only, "BTC"),
            coin_match_score(summary_only, "BTC"),
        )
        self.assertEqual(len(SUPPORTED_COINS), 6)

    def test_article_deduplication_keeps_newest_url_entry(self):
        articles = [
            {"title": "Older headline", "link": "https://example.com/a", "published": 1},
            {"title": "Newer headline", "link": "https://example.com/a", "published": 2},
            {"title": "No URL", "link": "", "published": 3},
            {"title": "no url", "link": "", "published": 2},
        ]
        unique = deduplicate_articles(articles)
        self.assertEqual(len(unique), 2)
        self.assertEqual(unique[0]["title"], "No URL")
        self.assertEqual(unique[1]["title"], "Newer headline")

    def test_rss_timestamp_and_simple_indicators(self):
        stamp = time.gmtime(1_700_000_000)
        self.assertEqual(entry_timestamp({"published_parsed": stamp}), 1_700_000_000)
        self.assertEqual(entry_timestamp({}), 0)
        self.assertEqual(calc_special_sma([10, 20, 30], 2), 25)
        self.assertIsNone(calc_special_sma([10], 2))
        self.assertEqual(calc_special_rsi([1, 2, 3, 4], 3), 100.0)
        self.assertEqual(calc_special_rsi([4, 4, 4, 4], 3), 50.0)
        self.assertIsNone(calc_special_rsi([1, 2, 3], 3))





class ExternalSourceResilienceTests(unittest.TestCase):
    @patch("data.onchain.fetch_json")
    def test_blockchain_chart_endpoint_disables_generic_cache_busting(self, fetch_json_mock):
        now = datetime.now(timezone.utc).date()
        values = [
            {
                "x": int(datetime.combine(now - timedelta(days=offset), datetime.min.time(), timezone.utc).timestamp()),
                "y": 100.0 + offset,
            }
            for offset in range(69, -1, -1)
        ]
        fetch_json_mock.return_value = {"values": values}

        result = fetch_blockchain_chart_metrics("n-transactions", "鏈上交易筆數")

        self.assertIsNotNone(result)
        self.assertIsNone(fetch_json_mock.call_args.kwargs["cache_bust_param"])
        self.assertIn("timespan=70days&format=json", fetch_json_mock.call_args.args[0])

    def test_http_403_source_failure_enters_a_bounded_cooldown(self):
        now = datetime(2026, 12, 8, 8, 0, tzinfo=timezone.utc)
        health = {}
        _record_source_result(
            health, "blocked-provider", status=403,
            error="HTTP Error 403: Forbidden", now=now,
        )
        with patch("data.custom_sources._load_source_health", return_value=health):
            self.assertTrue(_source_is_cooling_down("blocked-provider", now))
            self.assertFalse(_source_is_cooling_down(
                "blocked-provider", now + timedelta(hours=25)
            ))
        self.assertEqual(health["blocked-provider"]["last_status"], 403)
        self.assertEqual(health["blocked-provider"]["consecutive_failures"], 1)

    def test_successful_source_result_clears_previous_cooldown(self):
        now = datetime(2026, 12, 8, 8, 0, tzinfo=timezone.utc)
        health = {
            "research-feed": {
                "consecutive_failures": 3,
                "cooldown_until": (now + timedelta(hours=12)).isoformat(),
            }
        }
        _record_source_result(health, "research-feed", status=200, now=now)
        self.assertEqual(health["research-feed"]["consecutive_failures"], 0)
        self.assertIsNone(health["research-feed"]["cooldown_until"])
        self.assertIsNone(health["research-feed"]["last_error"])


if __name__ == "__main__":
    unittest.main()
