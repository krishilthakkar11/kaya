# Home photo test kit

All equipment IDs, orders, room signs and discussions here are fictional test data. Two household objects stand in for units of one model. This does not establish real-site accuracy.

1. Open `http://127.0.0.1:8766/home-lab.html` and print `dataset/documents/home-lab-printable-labels.pdf` at 100% scale. Attach UNIT-A and UNIT-B to two different objects. Set the room signs in separate areas. Sheet four contains UNIT-X and a shipping-destination label for negative tests.
2. Start with **Home lab - original allocations** and **Check the equipment's location**. Photograph one label and its current-room sign together. Ask: “Does this exact unit belong in this room for final installation?” Leave manual asset ID and location empty for camera-only tests, and leave shipment unselected.
3. Work through `photo-cases.json`. Original allocation is A -> ROOM-405, B -> ROOM-305. Changed allocations swap these. The conflict project has an unreconciled recorded instruction differing from its allocation. The proposal project contains only a suggestion; it must not override its allocation.
4. Take your own phone photos without people. Save them as H01.jpg, H02.jpg, etc. in ignored `inputs/home-lab-photos`. JPEG, PNG and WebP up to 6 MB are supported. H13–H18 may reuse earlier photos copied under those case filenames. H20 deliberately enters a different manual asset ID. For other cases, do not fill missing information yourself.
5. `expected/answers.json` is the separate answer key and reviewed structured observations. It is not web-served, imported into SQLite, or sent to the model. The live runner checks expected answers only AFTER the response. Request settings and capture instructions live in `photo-cases.json`.

Offline check (no API calls):

```powershell
.\.venv\Scripts\python.exe tools/evaluate_home_lab.py
```

List available photos without making requests:

```powershell
.\.venv\Scripts\python.exe tools/test_home_photos.py
```

Explicitly test those photos with the configured provider (uses API quota):

```powershell
.\.venv\Scripts\python.exe tools/test_home_photos.py --live
```

Results go to `runtime/home-photo-report.json`. Missing photos stay **not submitted**, not passed. Incorrect matches are counted separately. Inspect extracted asset IDs, rooms, citations and explanations too; matching a status is not proof that the reasoning is correct. If an intended readable label is actually unreadable, correct the human ground truth before evaluating. Ask another person to arrange additional unseen variations.

The two discussions are synthetic text, not recorded voices; their segment times are simulated. Offline evaluation tests comparison logic using reviewed annotations, not image perception. No phone photos are bundled or fabricated. Allocation plans are reference records, not observations of current location.

Regenerate with `python tools/build_home_lab.py` using ReportLab, Pillow and Windows Segoe UI fonts. The original corpus and its expected answers remain unchanged; startup merges only the extra project and meeting metadata. Changed records require new project IDs.
