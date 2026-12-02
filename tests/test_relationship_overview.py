import json
from pathlib import Path
import shutil
import subprocess
import unittest

from relationship_overview import SAMPLE_LIMIT, summarize


def entry(identifier, family):
    return {"id": identifier, "type": family, "label": identifier, "url": "/id/" + identifier}


class RelationshipOverviewTests(unittest.TestCase):
    def setUp(self):
        center = entry("center", "Person")
        rows = [
            {"subject": center, "object": entry(f"p{i}", "Person"), "direction": "outgoing"}
            for i in range(SAMPLE_LIMIT + 1)
        ]
        rows += [
            {"subject": entry("p0", "Person"), "object": center, "direction": "incoming"},
            {"subject": entry("orchestra", "Organization"), "object": center, "direction": "incoming"},
            {"subject": center, "object": center, "direction": "self"},
            {"subject": entry("other", "Object"), "object": entry("somebody", "Person"), "direction": "context"},
        ]
        self.rows = rows

    def test_class_counts_and_filtered_samples_cover_all_direct_entries(self):
        result = summarize(self.rows, "center")
        people, institutions = result["groups"]
        self.assertEqual(people["type"], "Person")
        self.assertEqual(people["entries"], SAMPLE_LIMIT + 1)
        self.assertEqual(people["statements"], SAMPLE_LIMIT + 2)
        self.assertEqual(len(people["examples"]), SAMPLE_LIMIT)
        self.assertEqual(institutions["entries"], 1)
        self.assertEqual([item["type"] for item in result["directions"]["incoming"]], ["Person", "Organization"])
        incoming_people = result["directions"]["incoming"][0]
        self.assertEqual(incoming_people["examples"][0]["entry"]["id"], "p0")
        self.assertEqual(result["directions"]["outgoing"][0]["statements"], SAMPLE_LIMIT + 1)

    @unittest.skipUnless(shutil.which("node"), "Node.js is needed for the Portable cross-check")
    def test_portable_uses_same_counts_and_example_order(self):
        def reduced(result):
            return {
                direction: [[group["type"], group["entries"], group["statements"],
                             [example["entry"]["id"] for example in group["examples"]]]
                            for group in groups]
                for direction, groups in {"all": result["groups"], **result["directions"]}.items()
            }

        root = Path(__file__).resolve().parents[1]
        script = """
            import {readFileSync} from 'node:fs';
            import {summarizeRelations} from './web/record-visualization.mjs';
            const result = summarizeRelations(JSON.parse(readFileSync(0)), 'center');
            const payload = {all: result.groups, ...result.directions};
            console.log(JSON.stringify(Object.fromEntries(Object.entries(payload).map(
              ([direction, groups]) => [direction, groups.map(group => [
                group.type, group.entries, group.statements, group.examples.map(example => example.entry.id)
              ])]
            ))));
        """
        portable = subprocess.run(
            ["node", "--input-type=module", "-e", script], input=json.dumps(self.rows),
            cwd=root, capture_output=True, text=True, check=True,
        )
        self.assertEqual(json.loads(portable.stdout), reduced(summarize(self.rows, "center")))
