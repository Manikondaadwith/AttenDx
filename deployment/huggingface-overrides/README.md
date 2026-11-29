# AttenDx private Space overlay

This source-only overlay is based on the live private Space revision pinned in `source-manifest.json`. It retains the cloud API entry point, Turso adapter, binary upload policy, worker connection handling and audited science pipeline. The two shared Python modules come directly from the local backend. The manifest lists every tracked overlay hash and the 15 files the release will upload.

From the repository root, verify the candidate without changing the Space.

```sh
~/.local/share/attendx-deploy-tools/bin/python scripts/release_attendx_space.py
```

After release approval, first apply the guarded Space patch. Confirm that the Space is running and verify the deployed file hashes. Then push the reviewed Git commit and deploy the linked Vercel staging checkout. Compare the production entry asset with the staging build and check an existing saved report, its cognitive PDF and the gateway health without creating a job or sending mail.

```sh
~/.local/share/attendx-deploy-tools/bin/python scripts/release_attendx_space.py --apply
~/.local/share/attendx-deploy-tools/bin/hf spaces wait manikondaadwith/attendx-backend
~/.local/share/attendx-deploy-tools/bin/python scripts/release_attendx_space.py --verify
git push origin HEAD:main
(
  cd ~/AttenDx_Vercel_Owner_Pilot
  ~/.npm/_npx/69f9afb961c37556/node_modules/.bin/vercel deploy --prod --yes
)
```

The publisher refuses a public Space or a changed parent revision. It uses the existing Hugging Face credential without printing it. The patch excludes environment variables, models, databases, recordings and private signing material.

Rollback uses a new Space commit restoring only the modified files from the pinned parent. The two new shared modules can remain in the Space unused on rollback. Promote Vercel deployment `dpl_DWXJF7pc8t6LaB8VJLkjJfGuN182` and revert the release commit in Git. Keep existing reports and mounted data.
