#!/usr/local/bin/python3
# ruff: noqa: T201

"""
This is a Paperless NGX post consumption script that scans the uploaded PDF document
for PDF417 codes that can be used to assign document meta data automatically.

Those codes are added during the process generation step for all Makerspace documents
and encode certain information such as the document type, paperless metadata and
other data used for other purposes.

The data is encoded as JWT (JSON Web Token) including a signature. It is expected
for the consumer to validate the signature and extract the payload.
"""

import os
import tempfile
from pathlib import Path

import httpx
import jwt
import zxingcpp
from pdf2image import convert_from_path
from pikepdf import PasswordError, Pdf
from PIL import Image

# Get environment variables and parse them
SIGNATURE_SECRET = os.environ.get("SIGNATURE_SECRET", "")
DOCUMENT_SOURCE_PATH = os.environ.get("DOCUMENT_SOURCE_PATH", "")
PAPERLESS_BASE_URL = os.environ.get(
    "PAPERLESS_BASE_URL", "https://paperless.mksp-da.de"
)
PAPERLESS_AUTH_TOKEN = os.environ.get("PAPERLESS_AUTH_TOKEN", "")
try:
    DOCUMENT_UUID_CUSTOM_FIELD_ID = int(
        os.environ.get("DOCUMENT_UUID_CUSTOM_FIELD_ID", "1")
    )
    DOCUMENT_ID = int(os.environ.get("DOCUMENT_ID", ""))
except (ValueError, TypeError):
    print("Invalid configuration, exiting...")
    exit(1)
MANUAL_CHECK_TAG = os.environ.get("MANUAL_CHECK_TAG", "Manuell Prüfen")


def decode_barcodes(image: Image.Image) -> list[tuple[zxingcpp.BarcodeFormat, str]]:
    """
    This function decodes barcodes from a given image and returns a list of tuples,
    each containing the barcode format and the decoded text.
    """
    barcodes = []

    detected_barcodes = zxingcpp.read_barcodes(image)

    for barcode in detected_barcodes:
        if barcode.text:
            barcodes.append((barcode.format, barcode.text))
            print(f"Barcode of type {barcode.format} found: {barcode.text}")

    return barcodes


def find_barcodes(
    pdf_path: Path, type: zxingcpp.BarcodeFormat = None
) -> list[tuple[zxingcpp.BarcodeFormat, str]]:
    """
    Process a PDF file and extract relevant barcodes from its pages.
    """
    temp_dir = tempfile.TemporaryDirectory(prefix="postconsume")
    barcodes = []

    try:
        # Read number of pages from pdf
        with Pdf.open(pdf_path) as pdf:
            num_of_pages = len(pdf.pages)
        print(f"PDF has {num_of_pages} pages")  #

        # Loop all pages
        for current_page_number in range(num_of_pages):
            print(f"Processing page {current_page_number}")
            # Convert page to image
            page = convert_from_path(
                pdf_path,
                dpi=300,
                output_folder=temp_dir.name,
                first_page=current_page_number + 1,
                last_page=current_page_number + 1,
            )[0]

            if not isinstance(page, Image.Image):
                print(f"Failed to convert PDF page {current_page_number} to image")
                continue

            # Remember filename, since it is lost by upscaling
            page_filepath = Path(page.filename)  # type: ignore
            print(f"Image is at {page_filepath}")

            # Detect barcodes
            for barcode_value in decode_barcodes(page):
                barcodes.append(barcode_value)

            # Delete temporary image file
            page_filepath.unlink()

    # Password protected files can't be checked
    except PasswordError as e:
        print(f"File is likely password protected, not checking for barcodes: {e}")

    # Catch all other exceptions
    except Exception as e:
        print(f"Exception during barcode scanning: {e}")

    # If a filter is set, apply it
    if type:
        barcodes = [b for b in barcodes if b[0] == type]

    return barcodes


