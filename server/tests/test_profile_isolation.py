import json
import tempfile
import unittest
from pathlib import Path

import server


class ProfileIsolationTests(unittest.TestCase):
    def test_three_profiles_keep_progress_and_settings_after_reload_and_switches(self):
        media = {("a" * 64): 11.0, ("b" * 64): 22.0, ("c" * 64): 33.0}
        profiles = [
            {"id": "1" * 32, "name": "Profile A", "avatar": "fox", "pin_salt": "1" * 32, "pin_hash": "2" * 64},
            {"id": "2" * 32, "name": "Profile B", "avatar": "panda", "pin_salt": "3" * 32, "pin_hash": "4" * 64},
            {"id": "3" * 32, "name": "Profile C", "avatar": "owl", "pin_salt": "5" * 32, "pin_hash": "6" * 64},
        ]
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as temp:
            store = Path(temp) / "profiles.json"
            for profile, (media_id, seconds), volume, mode in zip(profiles, media.items(), (.25, .6, .9), ("crop", "stretch", "fit")):
                server.apply_profile_preferences(profile, {
                    "progressItem": {"id": media_id, "seconds": seconds},
                    "currentId": media_id,
                    "settings": {"volume": volume, "fitMode": mode},
                }, valid_media_ids=media)
            store.write_text(json.dumps({"profiles": profiles}), encoding="utf-8")

            for _ in range(4):
                reloaded = server.normalize_profile_store(json.loads(store.read_text(encoding="utf-8")))["profiles"]
                self.assertEqual(len(reloaded), 3)
                for profile, media_id, seconds, volume, mode in zip(reloaded, media, media.values(), (.25, .6, .9), ("crop", "stretch", "fit")):
                    self.assertEqual(profile["progress"], {media_id: seconds})
                    self.assertEqual(set(profile["recent"]), {media_id})
                    self.assertEqual(profile["settings"], {"volume": volume, "fitMode": mode})
            # A profile update is merged only into the profile object selected by its session.
            server.apply_profile_preferences(reloaded[1], {"settings": {"volume": .4}, "progressItem": {"id": "b" * 64, "seconds": 29}}, valid_media_ids=media)
            store.write_text(json.dumps({"profiles": reloaded}), encoding="utf-8")
            state = server.normalize_profile_store(json.loads(store.read_text(encoding="utf-8")))["profiles"]
            self.assertEqual(state[0]["settings"]["volume"], .25)
            self.assertEqual(state[2]["settings"]["volume"], .9)
            self.assertEqual(state[1]["settings"]["volume"], .4)
            self.assertEqual(state[1]["progress"]["b" * 64], 29)

    def test_invalid_settings_and_corrupt_optional_maps_fall_back_safely(self):
        profile = {"id": "a" * 32, "name": "Safe", "pin_salt": "b" * 32, "pin_hash": "c" * 64,
                   "progress": [], "recent": None, "settings": {"volume": 8, "fitMode": "warp"}, "avatar": "https://example.invalid/avatar.svg"}
        normalized = server.normalize_profile_store({"profiles": [profile, None]})["profiles"]
        self.assertEqual(len(normalized), 1)
        self.assertEqual(normalized[0]["progress"], {})
        self.assertEqual(normalized[0]["recent"], {})
        self.assertEqual(normalized[0]["settings"], {"volume": 1.0, "fitMode": "auto"})
        self.assertEqual(normalized[0]["avatar"], "fox")


if __name__ == "__main__":
    unittest.main()
