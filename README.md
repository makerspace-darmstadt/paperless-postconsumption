# Paperless NGX Post-Consume: QR code based metadata assignment

## Disclaimer and Background

This code has been created as part of an activitiy funding digitalization in non-profit organizations
by the "Digitalministerium Hessen". More details about the project and the remaining documentation
can be found in the [project wiki](https://wiki.makerspace-darmstadt.de/bin/view/PROJ/Digitale%20Mitgliederverwaltung/).

This repository contains a Paperless NGX post-consume script that scans newly consumed PDF documents for QR codes. Those QR codes are added during document generation for all documents used at our Makerspace and contain a signed JWT payload that encodes document metadata. When found and validated, the script automatically updates the document in Paperless NGX to include the metadata (for example: document type, correspondent, tags, storage path, and a custom field for a UUID). If no valid QR code is found, a fallback tag for manual review is applied.

The aim is to reduce workload for our "Mitgliederverwaltung" as much as possible by auto-assigning as much as possible.

Reference: Paperless NGX post-consume scripts documentation
https://docs.paperless-ngx.com/advanced_usage/#post-consume-script

## What it does

- Renders each page of the PDF to an image and searches for QR codes.
- Decodes the embedded JWT, verifies the signature, and extracts the payload.
- Updates the Paperless NGX document using the REST API based on available fields:
	- id: Custom field value (UUID) written to a configured custom field.
	- typ: Document type by name.
	- cid: Correspondent by ID.
	- tags: List of tag names (overrides existing tags).
	- spth: Storage path by name.
	- ttl: Document title.
- If no valid data is found, assigns a “manual check” tag to the document.

### Example payload

The JWT payload embedded in the QR code may contain the following fields:

```json
{
  "id": "550e8400-e29b-41d4-a716-446655440000",
  "typ": "Mitgliedsantrag",
  "cid": 42,
  "tags": ["Mitglied", "2025"],
  "spth": "Dokumente Mitglieder",
  "ttl": "Mitgliedsantrag Vorname Nachname"
}
```

See inline comments in `postconsume.py` for details and implementation notes.

## Environment variables

A few environment variables are needed at the paperless container on top of the ones provided by default to allow this script to work:

Paperless configuration adjustments:
- `PAPERLESS_POST_CONSUME_SCRIPT` — Used by paperless itself to execute the script, also by the installer script to deploy

For the post consumption script:
- `PAPERLESS_AUTH_TOKEN` — API token of a Paperless NGX user with permissions to read/update documents.
- `PAPERLESS_BASE_URL` — Base URL of the Paperless NGX instance, e.g. `https://paperless.example.com` (default in code points to your deployment).
- `SIGNATURE_SECRET` — Shared secret for verifying the JWT signature found in the QR code.
- `DOCUMENT_UUID_CUSTOM_FIELD_ID` — Numeric ID of the custom field that should receive the `id` (UUID) from the JWT payload.
- `MANUAL_CHECK_TAG_ID` — ID of the tag to assign if parsing fails or no QR code is found (default: `Manuell Prüfen`).

For the helper installer script:
- `GITLAB_URL` — URL to the raw Python file in GitLab (e.g. a Raw file URL).
- `GITLAB_DEPLOY_TOKEN` — GitLab deploy token used for authentication.

## Signature Secret Environment Variables

This script supports multiple JWT signature secrets, each identified by a Key ID (KID). You can provide these secrets as environment variables in the following format:

- `SIGNATURE_SECRET_1`
- `SIGNATURE_SECRET_2`
- `SIGNATURE_SECRET_3`
- ...and so on

Each variable should contain the secret for the corresponding KID. The script will automatically detect and use all provided secrets. Make sure the KID in the JWT matches the number in the environment variable name.

Example:
```
SIGNATURE_SECRET_1=your_secret_for_kid_1
SIGNATURE_SECRET_2=your_secret_for_kid_2
```

## Using custom container initialization for setup_postconsume.sh

Paperless NGX images support custom container initialization scripts. This is a convenient way to run `setup_postconsume.sh` at every container start to fetch the latest `postconsume.py` from GitLab and place it where Paperless expects it.

Documentation: https://docs.paperless-ngx.com/advanced_usage/#custom-container-initialization

Key points:
- Mount `setup_postconsume.sh` into the container under `/custom-cont-init.d/`, e.g. `/custom-cont-init.d/10-setup-postconsume.sh`.
- Ensure it is executable and has a valid shebang
- Provide the following environment variables on the Paperless container as documented above
	- `GITLAB_URL` (raw URL to the Python file in your GitLab project)
	- `GITLAB_DEPLOY_TOKEN` (deploy token with read access)
	- `PAPERLESS_POST_CONSUME_SCRIPT` (filesystem path where the script will be saved, e.g. `/usr/local/bin/postconsume.py`)
- Also set `PAPERLESS_POST_CONSUME_SCRIPT` so Paperless runs the saved script as its post-consume hook.

## References

- Paperless NGX post-consume scripts:
	https://docs.paperless-ngx.com/advanced_usage/#post-consume-script
- Paperless NGX API reference (for resources like tags, correspondents, types):
	https://docs.paperless-ngx.com/
