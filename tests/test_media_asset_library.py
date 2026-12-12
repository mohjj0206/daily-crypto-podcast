import os
import tempfile
import unittest
from unittest.mock import patch

import media_asset_library


class MediaAssetLibraryTests(unittest.TestCase):
    def setUp(self):
        from media import broll_budget
        broll_budget.reset_episode_budget()
        self.temp = tempfile.TemporaryDirectory()
        root = self.temp.name
        self.root = root
        self.files = os.path.join(root, "files")
        self.catalog = os.path.join(root, "catalog")
        self.patches = [
            patch.object(media_asset_library, "ROOT", root),
            patch.object(media_asset_library, "FILES", self.files),
            patch.object(media_asset_library, "CATALOG", self.catalog),
        ]
        for item in self.patches:
            item.start()

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.temp.cleanup()

    def test_catalog_json_is_loaded_once_for_repeated_searches(self):
        self._register("one.mp4")
        media_asset_library._invalidate_catalog_cache()
        original = os.listdir
        with patch("media_asset_library.os.listdir", wraps=original) as listdir:
            first = media_asset_library.find_assets("bitcoin exchange", media_type="video")
            second = media_asset_library.find_assets("bitcoin exchange", media_type="video")
        self.assertEqual(len(first), 1)
        self.assertEqual(len(second), 1)
        self.assertEqual(listdir.call_count, 1)

    def test_catalog_cache_is_updated_when_a_new_asset_is_registered(self):
        self._register("one.mp4")
        self.assertEqual(len(media_asset_library.find_assets("bitcoin exchange")), 1)
        media_asset_library.register_asset_file(
            self._video("ethereum.mp4", b"unique-ethereum-bytes"),
            media_type="video", provider="Pixabay",
            source_id="pixabay:ethereum:horizontal",
            title="Ethereum staking validator",
            search_query="ethereum staking",
            tags="ethereum staking validator",
            orientation="horizontal", duration_seconds=4,
            license_name="Pixabay Content License",
            license_url="https://pixabay.com/service/license/",
            license_status="commercial_allowed_with_restrictions",
            attribution_required=False, auto_reuse=True,
        )
        matches = media_asset_library.find_assets("ethereum staking", media_type="video")
        self.assertEqual(len(matches), 1)
        self.assertIn("ethereum", matches[0]["title"].lower())

    def test_catalog_cache_is_updated_when_assets_are_pruned(self):
        self._register("one.mp4")
        self.assertEqual(len(media_asset_library.find_assets("bitcoin exchange")), 1)
        self.assertEqual(media_asset_library.prune_library(max_bytes=0), 1)
        self.assertEqual(media_asset_library.find_assets("bitcoin exchange"), [])

    def test_prune_skips_assets_used_within_the_last_hour(self):
        # run 48898128167：製片中途的 B-roll 下載觸發容量管理，清掉了本輪
        # 稍後還要用的素材。60 分鐘內剛被挑用過的紀錄不列入清檔候選。
        record = self._register("one.mp4")
        media_asset_library.mark_asset_used(record)
        self.assertEqual(media_asset_library.prune_library(max_bytes=0), 0)
        self.assertEqual(len(media_asset_library.find_assets("bitcoin exchange")), 1)

    def test_prune_still_evicts_long_unused_assets(self):
        record = self._register("one.mp4")
        # 未被挑用過（last_used_at 為空）且 first_saved_at 是現在，仍屬
        # 可清檔；把 first_saved_at 改成兩天前，確認會被清掉。
        import datetime as _dt
        old = (_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(days=2)).isoformat(timespec="seconds")
        record["last_used_at"] = ""
        record["first_saved_at"] = old
        media_asset_library._write_record(record)
        self.assertEqual(media_asset_library.prune_library(max_bytes=0), 1)
        self.assertEqual(media_asset_library.find_assets("bitcoin exchange"), [])

    def _video(self, name, content=b"test-video"):
        path = os.path.join(self.root, name)
        with open(path, "wb") as handle:
            handle.write(content)
        return path

    def _register(self, name, query="bitcoin exchange", source_id="pixabay:123:horizontal", license_status="commercial_allowed_with_restrictions"):
        return media_asset_library.register_asset_file(
            self._video(name),
            media_type="video",
            provider="Pixabay",
            source_id=source_id,
            title="Bitcoin exchange trading",
            creator="creator",
            source_url="https://pixabay.com/videos/example/",
            search_query=query,
            tags="bitcoin cryptocurrency exchange trading",
            orientation="horizontal",
            duration_seconds=4,
            license_name="Pixabay Content License",
            license_url="https://pixabay.com/service/license/",
            license_status=license_status,
            attribution_required=False,
            auto_reuse=license_status != "review_required",
        )

    def test_saves_binary_and_provenance_metadata(self):
        record = self._register("one.mp4")
        self.assertTrue(os.path.isfile(os.path.join(self.root, record["relative_path"])))
        self.assertEqual(record["provider"], "Pixabay")
        self.assertEqual(record["license_status"], "commercial_allowed_with_restrictions")
        self.assertEqual(record["duration_seconds"], 4)

    def test_reuses_keyword_match_without_network(self):
        self._register("one.mp4")
        matches = media_asset_library.pick_assets(
            "bitcoin exchange", media_type="video", orientation="horizontal"
        )
        self.assertEqual(len(matches), 1)
        self.assertTrue(os.path.isfile(matches[0]["path"]))
        self.assertGreaterEqual(matches[0]["match_score"], 0.45)

    def test_restricted_assets_are_not_auto_reused(self):
        self._register("logo.png", query="bitcoin logo", source_id="coingecko:btc", license_status="review_required")
        matches = media_asset_library.find_assets("bitcoin logo", media_type="video")
        self.assertEqual(matches, [])

    def test_existing_source_adds_new_keyword_association_without_duplicate(self):
        first = self._register("one.mp4", query="bitcoin exchange")
        second = media_asset_library.register_asset_file(
            self._video("two.mp4", b"different-bytes"),
            media_type="video",
            provider="Pixabay",
            source_id="pixabay:123:horizontal",
            title="Bitcoin exchange trading",
            search_query="bitcoin trading desk",
            tags="bitcoin trading",
            orientation="horizontal",
            license_name="Pixabay Content License",
            license_url="https://pixabay.com/service/license/",
            license_status="commercial_allowed_with_restrictions",
            auto_reuse=True,
        )
        self.assertEqual(first["asset_key"], second["asset_key"])
        self.assertIn("desk", second["keywords"])
        self.assertEqual(len(media_asset_library._read_records()), 1)


    def test_visual_screening_is_persisted_and_reused_across_runs(self):
        path = self._video("bitcoin-image.jpg", b"image-bytes")
        record = media_asset_library.register_asset_file(
            path, media_type="image", provider="Pixabay",
            source_id="pixabay-image:photo:789", title="Bitcoin mining operation",
            search_query="bitcoin mining", tags="bitcoin mining hardware",
            orientation="horizontal", license_name="Pixabay Content License",
            license_url="https://pixabay.com/service/license/",
            license_status="commercial_allowed_with_restrictions",
            attribution_required=False, auto_reuse=True,
        )
        evidence = {
            "available": True, "accepted": True, "score": 0.31,
            "model": "open_clip:ViT-B-32:laion2b_s34b_b79k",
        }
        media_asset_library.set_visual_screening(
            record, "bitcoin mining", evidence, evidence["model"],
        )
        with patch.dict(os.environ, {"PIXABAY_API_KEY": ""}):
            with patch(
                "media.broll_visual_relevance.score_image_relevance",
                side_effect=AssertionError("persisted visual evidence should be reused"),
            ):
                result = media_asset_library.fetch_pixabay_image(
                    "bitcoin mining", orientation="horizontal",
                )
        self.assertTrue(os.path.isfile(result))
        self.assertTrue(result.lower().endswith(".jpg"))

    def test_wikimedia_commons_photo_is_reused_by_shared_image_fallback(self):
        image_path = self._video("commons-brian-armstrong.jpg", b"commons-image-bytes")
        media_asset_library.register_asset_file(
            image_path, media_type="image", provider="Wikimedia Commons",
            source_id="commons:12345", title="Brian Armstrong speaking at technology conference",
            creator="Photographer", source_url="https://commons.wikimedia.org/wiki/File:Brian_Armstrong.jpg",
            search_query="Brian Armstrong Coinbase",
            tags="Brian Armstrong Coinbase speaking technology conference",
            orientation="horizontal", license_name="CC BY 4.0",
            license_url="https://creativecommons.org/licenses/by/4.0/",
            license_status="commercial_allowed_with_restrictions",
            attribution_required=True, auto_reuse=True,
        )
        with patch.dict(os.environ, {"PIXABAY_API_KEY": ""}):
            with patch("media.broll_visual_relevance.score_image_relevance",
                       return_value={"available": True, "accepted": True, "score": 0.42}):
                result = media_asset_library.fetch_pixabay_image(
                    "Brian Armstrong Coinbase", orientation="horizontal"
                )
        self.assertEqual(result, os.path.join(self.root, "files", os.path.basename(result)))
        self.assertTrue(os.path.isfile(result))
        record = next(item for item in media_asset_library._read_records()
                      if item.get("source_id") == "commons:12345")
        self.assertEqual(record["provider"], "Wikimedia Commons")
        self.assertEqual(record["license"], "CC BY 4.0")

    def test_pixabay_image_lookup_reuses_local_image_before_network(self):
        image_path = self._video("bitcoin.jpg", b"image-bytes")
        media_asset_library.register_asset_file(
            image_path, media_type="image", provider="Pixabay",
            source_id="pixabay-image:photo:456", title="Bitcoin exchange office",
            search_query="bitcoin exchange", tags="bitcoin exchange office trading",
            orientation="horizontal", license_name="Pixabay Content License",
            license_url="https://pixabay.com/service/license/",
            license_status="commercial_allowed_with_restrictions",
            attribution_required=False, auto_reuse=True,
        )
        with patch.dict(os.environ, {"PIXABAY_API_KEY": ""}):
            with patch("media.broll_visual_relevance.score_image_relevance",
                       return_value={"available": True, "accepted": True, "score": 0.31}):
                result = media_asset_library.fetch_pixabay_image(
                    "bitcoin exchange", orientation="horizontal"
                )
        self.assertIsNotNone(result)
        self.assertTrue(os.path.isfile(result))

    def test_sick_child_temperature_photo_is_vetoed_for_a_thermometer_scene(self):
        # MVRV Shorts：生病兒童量體溫照片（Pixabay 5186786）靠 temperature／
        # thermometer 兩詞命中，標籤卻是 disease／flu／medication／patient／
        # pharmacy。圖片路徑必須套用與影片路徑相同的醫療否決。
        image_path = self._video("sick-child.jpg", b"sick-child-bytes")
        media_asset_library.register_asset_file(
            image_path, media_type="image", provider="Pixabay",
            source_id="pixabay-image:photo:5186786",
            title="sick child temperature thermometer",
            search_query="thermometer gauge temperature measurement",
            tags="sick child, disease, flu, medication, patient, pharmacy, thermometer, temperature, fever, ill, boy, bed",
            orientation="vertical", license_name="Pixabay Content License",
            license_url="https://pixabay.com/service/license/",
            license_status="commercial_allowed_with_restrictions",
            attribution_required=False, auto_reuse=True,
        )
        with patch.dict(os.environ, {"PIXABAY_API_KEY": ""}):
            with patch("media.broll_visual_relevance.score_image_relevance",
                       return_value={"available": True, "accepted": True, "score": 0.42}):
                result = media_asset_library.fetch_pixabay_image(
                    "thermometer gauge temperature measurement", orientation="vertical"
                )
        self.assertIsNone(result)

    def test_thermometer_photo_is_not_vetoed_for_a_thermometer_scene(self):
        image_path = self._video("thermometer.jpg", b"thermometer-bytes")
        media_asset_library.register_asset_file(
            image_path, media_type="image", provider="Pixabay",
            source_id="pixabay-image:photo:6283757",
            title="thermometer temperature gauge measurement",
            search_query="thermometer gauge temperature measurement",
            tags="thermometer, temperature gauge, measurement, celsius, analog dial, instrument",
            orientation="vertical", license_name="Pixabay Content License",
            license_url="https://pixabay.com/service/license/",
            license_status="commercial_allowed_with_restrictions",
            attribution_required=False, auto_reuse=True,
        )
        with patch.dict(os.environ, {"PIXABAY_API_KEY": ""}):
            with patch("media.broll_visual_relevance.score_image_relevance",
                       return_value={"available": True, "accepted": True, "score": 0.42}):
                result = media_asset_library.fetch_pixabay_image(
                    "thermometer gauge temperature measurement", orientation="vertical"
                )
        self.assertIsNotNone(result)
        self.assertTrue(os.path.isfile(result))
    def test_cached_vector_and_illustration_assets_are_never_reused(self):
        for name, source_id in (
            ("vector.png", "pixabay-image:vector:999"),
            ("illustration.png", "pixabay-image:illustration:998"),
        ):
            path = self._video(name, b"image-bytes")
            media_asset_library.register_asset_file(
                path, media_type="image", provider="Pixabay",
                source_id=source_id, title="Bitcoin exchange illustration",
                search_query="bitcoin exchange", tags="bitcoin exchange",
                orientation="horizontal", license_name="Pixabay Content License",
                license_url="https://pixabay.com/service/license/",
                license_status="commercial_allowed_with_restrictions",
                attribution_required=False, auto_reuse=True,
            )
        with patch.dict(os.environ, {"PIXABAY_API_KEY": ""}):
            with patch("media.broll_visual_relevance.score_image_relevance",
                       return_value={"available": True, "accepted": True, "score": 0.99}):
                result = media_asset_library.fetch_pixabay_image(
                    "bitcoin exchange", orientation="horizontal"
                )
        self.assertIsNone(result)

    def test_pixabay_image_lookup_excludes_assets_already_used_in_episode(self):
        image_path = self._video("used-bitcoin.jpg", b"already-used-image")
        record = media_asset_library.register_asset_file(
            image_path, media_type="image", provider="Pixabay",
            source_id="pixabay-image:photo:used-456", title="Bitcoin exchange",
            search_query="bitcoin exchange", tags="bitcoin exchange office",
            orientation="horizontal", license_name="Pixabay Content License",
            license_url="https://pixabay.com/service/license/",
            license_status="commercial_allowed_with_restrictions",
            attribution_required=False, auto_reuse=True,
        )
        with patch.dict(os.environ, {"PIXABAY_API_KEY": ""}), patch(
            "media_asset_library.pick_assets", return_value=[]
        ) as pick:
            result = media_asset_library.fetch_pixabay_image(
                "bitcoin exchange", orientation="horizontal",
                exclude_keys={record["asset_key"]},
                exclude_source_ids={"pixabay-image:photo:used-456"},
            )
        self.assertIsNone(result)
        self.assertEqual(pick.call_args.kwargs["exclude_keys"], {record["asset_key"]})

    def test_pixabay_image_search_is_photo_only_even_when_legacy_types_are_requested(self):
        with patch.dict(os.environ, {"PIXABAY_API_KEY": "test-key"}):
            with patch("urllib.request.urlopen") as urlopen:
                response = urlopen.return_value.__enter__.return_value
                response.read.return_value = b'{"hits": []}'
                with patch("media_asset_library.random.randint", return_value=1):
                    media_asset_library.fetch_pixabay_image(
                        "bitcoin mining", image_types=("photo", "illustration", "vector")
                    )
        urls = [call.args[0].full_url for call in urlopen.call_args_list]
        self.assertTrue(any("image_type=photo" in url for url in urls))
        self.assertFalse(any("image_type=illustration" in url for url in urls))
        self.assertFalse(any("image_type=vector" in url for url in urls))

    def test_photo_fallback_has_reserved_budget_after_video_search_budget_is_exhausted(self):
        from media import broll_budget
        with patch.dict(os.environ, {"PIXABAY_API_KEY": "test-key"}):
            with patch.object(broll_budget, "exhausted",
                              side_effect=lambda name: name == "api_requests"):
                with patch.object(broll_budget, "reserve", return_value=(True, "", {})):
                    with patch("urllib.request.urlopen") as urlopen:
                        response = urlopen.return_value.__enter__.return_value
                        response.read.return_value = b'{"hits": []}'
                        media_asset_library.fetch_pixabay_image(
                            "bitcoin mining facility", cache_dir=self.root
                        )
        self.assertTrue(urlopen.called)


    def test_find_assets_many_matches_single_query_results_and_scans_catalog_once(self):
        self._register("one.mp4", query="bitcoin exchange")
        media_asset_library.register_asset_file(
            self._video("two.mp4", b"unique-ethereum-asset"),
            media_type="video", provider="Pixabay",
            source_id="pixabay:456:horizontal", title="Ethereum staking validator",
            search_query="ethereum staking",
            tags="ethereum staking validator proof of stake",
            orientation="horizontal", duration_seconds=4,
            license_name="Pixabay Content License",
            license_url="https://pixabay.com/service/license/",
            license_status="commercial_allowed_with_restrictions",
            attribution_required=False, auto_reuse=True,
        )
        original = media_asset_library._read_records
        with patch.object(media_asset_library, "_read_records", wraps=original) as reader:
            many = media_asset_library.find_assets_many(
                ["bitcoin exchange", "ethereum staking", "unknown phrase"],
                media_type="video", orientation="horizontal", limit=50,
            )
        self.assertEqual(reader.call_count, 1)
        self.assertEqual(
            [item["asset_key"] for item in many["bitcoin exchange"]],
            [item["asset_key"] for item in media_asset_library.find_assets(
                "bitcoin exchange", media_type="video", orientation="horizontal", limit=50,
            )],
        )
        self.assertEqual(len(many["ethereum staking"]), 1)
        self.assertEqual(many["unknown phrase"], [])

    def test_visual_screening_update_reads_only_the_target_catalog_record(self):
        record = self._register("one.mp4")
        evidence = {"available": True, "accepted": True, "score": 0.31}
        with patch.object(
            media_asset_library, "_read_records",
            side_effect=AssertionError("screening update must not scan the full catalog"),
        ):
            self.assertTrue(media_asset_library.set_visual_screening(
                record, "bitcoin exchange", evidence, "test-model",
            ))
        stored = media_asset_library.get_visual_screening(record, "bitcoin exchange", "test-model")
        self.assertEqual(stored["score"], 0.31)

    def test_episode_exclusion_allows_rotation(self):
        one = self._register("one.mp4", source_id="pixabay:1:horizontal")
        two = media_asset_library.register_asset_file(
            self._video("two.mp4", b"second-video"),
            media_type="video",
            provider="Pixabay",
            source_id="pixabay:2:horizontal",
            title="Bitcoin exchange trading",
            search_query="bitcoin exchange",
            tags="bitcoin cryptocurrency exchange trading",
            orientation="horizontal",
            license_name="Pixabay Content License",
            license_url="https://pixabay.com/service/license/",
            license_status="commercial_allowed_with_restrictions",
            auto_reuse=True,
        )
        matches = media_asset_library.pick_assets(
            "bitcoin exchange",
            media_type="video",
            orientation="horizontal",
            count=2,
            exclude_keys={one["asset_key"]},
        )
        self.assertEqual([item["asset_key"] for item in matches], [two["asset_key"]])


if __name__ == "__main__":
    unittest.main()
