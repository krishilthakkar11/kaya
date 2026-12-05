import base64
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from site_context import ai, placement_media as media
from web_app import ROOT, Workbench


class PlacementMediaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.app = Workbench(ROOT, Path(cls.temp.name) / "test.db")
        cls.photo = (ROOT / "dataset/evidence/harbor-P-0101-normal.png").read_bytes()

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def reading(self, frame=0, asset="UNIT-A", room="ROOM-405", **changes):
        fields = dict(frame=frame, asset_id=asset, room_id=room, ambiguous=False,
                      linked=True, confidence=.98, people_visible=False)
        return media.View(**{**fields, **changes})

    def verify(self, views, project="home-lab-v1", raw=None, mime="image/png", follow_up_id=None):
        def extract(content, schema):
            self.assertNotIn(project, str(content))
            self.assertEqual(schema, media.Readings)
            self.assertEqual(sum(c["type"] == "input_image" for c in content), len(views))
            return media.Readings(views=views), {"model":"mock"}
        with patch.object(ai, "settings"), patch.object(media, "rotated_views", return_value=[]), patch.object(ai, "model_request", side_effect=extract):
            return self.app.post("/api/verify-material-placement", {
                "project_id":project, "purpose":"installation", "mime_type":mime,
                "media_base64":base64.b64encode(raw or self.photo).decode(), "follow_up_id":follow_up_id})

    def test_follow_up_ends_with_verdict_or_engineer_review(self):
        first = self.verify([self.reading(room=None)])
        self.assertEqual(first["next_action"], "provide_evidence")
        self.assertIn("room sign", first["evidence_gap"])
        token = first["follow_up_id"]
        other = (ROOT / "dataset/evidence/cedar-P-0201-normal.png").read_bytes()
        for room, status in [("405", "observed_match"), ("305", "mismatch"), (None, "manual_review")]:
            with self.subTest(room=room):
                result = self.verify([self.reading(room=room)], raw=other, follow_up_id=token)
                self.assertEqual(result["status"], status)
                self.assertNotIn("follow_up_id", result)
        with patch.object(ai, "model_request") as extract:
            result = self.app.post("/api/verify-material-placement", {
                "project_id":"home-lab-v1", "mime_type":"image/png", "follow_up_id":token,
                "media_base64":base64.b64encode(self.photo).decode()})
            extract.assert_not_called()
            self.assertEqual(result["status"], "manual_review")
        with self.assertRaisesRegex(ValueError, "different project"):
            self.verify([], project="home-lab-changed-v2", follow_up_id=token)

    @unittest.skipUnless(shutil.which("ffmpeg"), "decoder unavailable")
    def test_rotated_photo_retry_preserves_source_and_accounts_for_both_calls(self):
        responses = [
            (media.Readings(views=[self.reading(asset=None,room=None)]), {"input_tokens":15}),
            (media.Readings(views=[self.reading(0,asset=None,room=None), self.reading(1),
                                   self.reading(2,asset=None,room=None)]), {"input_tokens":27})]
        with patch.object(ai,"settings"), patch.object(ai,"model_request",side_effect=responses) as model:
            report = self.app.post("/api/verify-material-placement",{
                "project_id":"home-lab-v1","mime_type":"image/png","media_base64":base64.b64encode(self.photo).decode()})
        self.assertEqual(model.call_count,2)
        self.assertEqual(report["status"],"observed_match")
        self.assertEqual(report["metrics"]["input_tokens"],42)
        self.assertIn("rotated",report["findings"][0]["sources"][0]["locator"])

    def test_same_readings_compare_to_selected_project(self):
        for project, status in [("home-lab-v1", "observed_match"), ("home-lab-changed-v2", "mismatch")]:
            result = self.verify([self.reading()], project)
            self.assertEqual(result["status"], status)
            self.assertEqual(result["observed_location_id"], "ROOM-405")
            self.assertEqual(len(result["findings"][0]["sources"]), 2)

    def test_only_exact_and_supported_pairs_can_match(self):
        for changes, code in [({"asset":None}, "asset_unreadable"), ({"room":None}, "room_unreadable"),
                              ({"asset":"UNITA"}, "asset_uncertain"), ({"room":"ROOM-305"}, "wrong_location"),
                              ({"room":"R00M-405"}, "room_unlisted"),
                              ({"confidence":.5}, "pair_unverified"), ({"linked":False}, "pair_unverified"),
                              ({"ambiguous":True}, "ambiguous_evidence"), ({"people_visible":True}, "people_visible")]:
            with self.subTest(changes=changes):
                result = self.verify([self.reading(**changes)])
                self.assertEqual(result["findings"][0]["code"], code)
                self.assertTrue(result["requires_human_review"])

    def test_room_sign_label_is_resolved_independently_of_expected_assignment(self):
        for label in ["405", "CURRENT ROOM 405", "Room 405", "room-405"]:
            with self.subTest(label=label):
                result = self.verify([self.reading(room=label)])
                self.assertEqual(result["status"], "observed_match")
                self.assertEqual(result["observed_room_label"], label)
                self.assertEqual(result["observed_location_id"], "ROOM-405")
        swapped = self.verify([self.reading(room="405")], "home-lab-changed-v2")
        self.assertEqual(swapped["status"], "mismatch")
        self.assertEqual(swapped["expected_location_id"], "ROOM-305")
        for labels in [{"ROOM-405","WEST-405"}, {"405","ROOM-405"}, {"ROOM-0405"}, {"ZONE-405"}]:
            self.assertIsNone(media.resolve_room("405", labels))

    def test_asset_case_variants_share_one_unique_project_id(self):
        result = self.verify([self.reading(asset="Unit-A", room="405")])
        self.assertEqual((result["status"], result["observed_asset_label"], result["asset_id"]),
                         ("observed_match", "Unit-A", "UNIT-A"))
        self.assertEqual(self.verify([self.reading(asset="Unit-A", room="405")],
                                     "home-lab-changed-v2")["status"], "mismatch")
        project = self.app.service.project("home-lab-v1")
        project.allocations.append(project.allocations[0].model_copy(update={"asset_id":"unit-a"}))
        views = [self.reading(asset="Unit-A")]
        sources = [media.Source(document_id="photo", locator="frame 0")]
        report = media.compare(self.app.service, project, "installation", views, sources)
        self.assertEqual(report["findings"][0]["code"], "ambiguous_asset_record")

    def test_handwriting_lookup_on_unseen_project(self):
        project = self.app.service.project("home-lab-v1")
        project.project_id = "handwriting-check"
        template = project.allocations[0]
        project.allocations = [
            template.model_copy(update={"asset_id":asset, "location_id":room})
            for asset,room in [("CHILLER-017","GALLERY-042"),("CHILLER-018","GALLERY-043")]]
        self.app.service.import_project(project)
        for asset,room,status in [
                ("ChIlLeR – 017", "Gallery_042", "observed_match"),
                ("Chiler 017", "Galery 042", "observed_match"),
                ("ChilLer – 017", "Gallery 043", "mismatch"),
                ("CHILLER-O17", "GALLERY-042", "needs_review"),
                ("CHILLER-019", "GALLERY-042", "needs_review"),
                ("CHILLER-17", "GALLERY-042", "needs_review"),
                ("CHILLER-017", "GALLERY-O42", "needs_review")]:
            with self.subTest(asset=asset, room=room):
                report = self.verify([self.reading(asset=asset,room=room)],project.project_id)
                self.assertEqual(report["status"], status)
        report = self.verify([self.reading(asset=None, asset_fragment="hiller", room="GALLERY-042")],project.project_id)
        self.assertEqual(report["asset_candidates"], ["CHILLER-017","CHILLER-018"])
        self.assertEqual(report["next_action"], "provide_evidence")
        views = [self.reading(0, "CHILLER-O17", "GALLERY-042", confidence=.4),
                 self.reading(1, "CHILLER-017", "GALLERY-042")]
        sources = [media.Source(document_id="clip",locator=f"frame {i}") for i in range(2)]
        self.assertEqual(media.compare(self.app.service,project,"installation",views,sources)["status"],"observed_match")
        views[0].asset_id = "CHILLER-018"
        self.assertEqual(media.compare(self.app.service,project,"installation",views,sources)["status"],"needs_review")

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "video decoder unavailable")
    def test_real_clip_keeps_timestamps_and_separate_views_cannot_match(self):
        clip = Path(self.temp.name) / "test.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=64x64:r=4:d=1",
                        "-y", str(clip)], check=True)
        raw = clip.read_bytes()
        separate = [self.reading(i, asset=None) if i % 2 else self.reading(i, room=None) for i in range(4)]
        result = self.verify(separate, raw=raw, mime="video/mp4")
        self.assertEqual(result["findings"][0]["code"], "pair_unverified")
        self.assertEqual(result["examined_views"][-1]["locator"], "video at 0.750s")
        separate[-1] = self.reading(3, asset="Unit-A")
        self.assertEqual(self.verify(separate, raw=raw, mime="video/mp4")["status"], "observed_match")
        separate[0] = self.reading(0, room="ROOM-402")
        self.assertEqual(self.verify(separate, raw=raw, mime="video/mp4")["findings"][0]["code"], "ambiguous_evidence")
