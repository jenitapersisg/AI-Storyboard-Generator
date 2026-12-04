from services.pdf_service import extract_text_from_pdfs

pdf_files = [
    "sample.pdf",
    "sample2.pdf"
]

result = extract_text_from_pdfs(pdf_files)

print("PDF EXTRACTION SUCCESSFUL!")

print("\nNumber of documents:",
      len(result["documents"]))

for document in result["documents"]:

    print("\nFilename:", document["filename"])
    print("Pages:", document["pages"])

print("\nCOMBINED DOCUMENT TEXT:")
print(result["combined_text"])