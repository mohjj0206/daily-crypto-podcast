undefined

    def test_editorial_group_is_persisted_in_asset_metadata(self):
        record = media_asset_library.register_asset_file(
            self._video("grouped.mp4", b"grouped-video-bytes"),
            media_type="video", provider="Pixabay",
            source_id="pixabay:grouped:horizontal",
            title="Ethereum staking validator",
            search_query="ethereum staking", tags="ethereum staking validator",
            orientation="horizontal", duration_seconds=4,
            license_name="Pixabay Content License",
            license_url="https://pixabay.com/service/license/",
            license_status="commercial_allowed_with_restrictions",
            auto_reuse=True, editorial_group="Ethereum and DeFi",
        )
        self.assertEqual(record.get("editorial_group"), "Ethereum and DeFi")
