cd "$(dirname "$0")"
uv venv -q --python 3.13 vdoc
( time uv pip install -q --python vdoc/Scripts/python.exe docling pdfplumber pdfminer.six pypdfium2 pdf-oxide pypdf markitdown[pdf,docx,pptx,xlsx] ) > setup_doc.log 2>&1
du -sm vdoc/Lib/site-packages >> setup_doc.log
