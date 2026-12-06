import base64
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from site_context import ai, placement_media as media
from site_context.models import DeliveryLookup, DeliveryReference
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

    def verify(self, views, project="home-lab-v1", raw=None, mime="image/png", follow_up_id=None, video_link=None,
               purpose="installation", delivery_id=None, repeat_model=None):
        model_name = repeat_model or f"mock-{uuid4().hex}"

        def extract(content, schema):
            self.assertNotIn(project, str(content))
            self.assertEqual(schema, media.Readings)
            self.assertEqual(sum(c["type"] == "input_image" for c in content), len(views))
            return media.Readings(views=views, video_link=video_link), {"model": model_name}
        with patch.object(ai, "settings"), patch.object(ai, "configuration", return_value={"provider": "gemini", "model": model_name}), \
                patch.object(media, "rotated_views", return_value=[]), patch.object(ai, "model_request", side_effect=extract):
            return self.app.post("/api/verify-material-placement", {
                "project_id":project, "purpose":purpose, "mime_type":mime,
                "media_base64":base64.b64encode(raw or self.photo).decode(), "follow_up_id":follow_up_id,
                "delivery_id":delivery_id})

    def test_lookup_requires_unique_client_delivery_and_returns_all_assets(self):
        resolve = self.app.service.resolve_delivery_reference
        ambiguous = resolve(DeliveryLookup(client_name=" northstar  facilities "))
        self.assertEqual((ambiguous["status"], ambiguous["candidate_count"]), ("needs_clarification", 2))
        self.assertIn("delivery_date", ambiguous["requested_details"])
        found = resolve(DeliveryLookup(client_name="Northstar Facilities", delivery_date="2026-12-05"))
        self.assertEqual(found["status"], "resolved")
        self.assertEqual(found["delivery"]["project_id"], "home-lab-v1")
        self.assertEqual(found["delivery"]["shipment_id"], "DEMO-HOME-SHIP-001")
        self.assertEqual([(a["asset_id"], a["location_id"]) for a in found["allocations"]],
                         [("UNIT-A", "ROOM-405"), ("UNIT-B", "ROOM-305")])
        for selector in ({"client_id":"DEMO-CLIENT-NORTHSTAR", "project_id":"home-lab-v1"},
                         {"team_id":"DEMO-TEAM-INSTALL"}, {"delivery_id":"DEMO-DLV-1205"}):
            self.assertEqual(resolve(DeliveryLookup(**selector))["delivery"], found["delivery"])
        self.assertEqual(resolve(DeliveryLookup(client_name="Wrong client",
                                                delivery_id="DEMO-DLV-1205"))["status"], "not_found")
        self.assertEqual(resolve(DeliveryLookup())["status"], "needs_clarification")

    def test_delivery_scoped_evidence_checks_only_the_observed_asset(self):
        delivery_id = "DEMO-DLV-1205"
        correct = self.verify([self.reading(asset="UNIT-B", room="305")], delivery_id=delivery_id)
        self.assertEqual((correct["status"], correct["asset_id"]), ("observed_match", "UNIT-B"))
        self.assertEqual(correct["delivery_asset_ids"], ["UNIT-A", "UNIT-B"])
        self.assertEqual(correct["findings"][0]["sources"][-1]["locator"], "/0")
        wrong_case = self.verify([self.reading(asset="P-0101", room="405")], delivery_id=delivery_id)
        self.assertEqual(wrong_case["findings"][0]["code"], "asset_outside_delivery")
        self.assertEqual(wrong_case["next_action"], "provide_evidence")
        with self.assertRaisesRegex(ValueError, "different delivery scope"):
            self.verify([], follow_up_id=wrong_case["follow_up_id"])
        with patch.object(ai, "model_request") as extract:
            with self.assertRaisesRegex(ValueError, "Unknown delivery_reference"):
                self.verify([], delivery_id="DEMO-DLV-1204")
            extract.assert_not_called()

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
            self.assertEqual(result["expected_location_id"], "ROOM-405")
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
                              ({"ambiguous":True}, "ambiguous_evidence")]:
            with self.subTest(changes=changes):
                result = self.verify([self.reading(**changes)])
                self.assertEqual(result["findings"][0]["code"], code)
                self.assertTrue(result["requires_human_review"])

    def test_incidental_people_do_not_change_placement_evidence(self):
        for changes, expected_code in [
            ({}, "location_matches"),
            ({"asset":None}, "asset_unreadable"),
            ({"room":"ROOM-305"}, "wrong_location"),
        ]:
            with self.subTest(changes=changes):
                result = self.verify([self.reading(**changes, people_visible=True)])
                self.assertEqual(result["findings"][0]["code"], expected_code)
                if "asset" in changes:
                    self.assertEqual(result["observed_room_label"], "ROOM-405")

    def test_legible_correction_uses_current_identifier_and_keeps_a_separate_note(self):
        for corrected, status in [("ROOM-406", "mismatch"), ("ROOM-405", "observed_match")]:
            with self.subTest(corrected=corrected):
                result = self.verify([self.reading(
                    room="ROOM-4056", room_correction={"corrected_id": corrected},
                    model_corrected=True, printed_assignment_corrected=True,
                )])
                self.assertEqual(result["observed_location_id"], corrected)
                self.assertEqual(result["status"], status)
                self.assertEqual(result["next_action"], "complete")
                self.assertEqual(
                    [(note["field"], note["corrected_id"]) for note in result["label_corrections"]],
                    [("room_sign", corrected), ("model", None), ("printed_assignment", None)],
                )
                self.assertEqual(result["label_corrections"][0]["source"]["locator"], "submitted photo")

    def test_unreadable_correction_does_not_use_old_print(self):
        result = self.verify([self.reading(room_correction={"corrected_id": None})])
        self.assertEqual(result["next_action"], "provide_evidence")
        self.assertNotIn("observed_room_label", result)
        self.assertIn("replacement is unclear", result["findings"][0]["message"])
        self.assertIsNone(result["label_corrections"][0]["corrected_id"])

    def test_visible_asset_id_correction_is_compared_using_the_new_id(self):
        result = self.verify([self.reading(asset_correction={"corrected_id": "UNIT-B"})])
        self.assertEqual(result["asset_id"], "UNIT-B")
        self.assertEqual(result["status"], "mismatch")
        self.assertEqual(result["next_action"], "complete")
        self.assertEqual(result["label_corrections"][0]["field"], "asset_id")

    def test_retry_accepts_the_original_upload_after_legacy_people_rejection(self):
        token = "c" * 32
        request = media.MediaPlacementRequest(project_id="home-lab-v1", mime_type="image/png",
                                              media_base64=base64.b64encode(self.photo).decode())
        digest, _ = media.evidence_views(request)
        self.app.service.store.put("placement_evidence_request", token, {
            "project_id": request.project_id, "purpose": request.purpose, "digest": digest,
            "reason": "A person is visible in the evidence.",
        })
        report = self.verify([self.reading(people_visible=True)], follow_up_id=token)
        self.assertEqual(report["status"], "observed_match")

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

    def test_unlisted_room_still_reports_the_saved_assignment(self):
        result = self.verify([self.reading(room="406", linked=False)])
        self.assertEqual(result["status"], "needs_review")
        self.assertEqual(result["asset_id"], "UNIT-A")
        self.assertEqual(result["expected_location_id"], "ROOM-405")
        self.assertEqual(result["observed_room_label"], "406")
        self.assertTrue(result["room_number_differs"])
        self.assertNotIn("observed_location_id", result)
        self.assertIn(result["assignment_source"], result["findings"][0]["sources"])

    def test_clear_unlisted_locations_return_wrong_location(self):
        for label in ["406", "CURRENT ROOM 406", "ROOM-406", "LOADING BAY"]:
            with self.subTest(label=label):
                result = self.verify([self.reading(room=label)])
                self.assertEqual(result["status"], "mismatch")
                self.assertEqual(result["next_action"], "complete")
                self.assertEqual(result["expected_location_id"], "ROOM-405")
                self.assertNotIn("follow_up_id", result)

    def test_mismatch_guidance_names_the_assigned_location_without_room_arithmetic(self):
        for room in ("CURRENT ROOM 406", "ROOM-402", "ROOM-305", "LOADING BAY"):
            with self.subTest(room=room):
                result = self.verify([self.reading(room=room)])
                self.assertEqual(result["placement_guidance"],
                                 "Check the site plan or posted signs for ROOM-405 before installing the asset.")
        storage = self.verify([self.reading(asset="P-0101", room="ROOM-405")], project="harbor-v1", purpose="storage")
        self.assertIn("posted signs for ZONE-B before storing", storage["placement_guidance"])
        for project, room in [("home-lab-v1", "ROOM-405"), ("home-lab-v1", None),
                              ("home-lab-conflict-v1", "ROOM-305")]:
            self.assertNotIn("placement_guidance", self.verify([self.reading(room=room)], project=project))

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
        reference = DeliveryReference(
            client_name="Meadow Engineering", client_id="MEADOW-17", project_id=project.project_id,
            shipment_id=project.shipments[0].shipment_id, delivery_id="MEADOW-DROP-81",
            delivery_date="2026-12-03", asset_ids=["CHILLER-017"], source=template.source)
        self.app.service.import_delivery_reference(reference)
        found = self.app.service.resolve_delivery_reference(DeliveryLookup(client_name="Meadow Engineering"))
        self.assertEqual(found["delivery"]["asset_ids"], ["CHILLER-017"])
        self.assertEqual(found["allocations"][0]["location_id"], "GALLERY-042")
        self.assertEqual(self.verify([self.reading(asset="CHILLER-017", room="GALLERY-042")],
                                     project.project_id, delivery_id=reference.delivery_id)["status"], "observed_match")
        other_asset = self.verify([self.reading(asset="CHILLER-018", room="GALLERY-043")],
                                  project.project_id, delivery_id=reference.delivery_id)
        self.assertEqual(other_asset["findings"][0]["code"], "asset_outside_delivery")
        for asset,room,status in [
                ("ChIlLeR – 017", "Gallery_042", "observed_match"),
                ("Chiler 017", "Galery 042", "observed_match"),
                ("ChilLer – 017", "Gallery 043", "mismatch"),
                ("CHILLER-017", "GALLERY-044", "mismatch"),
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

    def test_quicktime_clip_is_rejected_before_frame_extraction(self):
        raw = b"\x00\x00\x00\x14ftypqt  "
        with patch.object(media, "video_views") as decoder:
            with self.assertRaisesRegex(ValueError, "video/mp4"):
                self.verify([], raw=raw, mime="video/quicktime")
            with self.assertRaisesRegex(ValueError, "QuickTime MOV uploads"):
                self.verify([], raw=raw, mime="video/mp4")
        decoder.assert_not_called()

    def test_video_with_conflicting_registered_room_sign_is_rejected_without_a_visual_link(self):
        frames = [(f"video at {i}.000s", "image/jpeg", self.photo) for i in range(3)]
        raw = b"\x00\x00\x00\x18ftypisom"
        views = [
            self.reading(0, asset=None, room="ROOM-405", linked=False),
            self.reading(1, asset=None, room=None, linked=False),
            self.reading(2, asset="UNIT-B", room=None, linked=False),
        ]
        with patch.object(media, "video_views", return_value=frames):
            for link in (None, media.VideoLink(asset_frame=2, room_frame=0, confidence=.49)):
                with self.subTest(link=link):
                    result = self.verify(views, raw=raw, mime="video/mp4", video_link=link)
                    self.assertEqual((result["status"], result["next_action"]), ("mismatch", "complete"))
                    self.assertEqual(result["asset_id"], "UNIT-B")
                    self.assertEqual(result["observed_room_label"], "ROOM-405")
                    self.assertEqual(result["expected_location_id"], "ROOM-305")
                    self.assertFalse(result["room_link_verified"])
                    self.assertNotIn("observed_location_id", result)
                    self.assertNotIn("follow_up_id", result)
            matching = self.verify([*views[:2], self.reading(2, room=None, linked=False)], raw=raw, mime="video/mp4")
            self.assertEqual(matching["next_action"], "provide_evidence")
            self.assertEqual(matching["findings"][0]["code"], "pair_unverified")

    def test_repeat_video_uses_saved_readings_but_checks_the_selected_assignment(self):
        frames = [(f"video at {i}.000s", "image/jpeg", self.photo) for i in range(2)]
        raw = b"\x00\x00\x00\x18ftypisom-repeat-test"
        settings = {"raw": raw, "mime": "video/mp4", "repeat_model": "mock-repeat"}
        views = [self.reading(0, asset=None, linked=False),
                 self.reading(1, asset="UNIT-B", room=None, linked=False)]
        with patch.object(media, "video_views", return_value=frames) as decoder:
            first = self.verify(views, **settings)
            second = self.verify([], **settings)
            changed = self.verify([], project="home-lab-changed-v2", **settings)
            follow_up = self.verify([], project="home-lab-changed-v2", follow_up_id=changed["follow_up_id"], **settings)
        decoder.assert_called_once_with(raw)
        self.assertEqual(first["status"], "mismatch")
        self.assertEqual(second["findings"], first["findings"])
        self.assertEqual(second["examined_views"], first["examined_views"])
        self.assertEqual(second["metrics"]["model_calls"], 0)
        self.assertTrue(second["metrics"]["readings_reused"])
        self.assertEqual(changed["expected_location_id"], "ROOM-405")
        self.assertEqual(changed["next_action"], "provide_evidence")
        self.assertEqual(follow_up["findings"], changed["findings"])
        self.assertEqual(follow_up["next_action"], "provide_evidence")

    def test_repeated_clear_readings_of_an_unlisted_room_can_reject_a_mismatch(self):
        frames = [(f"video at {i}.000s", "image/jpeg", self.photo) for i in range(3)]
        raw = b"\x00\x00\x00\x18ftypisom"
        room = {"room": "ROOM-406", "room_correction": {"corrected_id": "ROOM-406"}}
        views = [
            self.reading(0, asset=None, linked=False, **room),
            self.reading(1, asset=None, linked=False, **room),
            self.reading(2, room=None, linked=False),
        ]
        with patch.object(media, "video_views", return_value=frames):
            rejected = self.verify(views, raw=raw, mime="video/mp4")
            uncertain = self.verify([views[0], views[1].model_copy(update={"confidence": .5}), views[2]],
                                    raw=raw, mime="video/mp4")
        self.assertEqual((rejected["status"], rejected["next_action"]), ("mismatch", "complete"))
        self.assertEqual((rejected["observed_room_label"], rejected["expected_location_id"]), ("ROOM-406", "ROOM-405"))
        self.assertFalse(rejected["room_link_verified"])
        self.assertEqual(rejected["label_corrections"][0]["corrected_id"], "ROOM-406")
        self.assertEqual(uncertain["findings"][0]["code"], "pair_unverified")

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "video decoder unavailable")
    def test_real_clip_requires_visual_link_between_separate_views(self):
        clip = Path(self.temp.name) / "test.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=64x64:r=4:d=1",
                        "-y", str(clip)], check=True)
        raw = clip.read_bytes()
        separate = [self.reading(i, asset=None) if i % 2 else self.reading(i, room=None) for i in range(4)]
        result = self.verify(separate, raw=raw, mime="video/mp4")
        self.assertEqual(result["findings"][0]["code"], "pair_unverified")
        self.assertEqual(result["expected_location_id"], "ROOM-405")
        self.assertEqual(result["examined_views"][-1]["locator"], "video at 0.750s")
        separate[1] = self.reading(1, asset=None, room="406", confidence=.3)
        separate[3] = self.reading(3, asset=None, room="CURRENT ROOM 406", confidence=.3)
        result = self.verify(separate, raw=raw, mime="video/mp4")
        self.assertEqual(result["expected_location_id"], "ROOM-405")
        self.assertEqual(result["observed_room_label"], "406")
        self.assertNotIn("observed_location_id", result)
        link = media.VideoLink(asset_frame=0, room_frame=3, confidence=.94)
        correct = self.verify([
            self.reading(0, room=None), self.reading(1, asset=None, room=None, people_visible=True),
            self.reading(2, room=None), self.reading(3, asset=None),
        ], raw=raw, mime="video/mp4", video_link=link)
        self.assertEqual(correct["status"], "observed_match")
        linked = self.verify(separate, raw=raw, mime="video/mp4", video_link=link)
        self.assertEqual(linked["status"], "mismatch")
        self.assertEqual(linked["observed_location_id"], "ROOM-406")
        self.assertEqual([source["locator"] for source in linked["findings"][0]["sources"][:2]],
                         ["video at 0.000s", "video at 0.750s"])
        for rejected_link in [link.model_copy(update={"confidence":.49}), link.model_copy(update={"room_frame":8})]:
            result = self.verify(separate, raw=raw, mime="video/mp4", video_link=rejected_link)
            self.assertEqual(result["status"], "needs_review")
        separate[1] = self.reading(1, asset="UNIT-B", room=None)
        result = self.verify(separate, raw=raw, mime="video/mp4", video_link=link)
        self.assertEqual(result["status"], "needs_review")
        self.assertNotIn("expected_location_id", result)
        separate[1] = self.reading(1, asset=None)
        separate[-1] = self.reading(3, asset="Unit-A")
        self.assertEqual(self.verify(separate, raw=raw, mime="video/mp4")["status"], "observed_match")
        separate[0] = self.reading(0, room="ROOM-402")
        self.assertEqual(self.verify(separate, raw=raw, mime="video/mp4")["findings"][0]["code"], "ambiguous_evidence")
