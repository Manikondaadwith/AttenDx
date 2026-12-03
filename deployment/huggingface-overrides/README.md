# AttenDx private Space overlay

This directory preserves the private Space adapters. The guarded publication manifest pins the audited parent, validates the overlay hashes, and restricts publication to the listed files.

The December 3 patch is Space revision `f179fe1e58aa9cf9f28fc5fd0fb0a7f4ba2f4c92`, with parent `2ad28b445e770d6d69d72b765c87d2973859b60b`. Only `main.py` and `amoeba_context.py` changed. The first synchronizes the AttenDx API title and health text. The second handles saved NIH and modality questions locally and reads the same owner-scoped EEG band-power summary used by reports.

With the Hugging Face CLI authenticated for the private Space, verify without writing from the repository root:

```sh
python scripts/release_attendx_space.py --verify
hf spaces wait manikondaadwith/attendx-backend
```

For a later release, record the live commit and rollback reference, compare the live files with the intended patch, and rebuild and dry-run the manifest. Do not repeat `--apply` for this release or replace the overlay with the local backend. Preserve the cloud adapters, storage and scientific materials.

If rollback is authorized and necessary, restore only the two files from the audited parent in a single guarded commit and verify the Space, gateway and live application again. Do not reset the whole repository or restore older databases or model artifacts. Use a separately verified Vercel rollback target for a frontend rollback.

See the [release verification record](../../docs/release-verification.md).