def paperless_get_resource_by_name(
    client: httpx.Client, resource: str, name: str
) -> dict | None:
    """
    Retrieves a resource from Paperless by name if it exists.
    """
    try:
        response = client.get(f"/api/{resource}/", params={"name__iexact": name})
        response.raise_for_status()
        resources = response.json()

        if resources and "count" in resources and resources["count"] > 0:
            return resources["results"][0]

    except httpx.HTTPError as e:
        print(f"HTTP error while accessing Paperless API: {e}")

    return None


def paperless_get_resource_by_id(
    client: httpx.Client, resource: str, id: int
) -> dict | None:
    """
    Retrieves a resource from Paperless by ID if it exists.
    """
    try:
        response = client.get(f"/api/{resource}/{id}/")
        response.raise_for_status()
        return response.json()
    except httpx.HTTPError as e:
        print(f"HTTP error while accessing Paperless API: {e}")
    return None


def paperless_get_or_create_tag(tag_name: str, client: httpx.Client) -> int | None:
    """
    Retrieves the tag ID for a given tag name from Paperless.
    If the tag does not exist, it creates a new tag and returns its ID.
    """
    tag = paperless_get_resource_by_name(client, "tags", tag_name)
    if tag:
        return tag["id"]

    # Tag does not exist, create it
    try:
        response = client.post("/api/tags/", json={"name": tag_name})
        response.raise_for_status()
        new_tag = response.json()
        return new_tag["id"]

    except httpx.HTTPError as e:
        print(f"HTTP error while accessing Paperless API: {e}")
        return None


def paperless_assign_tag(
    client: httpx.Client,
    tag: int,
    append_existing: bool = False,
    remove_inbox_tags: bool = False,
):
    tags = [tag]

    if append_existing:
        document = paperless_get_resource_by_id(client, "documents", DOCUMENT_ID)
        if document and "tags" in document:
            tags.extend(document["tags"])

    if tags:
        response = client.patch(
            f"/api/documents/{DOCUMENT_ID}/",
            json={"tags": tags, "remove_inbox_tags": remove_inbox_tags},
        )
        response.raise_for_status()
        print(f"Successfully assigned tags {tags} to document ID {DOCUMENT_ID}")
    else:
        print(f"No valid tags to assign to document ID {DOCUMENT_ID}")


def paperless_patch_document(client: httpx.Client, patch_data: dict):
    """
    Patches the document in Paperless with the provided data.
    """
    if not patch_data:
        print("No patch data provided, skipping document update.")
        return

    try:
        response = client.patch(
            f"/api/documents/{DOCUMENT_ID}/",
            json=patch_data,
        )
        response.raise_for_status()
        print(f"Successfully patched document ID {DOCUMENT_ID} with data {patch_data}")
    except httpx.HTTPError as e:
        print(f"HTTP error while patching document in Paperless API: {e}")


def assign_manual_check_tag(client: httpx.Client):
    """
    Assigns the 'manual_check' tag to the document in Paperless.
    """
    print(f"Assigning '{MANUAL_CHECK_TAG}' tag to document ID {DOCUMENT_ID}")
    tag_id = paperless_get_or_create_tag(MANUAL_CHECK_TAG, client)
    if not tag_id:
        print(f"Failed to get or create tag '{MANUAL_CHECK_TAG}', exiting.")
        exit(1)
    paperless_assign_tag(client, tag_id, True, True)


