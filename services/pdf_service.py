"""Extract text from PDF, DOCX, TXT and Markdown files."""

import io
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

from pypdf import PdfReader


SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt", ".md"}


def _extract_pdf(file_bytes: bytes, filename: str) -> str:
    try:
        reader = PdfReader(io.BytesIO(file_bytes))
        if reader.is_encrypted:
            raise ValueError(
                f"{filename} is password-protected. Please upload an unlocked PDF."
            )
        pages = []
        for page_number, page in enumerate(reader.pages, start=1):
            page_text = page.extract_text() or ""
            if page_text.strip():
                pages.append(f"\n[Page {page_number}]\n{page_text}")
        text = "\n".join(pages)
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(f"Could not read {filename}: {exc}") from exc

    if not text.strip():
        raise ValueError(
            f"No readable text was found in {filename}. It may be a scanned PDF; OCR is not enabled."
        )
    return text



def _extract_docx(file_bytes: bytes, filename: str) -> str:
    """Extract DOCX text using Python's built-in ZIP and XML libraries."""

    namespace = {
        "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    }

    def get_paragraph_text(paragraph):
        """Extract text from one Word paragraph."""
        parts = []

        for element in paragraph.iter():
            if element.tag.endswith("}t"):
                parts.append(element.text or "")
            elif element.tag.endswith("}tab"):
                parts.append("\t")
            elif element.tag.endswith("}br"):
                parts.append("\n")

        return "".join(parts).strip()

    def get_table_text(table):
        """Extract table content row by row."""
        rows = []

        for row in table.findall("w:tr", namespace):
            cells = []

            for cell in row.findall("w:tc", namespace):
                paragraphs = cell.findall(".//w:p", namespace)

                cell_text = " ".join(
                    get_paragraph_text(p)
                    for p in paragraphs
                    if get_paragraph_text(p)
                )

                cells.append(cell_text)

            rows.append(" | ".join(cells))

        return "\n".join(rows)

    try:
        with zipfile.ZipFile(io.BytesIO(file_bytes)) as docx_file:

            # Read the main document.
            document_xml = docx_file.read("word/document.xml")
            root = ET.fromstring(document_xml)

            body = root.find("w:body", namespace)

            if body is None:
                raise ValueError("The DOCX document has no readable body.")

            parts = []

            # Extract paragraphs and tables in their original document order.
            for element in body:

                if element.tag.endswith("}p"):
                    text = get_paragraph_text(element)

                    if text:
                        parts.append(text)

                elif element.tag.endswith("}tbl"):
                    table_text = get_table_text(element)

                    if table_text.strip():
                        parts.append(table_text)

            # Extract headers and footers.
            for item in sorted(docx_file.namelist()):

                if (
                    item.startswith("word/header")
                    or item.startswith("word/footer")
                ) and item.endswith(".xml"):

                    try:
                        xml_content = docx_file.read(item)
                        xml_root = ET.fromstring(xml_content)

                        for paragraph in xml_root.findall(
                            ".//w:p", namespace
                        ):
                            text = get_paragraph_text(paragraph)

                            if text:
                                parts.append(text)

                        for table in xml_root.findall(
                            ".//w:tbl", namespace
                        ):
                            table_text = get_table_text(table)

                            if table_text.strip():
                                parts.append(table_text)

                    except ET.ParseError:
                        continue

            text = "\n".join(parts)

    except zipfile.BadZipFile as exc:
        raise ValueError(
            f"{filename} is not a valid DOCX file."
        ) from exc

    except KeyError as exc:
        raise ValueError(
            f"{filename} is missing required Word document content."
        ) from exc

    except Exception as exc:
        raise ValueError(
            f"Could not read {filename}: {exc}"
        ) from exc

    if not text.strip():
        raise ValueError(
            f"No readable text was found in {filename}."
        )

    return text


def extract_text_from_files(files):
    """Extract and combine every uploaded document without truncating its text."""
    if not files:
        raise ValueError("Please upload at least one document.")

    extracted_documents = []
    for file in files:
        if not file or not file.filename:
            continue

        filename = Path(str(file.filename).replace("\\", "/")).name
        extension = Path(filename).suffix.lower()
        if extension not in SUPPORTED_EXTENSIONS:
            allowed = ", ".join(sorted(SUPPORTED_EXTENSIONS))
            raise ValueError(f"{filename} is not supported. Allowed formats: {allowed}.")

        file_bytes = file.read()
        if not file_bytes:
            raise ValueError(f"{filename} is empty.")

        if extension == ".pdf":
            text = _extract_pdf(file_bytes, filename)
        elif extension == ".docx":
            text = _extract_docx(file_bytes, filename)
        else:
            try:
                text = file_bytes.decode("utf-8-sig")
            except UnicodeDecodeError as exc:
                raise ValueError(
                    f"{filename} is not valid UTF-8 text. Please save it as UTF-8 and upload again."
                ) from exc
            if not text.strip():
                raise ValueError(f"No readable text was found in {filename}.")

        extracted_documents.append({"filename": filename, "text": text})

    if not extracted_documents:
        raise ValueError("Please upload at least one valid document.")

    combined_text = "\n\n".join(
        f"\n========== SOURCE DOCUMENT: {doc['filename']} ==========\n{doc['text']}"
        for doc in extracted_documents
    )
    return combined_text, [doc["filename"] for doc in extracted_documents]
