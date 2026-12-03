# AttenDx private Space overlay

This directory preserves Space-specific adapters and source. The guarded publisher uses `source-manifest.json` to pin the audited parent, validate overlay hashes, and restrict the files written. For this release, the parent is `3e7575c4c8c25fc0a89f7ca5236818ab9c2e6835` and the two allowed writes are `amoeba.py` and `amoeba_context.py`.

The approved patch is already deployed as `2ad28b445e770d6d69d72b765c87d2973859b60b`. Verify it without writing; do not run `--apply` again for this release. With an authorized Hugging Face CLI session and `huggingface_hub` in the current Python environment, from the repository root:

```sh
python scripts/release_attendx_space.py --verify
hf spaces wait manikondaadwith/attendx-backend
```

For a future update, audit the current private Space head, review the exact overlay diff, prepare the new manifest, and dry-run `python scripts/release_attendx_space.py` before an authorized deployment. Do not bypass the parent or checksum checks. Preserve the cloud adapters, Turso, ZeroGPU, model files, storage and credentials. Verify the deployed shas and production gateway after any write.

Rollback target for this change: `3e7575c4c8c25fc0a89f7ca5236818ab9c2e6835`. If rollback is authorized and necessary, restore just the two Amoeba files from that revision in a single guarded commit, then check Space readiness and the gateway again. Do not reset the whole repository or restore old databases or artifacts. The frontend was already on the Git-based release; use a separately verified Vercel rollback target only if a frontend rollback is needed.

See [release verification](../../docs/release-verification.md) for the production checks and limitations.

The overlay’s API title and health response text now say AttenDx. These copy changes are checked into GitHub but are not part of the two-file Space patch documented above.
