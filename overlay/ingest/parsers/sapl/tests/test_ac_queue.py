from hashlib import sha256
import json

from overlay.ingest.parsers.sapl.ac_queue import FREEZE, draw


def test_preacquisition_draw_reproduces_archived_ids_and_queue():
    queue, binding = draw()
    assert binding == json.loads((FREEZE / "q2-draw.json").read_bytes())
    ids = [entry["row"]["id"] for entry in json.loads(queue)]
    assert len(set(ids)) == len(ids) == 2366
    assert ids[:20] == binding["ids"]
    assert sha256(queue).hexdigest() == binding["queue_sha256"]
    assert 2508 not in ids  # The previously transcribed Portaria is Tier C.


def test_alagoas_draw_replays_from_complete_publisher_inventory():
    queue, binding = draw("al")
    assert binding == json.loads((FREEZE.parent / "al/q2-draw.json").read_bytes())
    ids = [entry["row"]["id"] for entry in json.loads(queue)]
    assert len(set(ids)) == len(ids) == 3035
    assert len(binding["ids"]) == 20 and ids[:20] == binding["ids"]


def test_rondonia_draw_replays_from_all_publisher_pages():
    queue, binding = draw("ro")
    assert binding == json.loads((FREEZE.parent / "ro/q2-draw.json").read_bytes())
    ids = [entry["row"]["id"] for entry in json.loads(queue)]
    assert len(set(ids)) == len(ids) == 8098
    assert binding["inventory_count"] == 12506
    assert len(binding["ids"]) == 20 and ids[:20] == binding["ids"]


def test_amazonas_draw_replays_from_all_publisher_pages():
    queue, binding = draw("am")
    assert binding == json.loads((FREEZE.parent / "am/q2-draw.json").read_bytes())
    ids = [entry["row"]["id"] for entry in json.loads(queue)]
    assert len(set(ids)) == len(ids) == 11768
    assert binding["inventory_count"] == 15044
    assert len(binding["ids"]) == 20 and ids[:20] == binding["ids"]
