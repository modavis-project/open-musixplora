import argparse
from contextlib import redirect_stderr, redirect_stdout
import gzip
from hashlib import sha256
from io import BytesIO, StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from zipfile import ZipFile

from openmxp_cli import archives
from test_portable_records import fixture, server


class Response(BytesIO):
    headers = {}


class ArchiveCliTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        self.parser = argparse.ArgumentParser()
        archives.add_parser(self.parser.add_subparsers(required=True))

    def run_archive(self, *words):
        args = self.parser.parse_args(["archive", *map(str, words)])
        with redirect_stdout(StringIO()) as stdout, redirect_stderr(StringIO()):
            self.assertEqual(args.handler(args), 0)
        return json.loads(stdout.getvalue()) if stdout.getvalue() else None

    def test_portable_manifest_exact_records_and_evidence(self):
        index = fixture(self.folder)
        manifest = self.run_archive("manifest", index)
        self.assertEqual(manifest["counts"], {"records": 4, "evidence": 1})
        self.assertNotIn("blocks", manifest)
        evidence = self.run_archive("get", index, "ev-0", "--kind", "evidence")
        self.assertEqual(evidence["evidence_id"], "ev-0")
        output = self.folder / "record.json"
        receipt = self.run_archive("get", index, "b ", "--receipt")
        self.run_archive("get", index, "b ", "--raw", "--output", output)
        self.assertEqual(json.loads(output.read_bytes())["profile"]["id"], "b ")
        self.assertEqual(sha256(output.read_bytes()).hexdigest(), receipt["representation"]["sha256"])
        with self.assertRaises(KeyError):
            self.run_archive("get", index, "B ")

    def test_portable_http_requires_independent_pin_and_reads_one_range(self):
        index = fixture(self.folder)
        pin = sha256(index.read_bytes()).hexdigest()
        with server(self.folder, "ranges") as (url, calls):
            with self.assertRaisesRegex(ValueError, "independently recorded"):
                self.run_archive("get", url, "B")
            record = self.run_archive("get", url, "B", "--index-sha256", pin)
            self.assertEqual(record["profile"]["id"], "B")
            self.assertEqual(len(calls), 1)
            self.assertRegex(calls[0], r"^bytes=[0-9]+-[0-9]+$")

    def test_portable_static_blocks_can_be_used_without_a_zip(self):
        index = fixture(self.folder)
        content = json.loads(index.read_bytes())
        root = index.parent
        archive = root / content["archive"]["name"]
        compressed = archive.read_bytes()
        for kind, entries in content["blocks"].items():
            (root / "blocks" / kind).mkdir(parents=True)
            for entry in entries:
                path = root / "blocks" / (entry["member"] + ".deflate")
                start = entry["offset"]
                path.write_bytes(compressed[start:start + entry["compressed_bytes"]])
        archive.unlink()
        self.assertEqual(self.run_archive("get", root, "b ")["profile"]["id"], "b ")
        self.assertEqual(self.run_archive("get", index, "ev-0", "--kind", "evidence")["evidence_id"], "ev-0")

    def native_fixture(self, *, member="records/e1/4013925.json", payload=None):
        expected = b'{"profile":{"id":"4013925"}}\n'
        native = self.folder / "native"
        native.mkdir()
        row = {"id": "4013925", "type": "Object", "archive": "records-0011.zip", "member": member,
               "bytes": len(expected), "sha256": sha256(expected).hexdigest()}
        locator = self.folder / "record-locations.jsonl.gz"
        locator.write_bytes(gzip.compress((json.dumps(row) + "\n").encode()))
        with ZipFile(native / row["archive"], "w") as archive:
            archive.writestr(member, expected if payload is None else payload)
        return locator, row, expected

    def test_locate_and_verify_native_member_without_overwriting(self):
        locator, row, expected = self.native_fixture()
        output = self.folder / "kinoorgel.json"
        result = self.run_archive("locate", locator, "4013925", "--zenodo-record")
        self.assertEqual(result["sha256"], row["sha256"])
        self.assertEqual(result["locator_sha256"], sha256(locator.read_bytes()).hexdigest())
        self.assertEqual(result["zenodo_url"], "https://zenodo.org/records/24567547/files/records-0011.zip"
                         "/container/records/e1/4013925.json")
        self.run_archive("member", locator, "4013925", "--output", output)
        self.assertEqual(output.read_bytes(), expected)
        output.write_bytes(b"original")
        with self.assertRaises(FileExistsError):
            self.run_archive("member", locator, "4013925", "--output", output)
        self.assertEqual(output.read_bytes(), b"original")

    def test_corrupt_member_leaves_no_output(self):
        locator, _, _ = self.native_fixture(payload=b'{"profile":{"id":"4013926"}}\n')
        output = self.folder / "kinoorgel.json"
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.run_archive("member", locator, "4013925", "--output", output)
        self.assertFalse(output.exists())

    def test_native_member_rejects_traversal(self):
        locator, _, _ = self.native_fixture(member="records/e1/../4013925.json")
        with self.assertRaisesRegex(ValueError, "invalid native ZIP member path"):
            self.run_archive("locate", locator, "4013925", "--zenodo-record")

    def test_zenodo_native_member_needs_verified_locator(self):
        locator, _, expected = self.native_fixture()
        output = self.folder / "kinoorgel.json"
        with patch.object(archives, "_zenodo_request", return_value=Response(expected)) as request:
            with self.assertRaisesRegex(ValueError, "locator SHA-256"):
                self.run_archive("member", locator, "4013925", "--zenodo-record")
            request.assert_not_called()
            self.run_archive("member", locator, "4013925", "--sha256", sha256(locator.read_bytes()).hexdigest(),
                             "--zenodo-record", "19", "--output", output)
            request.assert_called_once_with("https://zenodo.org/records/19/files/records-0011.zip"
                                           "/container/records/e1/4013925.json")
        self.assertEqual(output.read_bytes(), expected)

    def test_component_zip_and_static_snapshot_retrieve_the_same_verified_rdf(self):
        member = "data/cidoc-crm/4013925.ttl"
        rdf = b"<urn:object:4013925> a <urn:crm:E22> .\n"
        bundle = "edition-components-" + "f" * 64 + ".zip"
        snapshot = {"format": "openMusiXplora-edition-snapshot/1", "componentBundle": {"path": bundle},
                    "components": {member: {"path": member, "bytes": len(rdf), "sha256": sha256(rdf).hexdigest()}}}
        source = self.folder / "edition-snapshot.json"
        source.write_text(json.dumps(snapshot), encoding="utf-8")
        with ZipFile(self.folder / bundle, "w") as file:
            file.writestr(member, rdf)
        output = self.folder / "verified.ttl"
        self.run_archive("component", source, member, "--output", output)
        self.assertEqual(output.read_bytes(), rdf)
        output.unlink()
        with patch.object(archives, "urlopen", side_effect=[Response(source.read_bytes()), Response(rdf)]) as opener:
            remote = "https://portable.example/project/version/1/edition-snapshots/edition.json"
            self.run_archive("component", remote, member, "--sha256", sha256(source.read_bytes()).hexdigest(),
                             "--output", output)
            self.assertEqual(opener.call_args.args[0].full_url, "https://portable.example/project/version/1/" + member)
        self.assertEqual(output.read_bytes(), rdf)

    def test_published_component_falls_back_to_pinned_complete_zip(self):
        member = "data/cidoc-crm/4013925.ttl"
        rdf = b"<urn:object:4013925> a <urn:crm:E22> .\n"
        stream = BytesIO()
        with ZipFile(stream, "w") as archive:
            archive.writestr(member, rdf)
        zipped = stream.getvalue()
        pin = sha256(zipped).hexdigest()
        name = f"edition-components-{pin}.zip"
        bundle = {"path": name, "bytes": len(zipped), "sha256": pin}
        entry = {"path": member, "bytes": len(rdf), "sha256": sha256(rdf).hexdigest()}
        path = self.folder / "edition-snapshot.json"
        output = self.folder / "component.ttl"

        def run(bundle_metadata, member_metadata, replies):
            path.write_text(json.dumps({"format": "openMusiXplora-edition-snapshot/1",
                                        "componentBundle": bundle_metadata, "components": {member: member_metadata}}))
            with patch.object(archives, "_zenodo_request", side_effect=replies) as request:
                self.run_archive("component", path, member, "--sha256", sha256(path.read_bytes()).hexdigest(),
                                 "--zenodo-record", "19", "--output", output)
            return request

        def unavailable():
            return HTTPError("https://zenodo.org/", 500, "Member unavailable", {}, None)

        calls = run(bundle, entry, [unavailable(), Response(zipped)]).call_args_list
        self.assertEqual(calls[0].args[0], f"https://zenodo.org/records/19/files/{name}/container/{member}")
        self.assertEqual(calls[1].args[0], f"https://zenodo.org/api/records/19/files/{name}/content")
        self.assertFalse(calls[1].kwargs["draft"])
        self.assertEqual(output.read_bytes(), rdf)
        output.unlink()

        checks = [
            ({**bundle, "bytes": archives.FILE_LIMIT + 1}, entry, [unavailable()], "at most 32 MiB"),
            ({**bundle, "sha256": "0"*64}, entry, [unavailable()], "filename and snapshot SHA-256"),
            (bundle, entry, [unavailable(), Response(zipped+b"x")], "ZIP length"),
            (bundle, entry, [unavailable(), Response(zipped[:-1]+b"x")], "ZIP differs from its SHA-256"),
            (bundle, {**entry, "bytes": len(rdf)+1}, [unavailable(), Response(zipped)], "member length"),
            (bundle, {**entry, "sha256": "0"*64}, [unavailable(), Response(zipped)], "component differs"),
            (bundle, entry, [Response(rdf.upper())], "component differs"),
        ]
        for bundle_metadata, member_metadata, replies, message in checks:
            with self.subTest(message=message):
                with self.assertRaisesRegex(ValueError, message):
                    run(bundle_metadata, member_metadata, replies)
                self.assertFalse(output.exists())

    def test_zenodo_public_inventory_does_not_use_environment_credentials(self):
        payload = b'{"entries":[{"key":"index.json","size":42,"links":{"sensitive":"not printed"}}]}'
        with patch.dict(archives.os.environ, ZENODO_API_KEY="test_token"), patch.object(
                archives, "urlopen", return_value=Response(payload)) as opener:
            inventory = self.run_archive("zenodo-files", "42")
        request = opener.call_args.args[0]
        self.assertEqual(request.full_url, "https://zenodo.org/api/records/42/files")
        self.assertIsNone(request.get_header("Authorization"))
        self.assertEqual(inventory, {"record_id": "42", "draft": False,
                                     "files": [{"key": "index.json", "size": 42}]})

    def test_zenodo_draft_token_is_confined_and_file_is_verified(self):
        output = self.folder / "index.json"
        payload = b"{}\n"
        with patch.dict(archives.os.environ, ZENODO_API_KEY="test_token"), patch.object(
                archives, "build_opener") as build_opener:
            opener = build_opener.return_value
            opener.open.side_effect = lambda *args, **kwargs: Response(payload)
            with self.assertRaises(ValueError):
                archives._zenodo_request("https://external.invalid/api/records/42/files", draft=True)
            build_opener.assert_not_called()
            args = ("zenodo-file", "index file.json", "--draft", "--output", output)
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                self.run_archive(*args, "--sha256", "0" * 64)
            self.assertFalse(output.exists())
            self.run_archive(*args, "--sha256", sha256(payload).hexdigest())
            request = opener.open.call_args.args[0]
            self.assertEqual(request.full_url, "https://zenodo.org/api/records/24567547/draft/files/index%20file.json/content")
            self.assertEqual(request.get_method(), "GET")
            self.assertEqual(request.get_header("Authorization"), "Bearer test_token")
            redirect_handler = build_opener.call_args.args[0]
            self.assertIsNone(redirect_handler.redirect_request(None, None, 302, "", {}, "https://external.invalid"))
        self.assertEqual(output.read_bytes(), payload)
