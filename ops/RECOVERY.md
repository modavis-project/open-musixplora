# Recover a numbered data edition

The recovery inventory binds the public edition numbers, default, historical aliases, review notes and package revisions to the retained files. Keep an authenticated copy with the private software repository and another with the distribution files. A checksum supplied only by the same untrusted file server cannot authenticate a replacement.

## Edition 1

Use the [edition file inventory](../edition/1/files.json). Its fingerprint for the privacy-reviewed edition is `ed-3d4263b7e07af35d2133`. Preserve the exact Navigator supplement revision `nl-5d29b6614a613e13fed8` with that base. The [archive guide](ZENODO_DIRECT_ACCESS_HANDOVER.md) explains how to recover and verify individual files, including original IDs containing spaces. The [Portable guide](../GITHUB_PAGES.md) covers an independent static installation.

For a server that has already been provisioned, capture its number register and a recovery inventory before changing the installation. Keep the inventory and the assets on independent storage. Run the following in a fresh destination on a volume with sufficient space, using the inventory retained for that installation.

~~~sh
python3 ops/recovery.py capture /path/to/editions > recovery-inventory.json
python3 ops/recovery.py restore recovery-inventory.json /path/to/independent-assets /path/to/recovered-editions
python3 ops/check_recovery.py /path/to/recovered-editions
~~~

The restore checks each file, expands the catalogue database and rebuilds the search index. Store the Navigator supplement and its receipt alongside the recovered server configuration and verify its version separately. The [edition guide](reconciliation/EDITION-1-NAVIGATOR.md) identifies the expected results for a register entry and a separate person profile. Recheck both before routing traffic to the recovered service.

## Changes to original records

A new scholarly edition must continue resolving the original IDs issued in the preceding edition, including IDs surviving only in the place retrieval. Restore inadvertently dropped records in the candidate. An intentional merger or withdrawal requires a bilingual reason. The previous numbered record remains available. For a merger, the replacement must be an existing active ID in the new data. This illustrative decision merges the hypothetical ID X into Y:

~~~json
{
  "X": {
    "status": "merged",
    "replacement_id": "Y",
    "reason": {
      "en": "A comparison of the source entries confirmed that both describe the same instrument.",
      "de": "Der Vergleich der Quelleneinträge ergab, dass beide dasselbe Instrument beschreiben."
    }
  }
}
~~~

Use `python3 ops/retain_ids.py PREVIOUS_EDITION CANDIDATE decisions.json NEW_DATABASE` before finalizing the candidate. Both inputs contain their original catalogue database and place snapshot. Build the search index, place supplement and distribution files against the resulting database and stage the verified candidate using the [operations guide](README.md). Omit `replacement_id` for a withdrawal. Earlier notices can be carried forward with an empty decision map. The historical record carries its original ID and label, the reason, its previous numbered URL and the replacement link where applicable. The public JSON, HTML and newly generated exports carry this information. No editorial merger or withdrawal was applied to the retained first edition.

## Storage and failover

The two production application replicas share a disk. A clean off-host restore demonstrates recovery. Continuing to serve public requests through a host outage requires an independent public origin with sufficient capacity and a tested routing change. Before adding an edition, check the space needed for new bytes, image staging and the eight GiB VPS reserve. Confirm capacity on the actual data filesystem and the Docker filesystem. The indexed ZIP, browser viewer and index can be hosted on an ordinary HTTPS static origin. Check HTTP Range delivery at that origin before directing readers to it.
