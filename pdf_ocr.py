import easyocr
import fitz
import streamlit as st
import pymupdf

LANGUAGES = ["en", "hi"]


@st.cache_resource(show_spinner="Loading OCR model (first run can take a few minutes)...")
def load_reader():
    return easyocr.Reader(LANGUAGES)


def rows_from_ocr(results, row_gap=20):
    """results = reader.readtext(image) output. Groups words on the same line."""
    items = [(box[0][1], box[0][0], text) for box, text, conf in results]
    items.sort()

    rows = []
    for y, x, text in items:
        if rows and abs(y - rows[-1][0]) <= row_gap:
            rows[-1][1].append((x, text))
        else:
            rows.append((y, [(x, text)]))

    lines = []
    for y, cells in rows:
        cells.sort()
        lines.append(" | ".join(text for x, text in cells))
    return lines


def extract_text(pdf_bytes, reader, progress):
    output = ""

    with fitz.open(stream=pdf_bytes, filetype="pdf") as pdf:
        for page_number, page in enumerate(pdf, start=1):
            progress.progress((page_number - 1) / len(pdf),
                              text=f"Reading page {page_number} of {len(pdf)}")
            output += f"=== Page {page_number} ===\n"

            if page.get_text().strip():
                # 1. tables
                tables = page.find_tables().tables

                # 2. text outside tables
                for block in page.get_text("blocks"):
                    x0, y0, x1, y1, block_text = block[:5]
                    center_x, center_y = (x0 + x1) / 2, (y0 + y1) / 2

                    inside_table = any(
                        t.bbox[0] <= center_x <= t.bbox[2]
                        and t.bbox[1] <= center_y <= t.bbox[3]
                        for t in tables
                    )
                    if not inside_table:
                        output += block_text.strip() + "\n"

                # 3. tables row by row
                for number, table in enumerate(tables, start=1):
                    output += f"\n[TABLE {number}]\n"
                    for row in table.extract():
                        output += " | ".join(str(c) if c else "" for c in row) + "\n"

                # 4. images
                for number, image_info in enumerate(page.get_images(full=True), start=1):
                    image = pdf.extract_image(image_info[0])

                    if image["width"] < 50 or image["height"] < 50:
                        continue

                    try:
                        lines = reader.readtext(image["image"], detail=0, canvas_size=1600)
                    except Exception:
                        output += f"\n[IMAGE {number} - could not be read]\n"
                        continue

                    if lines:
                        output += f"\n[IMAGE {number} - text found]\n"
                        output += "\n".join(lines) + "\n"
                    else:
                        output += f"\n[IMAGE {number} - no text, picture only]\n"

            else:
                picture = page.get_pixmap(dpi=200)
                results = reader.readtext(picture.tobytes("png"), canvas_size=1600)
                output += "\n".join(rows_from_ocr(results, row_gap=13)) + "\n"

            output += "\n"

    progress.progress(1.0, text="Done")
    return output


st.title("PDF text extractor")
st.write("Upload a PDF with English or Hindi text, including scanned pages.")

uploaded = st.file_uploader("PDF file", type="pdf")

if uploaded:
    # Forget the old result when a different file is uploaded
    if st.session_state.get("file_id") != uploaded.file_id:
        st.session_state.file_id = uploaded.file_id
        st.session_state.pop("output", None)

    if st.button("Extract text", type="primary"):
        try:
            reader = load_reader()
            st.session_state.output = extract_text(
                uploaded.getvalue(), reader, st.progress(0.0)
            )
        except Exception as error:
            st.error(f"Could not process this PDF: {error}")

    if "output" in st.session_state:
        st.text_area("Extracted text", st.session_state.output, height=400)
        st.download_button(
            "Download as .txt",
            st.session_state.output,
            file_name=uploaded.name.rsplit(".", 1)[0] + ".txt",
            mime="text/plain",
        )