if __name__ == "__main__":
    """
    Paperless hands certain information to us as environment variable.
    Those include the document file name and source path as well as the document ID.

    The available environment variables are documented in the Paperless NGX documentation:
    https://docs.paperless-ngx.com/advanced_usage/#post-consume-script

    Note that print() is used for logging as Paperless captures stdout and stderr of this script.
    There is an open discussion about logging best practices as part of a consumption script,
    so we can revisit this topic should there ever be any answers:
    https://github.com/paperless-ngx/paperless-ngx/discussions/10572
    """
    print("Post-consume script started.")

    # Check environment variables
    if not PAPERLESS_AUTH_TOKEN:
        print("Error: No Paperless auth token provided, exiting.")
        exit(1)

    # Verify document existence
    pdf_path = Path(DOCUMENT_SOURCE_PATH)
    if not pdf_path.exists():
        print(f"Error: The document file {pdf_path} does not exist.")
        exit(1)

    # Generate HTTP Client
    header = {"Authorization": f"Token {PAPERLESS_AUTH_TOKEN}"}
    with httpx.Client(headers=header, base_url=PAPERLESS_BASE_URL) as client:
        # STEP 1: Check for barcodes. We're using PDF417 barcodes, so we're only interested in those
        print(f"Processing document stored at {DOCUMENT_SOURCE_PATH}")
        barcodes = find_barcodes(pdf_path, type=zxingcpp.BarcodeFormat.PDF417)

        if not barcodes:
            print("No PDF417 barcodes found in document")
            assign_manual_check_tag(client)
            exit(0)

        # Try validating the content
        decoded_data = None
        for barcode in barcodes:
            try:
                header_data = jwt.get_unverified_header(barcode[1])
                decoded_data = jwt.decode(
                    barcode[1],
                    SIGNATURE_SECRET,
                    algorithms=[header_data.get("alg", "HS256")],
                    options={"require": ["exp", "typ"], "verify_exp": True},
                )
                print("Decoded JWT payload successfully")
            except jwt.PyJWTError as e:
                print("JWT decode failed", {"error": str(e)})

        if not decoded_data:
            print("Failed to decode JWT from barcodes.")
            assign_manual_check_tag(client)
            exit(0)

        print(f"Extracted and validated data from barcode: {decoded_data}")

        # Supported fields are:
        # - id: The unique identifier (UUID) for the document. Stored as custom field
        # - typ: The type of the document
        # - cor: The correspondent the document should be assigned to
        # - tags: Tags to be added to the document. If specified, other existing tags will be overridden
        # - spth: The storage path for the document. Not available yet.
        document_patch_data = {}

        if "typ" in decoded_data:
            print(f"Document type found: {decoded_data['typ']}")
            document_type = paperless_get_resource_by_name(
                client, "document_types", decoded_data["typ"]
            )
            if document_type:
                document_patch_data["document_type"] = document_type["id"]
            else:
                print(f"Document type '{decoded_data['typ']}' not found.")

        if "cor" in decoded_data:
            print(f"Correspondent found: {decoded_data['cor']}")
            correspondent = paperless_get_resource_by_name(
                client, "correspondents", decoded_data["cor"]
            )
            if correspondent:
                document_patch_data["correspondent"] = correspondent["id"]
            else:
                print(f"Correspondent '{decoded_data['cor']}' not found.")

        if "tags" in decoded_data and isinstance(decoded_data["tags"], list):
            print(f"Tags found: {decoded_data['tags']}")
            document_patch_data["tags"] = []
            for tag_name in decoded_data["tags"]:
                tag = paperless_get_resource_by_name(client, "tags", tag_name)
                if tag:
                    document_patch_data["tags"].append(tag["id"])
                else:
                    print(f"Tag '{tag_name}' not found.")

        if "spth" in decoded_data:
            print(f"Storage path found: {decoded_data['spth']}")
            document_path = paperless_get_resource_by_name(
                client, "storage_paths", decoded_data["spth"]
            )
            if document_path:
                document_patch_data["storage_path"] = document_path["id"]
            else:
                print(f"Storage path '{decoded_data['spth']}' not found.")

        if "id" in decoded_data:
            print(f"Document UUID found: {decoded_data['id']}")
            document_patch_data["custom_fields"] = [
                {"value": decoded_data["id"], "field": DOCUMENT_UUID_CUSTOM_FIELD_ID}
            ]

        print(f"Document parsing complete. Calculated updates: {document_patch_data}")
        paperless_patch_document(client, document_patch_data)
